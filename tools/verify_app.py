"""Integration check: real metrics, all pages, exports, and graceful worker shutdown."""
from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--visible", action="store_true")
    parser.add_argument("--seconds", type=int, default=20)
    args = parser.parse_args()
    if not args.visible:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    directory = ROOT/"artifacts"/f"verification_{int(time.time())}"
    directory.mkdir(parents=True, exist_ok=True)
    os.environ["PC_CONTROL_DATA_DIR"] = str(directory)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFontDatabase
    from pccontrol.config import Settings
    from pccontrol.reports import export_csv, export_hardware, export_pdf, export_temperature_csv
    from pccontrol.ui.theme import stylesheet
    from pccontrol.ui.window import MainWindow

    app = QApplication([])
    # The offscreen Qt platform has no system font database on Windows.
    if not args.visible and os.name == "nt":
        for filename in ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ.get("WINDIR", r"C:\Windows"))/"Fonts"/filename))
    app.setQuitOnLastWindowClosed(False)
    settings = Settings(directory)
    app.setStyleSheet(stylesheet(settings.snapshot()))
    window = MainWindow(settings)
    window.show()
    errors = []
    visited = []
    snapshots = []
    window.monitor.snapshot_ready.connect(lambda s: snapshots.append(s["timestamp"]))
    window.monitor.error.connect(errors.append)
    exceptions = []
    def catch(kind, value, tb):
        import traceback
        exceptions.append("".join(traceback.format_exception(kind, value, tb)))
    sys.excepthook = catch

    keys = list(window.pages)
    timer = QTimer()
    def visit():
        if not window.latest:
            return
        if visited:
            window.grab().save(str(directory/f"page_{visited[-1]}.png"))
        if len(visited) < len(keys):
            key = keys[len(visited)]
            window.navigate(key)
            visited.append(key)
            if key == "processes":
                page = window.pages[key]
                candidate = next((p for p in page.model.rows if p.get("name") and "." in p["name"]), None)
                if candidate:
                    page.search.setText(candidate["name"])
                    assert page.proxy.rowCount() > 0, "Pesquisa literal de processo falhou"
                    page.search.clear()
            if key == "disk":
                window.scan_smart()
            if key == "health":
                window.read_events()
            if key == "benchmark":
                page = window.pages[key]
                for index in range(4):
                    page.kind.setCurrentIndex(index)
                page.kind.setCurrentIndex(0)
                if page.workers.maximum() > 1:
                    page.workers.setValue(2)
                    page.workers.setValue(1)
            if key == "history":
                def select_sensor():
                    if window.pages["history"].sensor_selector.count() > 1:
                        window.pages["history"].sensor_selector.setCurrentIndex(1)
                QTimer.singleShot(250, select_sensor)
        else:
            timer.stop()
            window.navigate("overview")
            QTimer.singleShot(500, lambda: window.grab().save(str(directory/"dashboard.png")))
            def change_theme(light):
                page = window.pages["settings"]
                page.controls["theme"].setCurrentIndex(1 if light else 0)
                page.controls["temperature_unit"].setCurrentIndex(1 if light else 0)
                page.save()
            QTimer.singleShot(800, lambda: change_theme(True))
            QTimer.singleShot(1400, lambda: window.grab().save(str(directory/"dashboard_light.png")))
            QTimer.singleShot(1800, lambda: change_theme(False))
    timer.timeout.connect(visit)
    timer.start(700)

    def finish():
        timer.stop()
        try:
            if not window.latest:
                raise RuntimeError("Nenhuma amostra real recebida")
            export_csv(window.database, str(directory/"history.csv"), time.time()-86400)
            export_temperature_csv(window.database, str(directory/"temperatures.csv"), time.time()-86400)
            export_hardware(window.latest, str(directory/"hardware.json"))
            export_pdf(window.latest, window.database, str(directory/"report.pdf"))
            if window.active_key != "overview":
                window.navigate("overview")
            window.grab().save(str(directory/"dashboard.png"))
            report = {"snapshots": len(snapshots), "visited": visited, "errors": errors, "exceptions": exceptions,
                      "saved_samples": window.database.summary(0)["count"], "gpu": [g["name"] for g in window.latest["gpus"]],
                      "sensor_count": len(window.latest["sensors"]), "inventory_errors": window.latest["inventory"].get("errors", []),
                      "sensor_history_series": len(window.database.list_sensors()),
                      "data_directory": str(directory)}
            (directory/"verification.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print(json.dumps(report, ensure_ascii=False))
        except Exception:
            import traceback
            exceptions.append(traceback.format_exc())
        finally:
            window.exit_app()
    QTimer.singleShot(max(args.seconds, 15)*1000, finish)
    QTimer.singleShot(90000, window.exit_app)
    app.exec()
    print("Graceful shutdown:", window.shutdown_done)
    return 1 if errors or exceptions or len(visited) != len(keys) or not window.shutdown_done else 0


if __name__ == "__main__":
    sys.exit(main())
