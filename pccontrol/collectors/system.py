from __future__ import annotations

import os
import platform
import socket
import time

import psutil

from pccontrol.collectors.hardware import NvidiaProvider, merge_gpus


def safe(call, default=None):
    try:
        return call()
    except (psutil.Error, OSError, RuntimeError, NotImplementedError):
        return default


def basic_inventory() -> dict:
    processor = platform.processor()
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                processor = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    return {
        "hostname": socket.gethostname(), "platform": platform.platform(),
        "architecture": platform.machine(), "processor": processor,
        "physical_cores": psutil.cpu_count(logical=False), "threads": psutil.cpu_count(),
        "boot_time": psutil.boot_time(), "memory_total": psutil.virtual_memory().total,
        "collected_at": time.time(),
    }


def windows_memory() -> dict:
    if os.name != "nt":
        return {}
    import ctypes
    from ctypes import wintypes
    class PerformanceInfo(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD)] + [(name, ctypes.c_size_t) for name in
            ("CommitTotal", "CommitLimit", "CommitPeak", "PhysicalTotal", "PhysicalAvailable",
             "SystemCache", "KernelTotal", "KernelPaged", "KernelNonpaged", "PageSize")] + [
             ("HandleCount", wintypes.DWORD), ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD)]
    info = PerformanceInfo()
    info.cb = ctypes.sizeof(info)
    api = ctypes.WinDLL("psapi", use_last_error=True).GetPerformanceInfo
    api.argtypes = [ctypes.POINTER(PerformanceInfo), wintypes.DWORD]
    api.restype = wintypes.BOOL
    if not api(ctypes.byref(info), info.cb):
        return {}
    return {"commit": info.CommitTotal*info.PageSize, "cached": info.SystemCache*info.PageSize}


class ProcessCollector:
    def __init__(self):
        self.previous_process_io = {}

    def collect_processes(self, elapsed: float) -> list:
        now = time.time()
        result = []
        io_cache = {}
        logical = psutil.cpu_count() or 1
        for p in psutil.process_iter(["pid", "name", "username", "exe", "create_time", "memory_info", "cpu_percent", "io_counters"], ad_value=None):
            try:
                info = p.info
                identity = (p.pid, info.get("create_time"))
                cpu = info.get("cpu_percent")
                cpu = cpu / logical if cpu is not None else None
                io = info.get("io_counters")
                io_rate = None
                if io:
                    current = io.read_bytes + io.write_bytes
                    previous = self.previous_process_io.get(identity)
                    io_rate = max(0, current - previous) / elapsed if previous is not None else None
                    io_cache[identity] = current
                result.append({"pid": p.pid, "name": info.get("name"), "cpu": cpu,
                               "ram": getattr(info.get("memory_info"), "rss", None), "disk": io_rate,
                               "network": None, "exe": info.get("exe"), "user": info.get("username"),
                               "created": info.get("create_time"),
                               "runtime": max(0, now-info["create_time"]) if info.get("create_time") else None})
            except (psutil.Error, OSError):
                continue
        self.previous_process_io = io_cache
        return result


