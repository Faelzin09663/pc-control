from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading


DEFAULTS = {
    "theme": "dark", "accent": "#43d9f2", "interval": 1.0,
    "temperature_unit": "C", "tray": True, "startup": False,
    "notifications": True, "history_days": 30, "chart_seconds": 120,
    "chart_fill": True, "dashboard_cpu": True, "dashboard_gpu": True,
    "dashboard_ram": True, "dashboard_disk": True,
    "cpu_limit": 92, "gpu_limit": 95, "ram_limit": 90,
    "disk_free_limit": 10, "temp_warning": 75, "temp_high": 85,
    "temp_critical": 95, "alert_seconds": 15,
    "component_limits": {},
}


def data_directory() -> Path:
    root = os.environ.get("PC_CONTROL_DATA_DIR")
    if root:
        return Path(root).expanduser().resolve()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PC CONTROL"
    return Path.home() / ".local" / "share" / "pc-control"


class Settings:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or data_directory()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "settings.json"
        self.lock = threading.RLock()
        self.values = dict(DEFAULTS)
        self.load_error = ""
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                self.values.update({k: v for k, v in saved.items() if k in DEFAULTS})
            self.validate(self.values)
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, KeyError, OSError) as exc:
            self.load_error = f"Configuração inválida; padrões restaurados: {exc}"
            self.values = dict(DEFAULTS)

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.values))

    @staticmethod
    def validate(values: dict):
        if values["theme"] not in ("dark", "light"):
            raise ValueError("Tema inválido")
        accent = values["accent"]
        if not isinstance(accent, str) or len(accent) != 7 or accent[0] != "#":
            raise ValueError("Cor inválida")
        int(accent[1:], 16)
        if values["temperature_unit"] not in ("C", "F"):
            raise ValueError("Unidade inválida")
        for key, lo, hi in [("interval", .5, 10), ("history_days", 1, 365),
                            ("chart_seconds", 30, 3600), ("alert_seconds", 0, 300),
                            ("cpu_limit", 1, 100), ("gpu_limit", 1, 100),
                            ("ram_limit", 1, 100), ("disk_free_limit", 1, 50)]:
            if type(values[key]) not in (int, float) or not lo <= values[key] <= hi:
                raise ValueError(f"Valor fora do intervalo: {key}")
            if key != "interval" and type(values[key]) is not int:
                raise ValueError(f"Valor deve ser inteiro: {key}")
        for key, default in DEFAULTS.items():
            if isinstance(default, bool) and not isinstance(values[key], bool):
                raise ValueError(f"Opção inválida: {key}")
        if not 20 <= values["temp_warning"] < values["temp_high"] < values["temp_critical"] <= 150:
            raise ValueError("Temperaturas devem seguir: atenção < elevada < crítica")
        limits = values["component_limits"]
        if not isinstance(limits, dict):
            raise ValueError("Limites por componente inválidos")
        for name, item in limits.items():
            if not isinstance(item, dict) or not 20 <= item["warning"] < item["high"] < item["critical"] <= 150:
                raise ValueError(f"Limites inválidos para {name}")

    def save(self, updates: dict):
        with self.lock:
            new = {**self.values, **updates}
            self.validate(new)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(new, indent=2, ensure_ascii=False), encoding="utf-8")
            temp.replace(self.path)
            self.values = new


def set_windows_startup(enabled: bool):
    """Only invoked after the user explicitly saves this preference."""
    if os.name != "nt":
        if enabled:
            raise OSError("Inicialização automática disponível apenas no Windows")
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
        if enabled:
            if getattr(sys, "frozen", False):
                winreg.SetValueEx(key, "PC CONTROL", 0, winreg.REG_SZ, f'"{sys.executable}"')
                return
            executable = Path(sys.executable)
            windowless = executable.with_name("pythonw.exe")
            if windowless.exists():
                executable = windowless
            launcher = Path(__file__).resolve().parent.parent / "run.py"
            winreg.SetValueEx(key, "PC CONTROL", 0, winreg.REG_SZ, f'"{executable}" "{launcher}"')
        else:
            try:
                winreg.DeleteValue(key, "PC CONTROL")
            except FileNotFoundError:
                pass
