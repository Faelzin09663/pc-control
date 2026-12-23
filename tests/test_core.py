from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

import psutil

from pccontrol.benchmarks import BenchmarkCancelled, run_benchmark
from pccontrol.collectors.hardware import merge_gpus
from pccontrol.collectors.system import SystemCollector, terminate_process
from pccontrol.config import DEFAULTS, Settings
from pccontrol.diagnostics import AlertEngine, diagnose, temperature_limits
from pccontrol.reports import export_csv, export_hardware, export_pdf, export_temperature_csv
from pccontrol.storage import Database


def snapshot():
    return {"timestamp": time.time(), "cpu": {"usage": 25, "frequency": 3000},
            "memory": {"percent": 40, "total": 16*1024**3}, "gpus": [], "sensors": [],
            "disk": {"usage": 50, "volumes": [{"mount": "C:\\", "percent": 50, "total": 1000, "free": 500, "filesystem": "NTFS"}], "read_rate": 0, "write_rate": 0},
            "network": {"download": 100, "upload": 20}, "inventory": {}, "processes": [],
            "basic": {"hostname": "Test PC", "platform": "Windows"}, "uptime": 3600, "process_count": 20,
            "battery": None, "sources": {}}


class CoreTests(unittest.TestCase):
    def test_no_sensor_does_not_produce_thermal_health_claim(self):
        d = diagnose(snapshot(), deepcopy(DEFAULTS))
        self.assertIsNone(d["scores"]["Térmica"])
        self.assertIsNone(d["scores"]["Conectividade"])
        self.assertEqual(d["issues"], [])

    def test_windows_idle_process_is_not_a_high_cpu_problem(self):
        s = snapshot()
        s["processes"] = [{"pid": 0, "name": "System Idle Process", "cpu": 99, "created": 0}]
        d = diagnose(s, deepcopy(DEFAULTS))
        self.assertEqual(d["issues"], [])
        self.assertEqual(d["heavy_processes"], [])

    def test_thresholds_and_hardware_critical(self):
        s = snapshot()
        sensor = {"id": "cpu/test", "kind": "Temperature", "value": 101, "critical": 100, "hardware": "CPU", "name": "Package"}
        s["sensors"] = [sensor]
        settings = deepcopy(DEFAULTS)
        self.assertEqual(temperature_limits(sensor, settings)[2], 100)
        d = diagnose(s, settings)
        self.assertTrue(any(i["severity"] == "crítica" for i in d["issues"]))
        settings["component_limits"] = {sensor["id"]: {"warning": 60, "high": 70, "critical": 80}}
        self.assertEqual(temperature_limits(sensor, settings), (60, 70, 80))

    def test_alert_duration_cooldown_and_recovery(self):
        s = snapshot()
        s["cpu"]["usage"] = 99
        settings = deepcopy(DEFAULTS)
        d = diagnose(s, settings)
        engine = AlertEngine()
        self.assertEqual(engine.evaluate(d, settings, 0), [])
        self.assertEqual(engine.evaluate(d, settings, 14), [])
        self.assertEqual(len(engine.evaluate(d, settings, 15)), 1)
        self.assertEqual(engine.evaluate(d, settings, 100), [])
        self.assertEqual(len(engine.evaluate(d, settings, 315)), 1)
        engine.evaluate({"issues": []}, settings, 316)
        self.assertEqual(engine.evaluate(d, settings, 620), [])
        self.assertEqual(len(engine.evaluate(d, settings, 635)), 1)

    def test_storage_and_export_roundtrip_missing_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = Database(root/"test.sqlite3")
            s = snapshot()
            s["diagnosis"] = diagnose(s, deepcopy(DEFAULTS))
            db.add_sample(s)
            summary = db.summary(time.time()-3600)
            self.assertEqual(summary["count"], 1)
            self.assertIsNone(summary["temp_peak"])
            self.assertIsNone(db.history(time.time()-3600)[0]["gpu"])
            export_csv(db, str(root/"sample.csv"), 0)
            csv_text = (root/"sample.csv").read_text(encoding="utf-8-sig")
            self.assertIn("cpu_frequency", csv_text)
            export_hardware(s, str(root/"hardware.json"))
            self.assertEqual(json.loads((root/"hardware.json").read_text(encoding="utf-8"))["gpus"], [])
            export_pdf(s, db, str(root/"report.pdf"))
            self.assertTrue((root/"report.pdf").read_bytes().startswith(b"%PDF"))
            db.add_benchmark("CPU", {"score": 42, "unit": "ops/s"})
            self.assertEqual(db.benchmarks()[0]["result"]["score"], 42)
            db.clear_samples()
            self.assertEqual(db.summary(0)["count"], 0)

    def test_settings_atomic_persistence_and_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(Path(directory))
            settings.save({"interval": .5, "temperature_unit": "F"})
            self.assertEqual(Settings(Path(directory)).snapshot()["interval"], .5)
            with self.assertRaises(ValueError):
                settings.save({"temp_warning": 100, "temp_critical": 50})
            self.assertEqual(Settings(Path(directory)).snapshot()["temp_critical"], 95)

    def test_invalid_numeric_setting_uses_defaults_instead_of_crashing_ui(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path/"settings.json").write_text('{"interval": "fast"}', encoding="utf-8")
            settings = Settings(path)
            self.assertTrue(settings.load_error)
            self.assertEqual(settings.snapshot()["interval"], DEFAULTS["interval"])

    def test_temperatures_are_preserved_by_sensor_and_exported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = Database(root/"test.sqlite3")
            s = snapshot()
            s["timestamp"] = time.time()-10
            s["sensors"] = [{"id": "cpu", "name": "Package", "hardware": "CPU", "kind": "Temperature", "value": 55},
                            {"id": "gpu", "name": "Core", "hardware": "GPU", "kind": "Temperature", "value": 64}]
            db.add_sample(s)
            s["timestamp"] += 5
            s["sensors"][0]["value"] = 56
            db.add_sample(s)
            self.assertEqual(len(db.list_sensors()), 2)
            self.assertEqual(db.thermal_history("cpu", 0)[0]["value"], 55)
            self.assertEqual(len(db.thermal_history("cpu", 0)), 2)
            self.assertEqual(len(db.history(0)), 2)
            self.assertEqual(db.thermal_history("gpu", 0)[0]["value"], 64)
            export_temperature_csv(db, str(root/"thermal.csv"), 0)
            text = (root/"thermal.csv").read_text(encoding="utf-8-sig")
            self.assertIn("celsius", text)
            self.assertIn("Package", text)
            db.clear_samples()
            self.assertEqual(db.thermal_history("cpu", 0), [])

    def test_intel_cpu_sensor_identifier_and_null_hardware_are_supported(self):
        collector = SystemCollector()
        try:
            external = {"sensors": [{"id": "/intelcpu/0/temp", "parent": "/intelcpu/0", "hardware": None,
                        "name": "Package", "kind": "Temperature", "value": 55, "source": "test"}]}
            with patch.object(collector.nvidia, "collect", return_value=[]):
                s = collector.collect({}, external, 0, processes=[])
            self.assertEqual(s["cpu"]["temperature"], 55)
            with patch.object(collector.nvidia, "collect", return_value=[]):
                stale = collector.collect({}, external, 21, processes=[])
            self.assertIsNone(stale["cpu"]["temperature"])
        finally:
            collector.nvidia.close()

    def test_pid_reuse_is_rejected(self):
        with patch("pccontrol.collectors.system.psutil.Process") as process:
            process.return_value.create_time.return_value = 123
            with self.assertRaises(RuntimeError):
                terminate_process(999991, 122)
            process.return_value.terminate.assert_not_called()

    def test_can_terminate_only_the_process_spawned_for_this_test(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"],
                                 creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        try:
            identity = psutil.Process(child.pid).create_time()
            terminate_process(child.pid, identity)
            child.wait(timeout=5)
            self.assertIsNotNone(child.returncode)
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)

    def test_benchmark_cancel_writes_no_existing_file(self):
        event = threading.Event()
        event.set()
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory)/"existing.txt"
            file.write_text("preserve", encoding="utf-8")
            with self.assertRaises(BenchmarkCancelled):
                run_benchmark("Disco", 3, event, lambda _: None, directory)
            self.assertEqual(file.read_text(), "preserve")
            self.assertEqual(list(Path(directory).iterdir()), [file])

    def test_adapter_sensors_are_not_assigned_to_another_gpu(self):
        inventory = {"gpu": [{"Name": "Intel Graphics", "PNPDeviceID": "intel"}, {"Name": "AMD Radeon", "PNPDeviceID": "amd"}]}
        sensors = [{"parent": "/gpu-amd/0", "hardware": "AMD Radeon", "name": "GPU Core", "kind": "Load", "value": 73}]
        gpus = merge_gpus([], inventory, sensors)
        self.assertIsNone(gpus[0].get("usage"))
        self.assertEqual(gpus[1]["usage"], 73)

    def test_counter_failure_does_not_stop_system_monitoring(self):
        collector = SystemCollector()
        try:
            with patch("psutil.swap_memory", side_effect=RuntimeError("counter disabled")):
                s = collector.collect({}, {}, 99)
            self.assertGreater(s["memory"]["total"], 0)
            self.assertIsNone(s["memory"]["swap_total"])
            self.assertGreaterEqual(s["cpu"]["usage"], 0)
        finally:
            collector.nvidia.close()


if __name__ == "__main__":
    unittest.main()