class SystemCollector(ProcessCollector):
    def __init__(self):
        super().__init__()
        self.nvidia = NvidiaProvider()
        self.previous_time = None
        self.previous_net = {}
        self.previous_disk = {}
        self.last_process = 0
        self.processes = []
        self.last_volumes = 0
        self.volumes = []
        self.session_maxima = {}
        self.basic = basic_inventory()
        psutil.cpu_percent(None)
        psutil.cpu_percent(None, percpu=True)

    def collect(self, inventory: dict, external: dict, sensor_age: float, processes: list | None = None) -> dict:
        now, mono = time.time(), time.monotonic()
        dt = mono-self.previous_time if self.previous_time else None
        self.previous_time = mono
        per_core = psutil.cpu_percent(None, percpu=True)
        frequency = safe(psutil.cpu_freq)
        per_freq = safe(lambda: psutil.cpu_freq(percpu=True), []) or []
        ram = psutil.virtual_memory()
        swap = safe(psutil.swap_memory)
        win_memory = safe(windows_memory, {}) or {}
        sensors = [dict(x) for x in external.get("sensors", [])] if sensor_age < 20 else []
        gpus = merge_gpus(self.nvidia.collect(), inventory, sensors)
        for g in gpus:
            already_present = any(x["kind"] == "Temperature" and x.get("hardware") == g.get("name") and "core" in x["name"].lower() for x in sensors)
            if g.get("temperature") is not None and not already_present:
                sensors.append({"id": f"nvml/{g['id']}", "name": "GPU Core", "hardware": g["name"],
                                "kind": "Temperature", "value": g["temperature"], "source": g["source"], "critical": g.get("critical")})
        for sensor in sensors:
            if sensor.get("kind") == "Temperature" and sensor.get("value") is not None:
                key = sensor["id"]
                self.session_maxima[key] = max(sensor["value"], self.session_maxima.get(key, sensor["value"]))
                sensor["session_max"] = self.session_maxima[key]
        def is_cpu(sensor):
            parent = str(sensor.get("parent") or "").lower()
            return any(tag in parent for tag in ("/cpu", "/intelcpu", "/amdcpu")) or str(sensor.get("hardware") or "").lower().startswith(("intel core", "amd ryzen"))
        cpu_sensors = [x for x in sensors if x["kind"] == "Temperature" and is_cpu(x)]
        cpu_temperature = max((x["value"] for x in cpu_sensors), default=None)
        cpu_power = next((x["value"] for x in sensors if x["kind"] == "Power" and is_cpu(x) and "package" in x["name"].lower()), None)
        if mono-self.last_volumes > 10 or not self.volumes:
            self.volumes = []
            for p in psutil.disk_partitions(all=False):
                if "cdrom" in p.opts or not p.fstype:
                    continue
                usage = safe(lambda: psutil.disk_usage(p.mountpoint))
                if usage:
                    self.volumes.append({"device": p.device, "mount": p.mountpoint, "filesystem": p.fstype,
                                         "total": usage.total, "used": usage.used, "free": usage.free, "percent": usage.percent})
            self.last_volumes = mono
        disks = safe(lambda: psutil.disk_io_counters(perdisk=True), {}) or {}
        io_rows = []
        read_total = write_total = 0.0
        valid_io = False
        for name, io in disks.items():
            old = self.previous_disk.get(name)
            read = max(0, io.read_bytes-old.read_bytes)/dt if old and dt else None
            write = max(0, io.write_bytes-old.write_bytes)/dt if old and dt else None
            busy = None
            if old and dt and hasattr(io, "busy_time"):
                busy = min(100, max(0, io.busy_time-old.busy_time)/dt/10)
            io_rows.append({"name": name, "read_rate": read, "write_rate": write,
                            "read_total": io.read_bytes, "write_total": io.write_bytes, "busy_percent": busy})
            if read is not None:
                valid_io = True
                read_total += read
                write_total += write
        self.previous_disk = disks
        counters = safe(lambda: psutil.net_io_counters(pernic=True), {}) or {}
        addresses = safe(psutil.net_if_addrs, {}) or {}
        stats = safe(psutil.net_if_stats, {}) or {}
        adapters = []
        download = upload = 0.0
        net_valid = False
        for name, io in counters.items():
            old = self.previous_net.get(name)
            down = max(0, io.bytes_recv-old.bytes_recv)/dt if old and dt else None
            up = max(0, io.bytes_sent-old.bytes_sent)/dt if old and dt else None
            addr = addresses.get(name, [])
            stat = stats.get(name)
            ipv4 = [x.address for x in addr if x.family == socket.AF_INET]
            ipv6 = [x.address for x in addr if x.family == socket.AF_INET6]
            mac = next((x.address for x in addr if x.family == psutil.AF_LINK), None)
            loopback = name.lower().startswith(("loopback", "lo")) or any(x.startswith("127.") for x in ipv4)
            active = stat.isup if stat else False
            # Exclude loopback; virtual adapters may still double-count forwarded traffic (UI explains).
            if down is not None and active and not loopback:
                net_valid = True
                download += down
                upload += up
            adapters.append({"name": name, "ipv4": ipv4, "ipv6": ipv6, "mac": mac,
                             "up": active, "speed": stat.speed if stat else None,
                             "download": down, "upload": up, "received": io.bytes_recv,
                             "sent": io.bytes_sent, "errors": io.errin+io.errout, "drops": io.dropin+io.dropout})
        self.previous_net = counters
        if processes is not None:
            self.processes = processes
        elif mono-self.last_process >= 3:
            elapsed = mono-self.last_process if self.last_process else 3
            self.processes = self.collect_processes(elapsed)
            self.last_process = mono
        total_space = sum(v["total"] for v in self.volumes)
        used_space = sum(v["used"] for v in self.volumes)
        battery = safe(psutil.sensors_battery)
        return {
            "timestamp": now, "basic": self.basic, "inventory": inventory,
            "cpu": {"usage": psutil.cpu_percent(None), "cores": per_core,
                    "frequency": frequency.current if frequency else None,
                    "min_frequency": frequency.min if frequency and frequency.min else None,
                    "max_frequency": frequency.max if frequency and frequency.max else None,
                    "per_frequency": [f.current for f in per_freq], "temperature": cpu_temperature,
                    "temperature_max": max((x["session_max"] for x in cpu_sensors), default=None), "power": cpu_power},
            "memory": {"total": ram.total, "used": ram.used, "available": ram.available,
                       "percent": ram.percent, "cached": win_memory.get("cached", getattr(ram, "cached", None)),
                       "commit": win_memory.get("commit"),
                       "swap_total": swap.total if swap else None, "swap_used": swap.used if swap else None},
            "gpus": gpus, "sensors": sensors,
            "disk": {"usage": used_space/total_space*100 if total_space else None,
                     "total": total_space, "free": total_space-used_space, "volumes": self.volumes,
                     "io": io_rows, "read_rate": read_total if valid_io else None,
                     "write_rate": write_total if valid_io else None},
            "network": {"download": download if net_valid else None, "upload": upload if net_valid else None,
                        "adapters": adapters},
            "processes": self.processes, "process_count": len(psutil.pids()),
            "uptime": now-self.basic["boot_time"],
            "battery": {"percent": battery.percent, "plugged": battery.power_plugged,
                        "seconds_left": battery.secsleft if battery.secsleft >= 0 else None} if battery else None,
            "sources": {"sensors_age": sensor_age, "providers": external.get("providers", []),
                        "sensor_errors": external.get("errors", []), "nvml": self.nvidia.error},
        }


def terminate_process(pid: int, created: float):
    if pid in (0, 4, os.getpid(), os.getppid()):
        raise PermissionError("Processo do sistema ou do próprio aplicativo protegido")
    p = psutil.Process(pid)
    if abs(p.create_time()-created) > .01:
        raise RuntimeError("O PID foi reutilizado. Atualize a lista e selecione novamente.")
    protected = {"system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "lsass.exe", "services.exe"}
    if p.name().lower() in protected:
        raise PermissionError("Processo crítico do Windows protegido")
    p.terminate()
    return f"Solicitação de encerramento enviada ao PID {pid}."
