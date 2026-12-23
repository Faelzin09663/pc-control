from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time

from pccontrol.collectors.windows import query_file


def text(value):
    return value.decode(errors="replace") if isinstance(value, bytes) else value


class NvidiaProvider:
    def __init__(self):
        self.nv = None
        self.error = "NVML ainda não inicializada"

    def collect(self) -> list[dict]:
        if self.nv is None:
            try:
                import pynvml
                pynvml.nvmlInit()
                self.nv = pynvml
                self.error = ""
            except Exception as exc:
                self.error = f"NVML indisponível: {exc}"
                return []
        nv = self.nv
        result = []

        def read(func, *args, scale=1):
            try:
                value = func(*args)
                return value / scale if isinstance(value, (int, float)) else text(value)
            except Exception:
                return None

        try:
            for i in range(nv.nvmlDeviceGetCount()):
                h = nv.nvmlDeviceGetHandleByIndex(i)
                usage = read(nv.nvmlDeviceGetUtilizationRates, h)
                mem = read(nv.nvmlDeviceGetMemoryInfo, h)
                result.append({
                    "id": read(nv.nvmlDeviceGetUUID, h) or str(i),
                    "name": read(nv.nvmlDeviceGetName, h) or f"GPU NVIDIA {i}", "vendor": "NVIDIA", "source": "NVML",
                    "usage": getattr(usage, "gpu", None), "controller": getattr(usage, "memory", None),
                    "vram_total": getattr(mem, "total", None), "vram_used": getattr(mem, "used", None),
                    "temperature": read(nv.nvmlDeviceGetTemperature, h, nv.NVML_TEMPERATURE_GPU),
                    "core_clock": read(nv.nvmlDeviceGetClockInfo, h, nv.NVML_CLOCK_GRAPHICS),
                    "memory_clock": read(nv.nvmlDeviceGetClockInfo, h, nv.NVML_CLOCK_MEM),
                    "power": read(nv.nvmlDeviceGetPowerUsage, h, scale=1000),
                    "fan": read(nv.nvmlDeviceGetFanSpeed, h),
                    "driver": read(nv.nvmlSystemGetDriverVersion),
                    "critical": read(nv.nvmlDeviceGetTemperatureThreshold, h, nv.NVML_TEMPERATURE_THRESHOLD_SHUTDOWN),
                })
        except Exception as exc:
            self.error = f"Falha de leitura NVML: {exc}"
        return result

    def close(self):
        if self.nv:
            try:
                self.nv.nvmlShutdown()
            except Exception:
                pass


def external_sensors() -> dict:
    if os.name == "nt":
        result = query_file("sensors.ps1", 15)
        valid = []
        for sensor in result.get("sensors", []):
            value = sensor.get("value")
            if isinstance(value, (int, float)) and math.isfinite(value):
                valid.append(sensor)
        result["sensors"] = valid
        return result
    import psutil
    rows = []
    if hasattr(psutil, "sensors_temperatures"):
        for chip, items in psutil.sensors_temperatures().items():
            for index, item in enumerate(items):
                rows.append({"id": f"{chip}/{index}", "name": item.label or chip,
                             "hardware": chip, "kind": "Temperature", "value": item.current,
                             "critical": item.critical, "source": "psutil"})
    return {"sensors": rows, "providers": ["psutil"] if rows else [], "errors": []}


def merge_gpus(nvidia: list, inventory: dict, sensors: list) -> list:
    """Match providers by hardware identity; never attach another adapter's readings."""
    result = [dict(g) for g in nvidia]
    for item in inventory.get("gpu", []):
        name = item.get("Name") or "Adaptador de vídeo"
        match = next((g for g in result if g.get("name", "").casefold() == name.casefold()), None)
        if match is not None:
            match["driver"] = match.get("driver") or item.get("DriverVersion")
            continue
        result.append({"id": item.get("PNPDeviceID", name), "name": name,
                       "vendor": item.get("AdapterCompatibility"), "driver": item.get("DriverVersion"),
                       "source": "WMI / sensores", "usage": None})
    groups = {}
    for sensor in sensors:
        if "/gpu" in sensor.get("parent", "").lower():
            groups.setdefault(sensor.get("parent"), []).append(sensor)
    for parent, readings in groups.items():
        hardware = readings[0].get("hardware") or parent
        g = next((x for x in result if str(x.get("name", "")).casefold() == hardware.casefold()), None)
        if g is None:
            g = {"id": parent, "name": hardware, "vendor": None, "source": readings[0].get("source"), "usage": None}
            result.append(g)
        for r in readings:
            name, kind, val = r["name"].lower(), r["kind"], r["value"]
            field = None
            scale = 1
            if kind == "Temperature" and "core" in name:
                field = "temperature"
            elif kind == "Load" and name in ("gpu core", "gpu d3d 3d"):
                field = "usage"
            elif kind == "Load" and "memory controller" in name:
                field = "controller"
            elif kind == "Clock":
                field = "memory_clock" if "memory" in name else "core_clock" if "core" in name else None
            elif kind == "Power" and ("package" in name or "total" in name):
                field = "power"
            elif kind == "Control" and "fan" in name:
                field = "fan"
            elif kind in ("SmallData", "Data") and "memory" in name:
                scale = 1024 ** (2 if kind == "SmallData" else 3)
                field = "vram_used" if "used" in name else "vram_total" if "total" in name else None
            if field and g.get(field) is None:
                g[field] = val * scale
    return result


def smart_scan() -> dict:
    executable = shutil.which("smartctl")
    if not executable and os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "smartmontools/bin/smartctl.exe"
        if candidate.exists():
            executable = str(candidate)
    if not executable:
        return {"devices": [], "errors": ["smartctl não encontrado. Instale smartmontools para leitura SMART detalhada."], "timestamp": time.time()}

    def run(args):
        p = subprocess.run([executable, *args], capture_output=True, timeout=20,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        # smartctl returns a bitmask: nonzero may include valid SMART health information.
        try:
            return json.loads(p.stdout.decode("utf-8", errors="replace"))
        except ValueError as exc:
            raise RuntimeError(p.stderr.decode(errors="replace") or "SMART não retornou JSON") from exc

    scan = run(["--scan-open", "-j"])
    devices, errors = [], []
    for d in scan.get("devices", []):
        try:
            data = run(["-a", "-j", "-d", d["type"], d["name"]])
            devices.append({"device": d["name"], "data": data})
            for message in data.get("smartctl", {}).get("messages", []):
                if message.get("severity") == "error":
                    errors.append(f"{d['name']}: {message.get('string', 'Erro SMART')}")
        except Exception as exc:
            errors.append(f"{d['name']}: {exc}")
    if not scan.get("devices"):
        errors.append("Nenhum dispositivo SMART acessível. A controladora pode não expor os dados ou exigir administrador.")
    return {"devices": devices, "errors": errors, "timestamp": time.time()}
