from __future__ import annotations

import logging
import threading
import time
import traceback

from PySide6.QtCore import QObject, QRunnable, QThread, Signal

from pccontrol.collectors.hardware import external_sensors
from pccontrol.collectors.system import ProcessCollector, SystemCollector
from pccontrol.diagnostics import AlertEngine, diagnose


class SharedState:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = {"inventory": {}, "external": {}, "sensor_time": 0, "smart": {}, "ping": {}, "processes": [], "process_time": 0}

    def set(self, key, value):
        with self.lock:
            self.data[key] = value

    def read(self):
        with self.lock:
            return dict(self.data)


class TaskSignals(QObject):
    result = Signal(object)
    error = Signal(str)
    finished = Signal()
    progress = Signal(int)


class Task(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = TaskSignals()

    def run(self):
        try:
            self.signals.result.emit(self.function())
        except Exception as exc:
            logging.exception("Falha em tarefa de segundo plano")
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class SensorThread(QThread):
    status = Signal(str)

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.stop_event = threading.Event()

    def run(self):
        while not self.stop_event.is_set():
            try:
                result = external_sensors()
                self.state.set("external", result)
                self.state.set("sensor_time", time.monotonic())
            except Exception as exc:
                self.status.emit(f"Sensores: {exc}")
            self.stop_event.wait(5)

    def stop(self):
        self.stop_event.set()


class ProcessThread(QThread):
    error = Signal(str)

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.stop_event = threading.Event()

    def run(self):
        collector = ProcessCollector()
        previous = time.monotonic()
        primed = False
        while not self.stop_event.is_set():
            start = time.monotonic()
            try:
                rows = collector.collect_processes(max(.1, start-previous))
                if primed:
                    self.state.set("processes", rows)
                    self.state.set("process_time", time.monotonic())
                primed = True
                previous = start
            except Exception as exc:
                self.error.emit(f"Processos: {exc}")
            self.stop_event.wait(max(.2, 3-(time.monotonic()-start)))

    def stop(self):
        self.stop_event.set()


class MonitorThread(QThread):
    snapshot_ready = Signal(object)
    alerts_ready = Signal(object)
    error = Signal(str)

    def __init__(self, settings, database, state):
        super().__init__()
        self.settings, self.database, self.state = settings, database, state
        self.stop_event = threading.Event()

    def run(self):
        collector = None
        try:
            collector = SystemCollector()
            engine = AlertEngine()
            last_save = last_prune = 0
            # Prime delta-based metrics and process CPU counters before displaying them.
            collector.collect({}, {}, float("inf"), processes=[])
            self.stop_event.wait(.4)
            while not self.stop_event.is_set():
                cycle = time.monotonic()
                settings = self.settings.snapshot()
                shared = self.state.read()
                try:
                    processes = shared["processes"] if cycle-shared["process_time"] < 15 else []
                    sample = collector.collect(shared["inventory"], shared["external"], cycle-shared["sensor_time"], processes)
                    diagnosis = diagnose(sample, settings, shared["smart"], shared["ping"])
                    sample["diagnosis"] = diagnosis
                    if cycle-last_save >= 5:
                        try:
                            self.database.add_sample(sample)
                            last_save = cycle
                        except Exception as exc:
                            self.error.emit(f"Histórico: {exc}")
                    if cycle-last_prune >= 3600:
                        self.database.prune(int(settings["history_days"]))
                        last_prune = cycle
                    alerts = engine.evaluate(diagnosis, settings)
                    for alert in alerts:
                        self.database.add_alert(alert)
                    if alerts:
                        self.alerts_ready.emit(alerts)
                    self.snapshot_ready.emit(sample)
                except Exception as exc:
                    logging.error("Coleta falhou: %s\n%s", exc, traceback.format_exc())
                    self.error.emit(f"Coleta: {exc}")
                self.stop_event.wait(max(.05, float(settings["interval"])-(time.monotonic()-cycle)))
        except Exception as exc:
            logging.exception("Falha ao iniciar monitor")
            self.error.emit(str(exc))
        finally:
            if collector:
                collector.nvidia.close()

    def stop(self):
        self.stop_event.set()
