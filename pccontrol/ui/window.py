from __future__ import annotations

from datetime import datetime
import logging
import os
from pathlib import Path
import threading
import time

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QThreadPool, QTimer, Qt, Slot
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QGraphicsOpacityEffect,
                               QHBoxLayout, QMainWindow, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from pccontrol.benchmarks import BenchmarkCancelled, run_benchmark
from pccontrol.collectors.hardware import smart_scan
from pccontrol.collectors.system import terminate_process
from pccontrol.collectors.windows import ping_host, query_file, windows_events
from pccontrol.config import Settings, set_windows_startup
from pccontrol.reports import export_csv, export_hardware, export_pdf, export_temperature_csv
from pccontrol.storage import Database
from pccontrol.ui.management_pages import BenchmarkPage, HealthPage, HistoryPage, ProcessesPage
from pccontrol.ui.monitor_pages import (CpuPage, Dashboard, DiskPage, GpuPage, HardwarePage,
                                       MemoryPage, NetworkPage, ThermalPage)
from pccontrol.ui.settings_page import SettingsPage
from pccontrol.ui.theme import icon, stylesheet
from pccontrol.ui.widgets import button, label
from pccontrol.workers import MonitorThread, ProcessThread, SensorThread, SharedState, Task


NAVIGATION = [
    ("overview", "Visão geral", "Seu computador, em perspectiva.", "MONITORAMENTO"),
    ("cpu", "Processador", "Carga, frequência e informações de cada thread.", None),
    ("gpu", "Placa de vídeo", "Cada adaptador, com as leituras que ele fornece.", None),
    ("ram", "Memória", "Consumo real e módulos instalados.", None),
    ("disk", "Armazenamento", "Volumes, atividade e confiabilidade dos dispositivos.", None),
    ("network", "Rede e internet", "Tráfego por adaptador e testes de conectividade.", None),
    ("processes", "Processos", "Entenda o que está consumindo os recursos.", "SISTEMA"),
    ("hardware", "Inventário", "O hardware e o software que compõem seu PC.", None),
    ("thermal", "Temperaturas", "Uma central térmica com limites sob seu controle.", None),
    ("health", "Diagnóstico", "Observações baseadas em dados, com suas limitações.", None),
    ("benchmark", "Benchmarks", "Testes opcionais, mensuráveis e canceláveis.", "FERRAMENTAS"),
    ("history", "Histórico e relatórios", "Acompanhe tendências e compare períodos.", None),
    ("settings", "Configurações", "Deixe a central do seu jeito.", None),
]


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.database = Database(settings.directory / "monitor.sqlite3")
        self.shared = SharedState()
        self.latest = None
        self.active_key = "overview"
        self.jobs = {}
        self.completed_tasks = []
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.benchmark_cancel = threading.Event()
        self.exit_pending = self.shutdown_done = self.force_exit = False
        self.history_generation = 0
        self.setWindowTitle("PC CONTROL — Central de monitoramento")
        self.setWindowIcon(icon("logo", settings.snapshot()["accent"], 64))
        self.resize(1500, 990)
        self.setMinimumSize(1120, 740)
        self.build_ui()
        self.build_tray()
        self.monitor = MonitorThread(settings, self.database, self.shared)
        self.sensors = SensorThread(self.shared)
        self.process_worker = ProcessThread(self.shared)
        self.monitor.snapshot_ready.connect(self.receive_snapshot)
        self.monitor.alerts_ready.connect(self.receive_alerts)
        self.monitor.error.connect(self.background_error)
        self.sensors.status.connect(self.background_error)
        self.process_worker.error.connect(self.background_error)
        self.monitor.start()
        self.sensors.start()
        self.process_worker.start()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_clock)
        self.clock.start(1000)
        self.refresh_inventory()
        if settings.load_error:
            self.background_error(settings.load_error)

    def build_ui(self):
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(218)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(18, 26, 16, 16)
        side_layout.setSpacing(8)
        logo_row = QHBoxLayout()
        logo = label()
        logo.setPixmap(icon("logo", self.settings.snapshot()["accent"], 36).pixmap(36, 36))
        logo_row.addWidget(logo)
        name = label("PC CONTROL")
        name.setStyleSheet("font-size: 17px; font-weight: 750; letter-spacing: .5px;")
        logo_row.addWidget(name)
        logo_row.addStretch()
        side_layout.addLayout(logo_row)
        subtitle = label("HARDWARE INTELLIGENCE", muted=True)
        subtitle.setStyleSheet("font-size: 9px; letter-spacing: 1.4px; padding: 3px 0 17px 3px;")
        side_layout.addWidget(subtitle)
        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_body = QWidget()
        nav_layout = QVBoxLayout(nav_body)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(5)
        self.nav_buttons = {}
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for key, title, _, category in NAVIGATION:
            if category:
                category_label = label(category, muted=True)
                category_label.setStyleSheet("font-size: 9px; letter-spacing: 1.6px; padding: 15px 0 6px 10px;")
                nav_layout.addWidget(category_label)
            nav = QPushButton("  "+title)
            nav.setObjectName("Nav")
            nav.setCheckable(True)
            nav.setCursor(Qt.CursorShape.PointingHandCursor)
            nav.setIcon(icon(key))
            nav.clicked.connect(lambda checked=False, k=key: self.navigate(k))
            self.nav_group.addButton(nav)
            self.nav_buttons[key] = nav
            nav_layout.addWidget(nav)
        nav_layout.addStretch()
        nav_scroll.setWidget(nav_body)
        side_layout.addWidget(nav_scroll, 1)
        self.sidebar_status = label("●  COLETA LOCAL", "Eyebrow")
        side_layout.addWidget(self.sidebar_status)
        side_layout.addWidget(label("v1.0.0  /  Seus dados, no seu PC", muted=True, wrap=True))
        outer.addWidget(sidebar)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(30, 26, 24, 14)
        content_layout.setSpacing(19)
        header = QHBoxLayout()
        title_block = QVBoxLayout()
        title_block.setSpacing(4)
        self.eyebrow = label("PC CONTROL / OVERVIEW", "Eyebrow")
        self.page_title = label("Visão geral", "PageTitle")
        self.page_subtitle = label("Seu computador, em perspectiva.", muted=True)
        title_block.addWidget(self.eyebrow)
        title_block.addWidget(self.page_title)
        title_block.addWidget(self.page_subtitle)
        header.addLayout(title_block, 1)
        right = QVBoxLayout()
        self.date = label("", muted=True)
        self.date.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.date)
        self.export_button = button("Exportar relatório", self.export_pdf, name="export")
        right.addWidget(self.export_button)
        header.addLayout(right)
        content_layout.addLayout(header)
        self.stack = QStackedWidget()
        self.pages = {
            "overview": Dashboard(self.navigate, self.export_pdf), "cpu": CpuPage(), "gpu": GpuPage(),
            "ram": MemoryPage(), "disk": DiskPage(self.scan_smart), "network": NetworkPage(self.ping),
            "processes": ProcessesPage(self.terminate), "hardware": HardwarePage(self.refresh_inventory, self.export_hardware),
            "thermal": ThermalPage(lambda: self.navigate("settings")), "health": HealthPage(self.read_events, self.refresh_alerts),
            "benchmark": BenchmarkPage(self.start_benchmark, self.cancel_benchmark, self.refresh_benchmarks),
            "history": HistoryPage(self.refresh_history, self.export_csv, self.export_pdf, self.clear_history, self.export_temperature_csv),
            "settings": SettingsPage(self.settings, self.save_settings),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        content_layout.addWidget(self.stack, 1)
        self.telemetry_status = label("Conectando aos coletores…", muted=True)
        self.telemetry_status.setStyleSheet("font-size: 11px;")
        content_layout.addWidget(self.telemetry_status)
        outer.addWidget(content, 1)
        self.nav_buttons["overview"].setChecked(True)
        self.statusBar().showMessage("Iniciando leitura de hardware…")
        self.update_clock()

    def build_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        menu = QMenu(self)
        show_action = QAction("Abrir PC CONTROL", self)
        show_action.triggered.connect(self.restore_window)
        exit_action = QAction("Sair", self)
        exit_action.triggered.connect(self.exit_app)
        menu.addAction(show_action)
        menu.addSeparator()
        menu.addAction(exit_action)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("PC CONTROL • Monitoramento local")
        self.tray.activated.connect(self.tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    @Slot(QSystemTrayIcon.ActivationReason)
    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_window()

    @Slot()
    def restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def navigate(self, key):
        if hasattr(self, "transition"):
            self.transition.stop()
            self.transition.deleteLater()
        self.active_key = key
        self.nav_buttons[key].setChecked(True)
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        item = next(x for x in NAVIGATION if x[0] == key)
        self.page_title.setText(item[1])
        self.page_subtitle.setText(item[2])
        self.eyebrow.setText(f"PC CONTROL / {key.upper()}")
        # Animate only the entering viewport, leaving the sampling worker independent.
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        self.transition = QPropertyAnimation(effect, b"opacity", self)
        self.transition.setDuration(170)
        self.transition.setStartValue(.45)
        self.transition.setEndValue(1.0)
        self.transition.setEasingCurve(QEasingCurve.Type.OutQuad)
        self.transition.finished.connect(lambda: page.setGraphicsEffect(None))
        self.transition.start()
        if self.latest:
            page.update_data(self.latest, self.settings.snapshot())
        if key == "history":
            self.refresh_history()
        elif key == "benchmark":
            self.refresh_benchmarks()
        elif key == "health":
            self.refresh_alerts()

    @Slot(object)
    def receive_snapshot(self, snapshot):
        if self.exit_pending:
            return
        self.latest = snapshot
        settings = self.settings.snapshot()
        self.pages["overview"].update_data(snapshot, settings)
        if self.active_key != "overview":
            self.pages[self.active_key].update_data(snapshot, settings)
        self.update_clock()

    @Slot(object)
    def receive_alerts(self, alerts):
        self.statusBar().showMessage(f"{alerts[0]['title']}: {alerts[0]['description']}", 12000)
        if self.settings.snapshot()["notifications"] and self.tray.isVisible():
            alert = alerts[0]
            self.tray.showMessage("PC CONTROL • "+alert["title"], alert["description"], QSystemTrayIcon.MessageIcon.Warning, 7000)
        if self.active_key == "health":
            self.refresh_alerts()

    @Slot()
    def update_clock(self):
        self.date.setText(datetime.now().strftime("%d %b %Y   •   %H:%M:%S"))
        if self.latest:
            age = time.time()-self.latest["timestamp"]
            providers = self.latest["sources"]["providers"] if self.latest["sources"]["sensors_age"] < 20 else []
            fresh = age < max(5, self.settings.snapshot()["interval"]*3)
            self.telemetry_status.setText(f"{'● Em tempo real' if fresh else '○ Coleta atrasada'}  ·  Atualização {self.settings.snapshot()['interval']:g} s  ·  Sensores: {', '.join(providers) or 'fonte adicional indisponível'}  ·  Histórico local: 5 s")
            self.pages["overview"].connection.setText("●  MONITORAMENTO ATIVO" if fresh else "○  AGUARDANDO COLETA")

    @Slot(str)
    def background_error(self, message):
        logging.warning(message)
        self.statusBar().showMessage(message[:250], 15000)

    def start_task(self, name, function, callback=None, control=None, on_error=None, on_finished=None):
        if self.exit_pending or name in self.jobs:
            if name in self.jobs:
                self.statusBar().showMessage("Esta operação já está em andamento.", 4000)
            return False
        task = Task(function)
        task.setAutoDelete(False)
        task.signals.setProperty("task_id", name)
        self.jobs[name] = {"task": task, "callback": callback, "control": control,
                           "on_error": on_error, "on_finished": on_finished}
        task.signals.result.connect(self.task_result)
        task.signals.error.connect(self.task_error)
        task.signals.finished.connect(self.task_finished)
        task.signals.progress.connect(self.task_progress)
        if control:
            control.setEnabled(False)
        self.pool.start(task)
        return task

    @Slot(object)
    def task_result(self, value):
        job = self.jobs.get(self.sender().property("task_id"))
        if job and job["callback"]:
            job["callback"](value)

    @Slot(str)
    def task_error(self, message):
        job = self.jobs.get(self.sender().property("task_id"))
        if job and job["on_error"]:
            job["on_error"](message)
        else:
            self.background_error(message)
            if not self.exit_pending:
                QMessageBox.warning(self, "Não foi possível concluir", message[:1500])

    @Slot()
    def task_finished(self):
        name = self.sender().property("task_id")
        job = self.jobs.pop(name, None)
        if job:
            # Keep the runnable alive until QThreadPool has returned from run().
            self.completed_tasks.append(job["task"])
            if job["control"]:
                job["control"].setEnabled(True)
            if job["on_finished"]:
                job["on_finished"]()
            QTimer.singleShot(200, self.reap_tasks)

    @Slot()
    def reap_tasks(self):
        if self.pool.activeThreadCount() == 0:
            self.completed_tasks.clear()

    @Slot(int)
    def task_progress(self, value):
        if self.sender().property("task_id") == "benchmark":
            self.pages["benchmark"].progress.setValue(value)

    def refresh_inventory(self):
        def collect():
            data = query_file("inventory.ps1", 50) if os.name == "nt" else {"errors": ["Inventário estendido disponível no Windows"], "collected_at": datetime.now().isoformat()}
            self.shared.set("inventory", data)
            self.database.save_inventory(data)
            return data
        self.start_task("inventory", collect, lambda _: self.statusBar().showMessage("Inventário atualizado", 5000),
                        self.pages["hardware"].refresh_button, on_error=self.background_error)

    def scan_smart(self):
        def collect():
            data = smart_scan()
            self.shared.set("smart", data)
            return data
        self.start_task("smart", collect, self.pages["disk"].show_smart, self.pages["disk"].scan_button)

    def ping(self, host):
        def collect():
            result = ping_host(host)
            self.shared.set("ping", result)
            return result
        self.start_task("ping", collect, self.pages["network"].show_ping, self.pages["network"].ping_button)

    def read_events(self):
        self.start_task("events", windows_events, self.pages["health"].show_events, self.pages["health"].events_button)

    def terminate(self, process):
        self.start_task("terminate", lambda: terminate_process(process["pid"], process["created"]),
                        lambda result: self.statusBar().showMessage(result, 8000), self.pages["processes"].kill_button)

    def refresh_alerts(self):
        self.start_task("alerts", self.database.alerts, self.pages["health"].show_alerts)

    def refresh_benchmarks(self):
        self.start_task("benchmark_history", self.database.benchmarks, self.pages["benchmark"].show_results)

    def start_benchmark(self, kind, duration, folder, workers):
        if "benchmark" in self.jobs:
            return
        self.benchmark_cancel.clear()
        page = self.pages["benchmark"]
        page.set_busy(True)
        # Created before submission: a fast worker cannot race access to its signals.
        def work():
            try:
                result = run_benchmark(kind, duration, self.benchmark_cancel, self.jobs["benchmark"]["task"].signals.progress.emit, folder, workers)
                if self.benchmark_cancel.is_set():
                    return {"cancelled": True}
                self.database.add_benchmark(kind, result)
                return result
            except BenchmarkCancelled:
                return {"cancelled": True}

        def completed(result):
            if result.get("cancelled"):
                page.status.setText("Teste cancelado. Nenhum resultado parcial foi salvo.")
            else:
                page.progress.setValue(100)
                page.status.setText(f"Concluído: {result['score']:,.2f} {result['unit']}")
                page.detail.setPlainText(str(result))
                self.refresh_benchmarks()

        self.start_task("benchmark", work, completed, on_error=lambda error: page.status.setText("Falha no teste: "+error),
                        on_finished=lambda: page.set_busy(False))

    def cancel_benchmark(self):
        self.benchmark_cancel.set()
        self.pages["benchmark"].status.setText("Cancelando… Uma operação de E/S em andamento pode levar alguns segundos.")
        self.pages["benchmark"].cancel_button.setEnabled(False)

    def refresh_history(self, *_):
        if "history" not in self.pages:
            return
        page = self.pages["history"]
        seconds = page.period.currentData()
        self.history_generation += 1
        generation = self.history_generation
        now = time.time()
        sensor_id = page.sensor_selector.currentData()
        def query():
            return {"rows": self.database.history(now-seconds, now), "current": self.database.summary(now-seconds, now),
                    "previous": self.database.summary(now-2*seconds, now-seconds), "sensors": self.database.list_sensors(),
                    "sensor_rows": self.database.thermal_history(sensor_id, now-seconds, now) if sensor_id else None}
        def result(data):
            if generation == self.history_generation:
                page.show_history(data, self.settings.snapshot())
        self.start_task(f"history_{generation}", query, result)

    def clear_history(self):
        if QMessageBox.question(self, "Apagar histórico", "Apagar todas as amostras de monitoramento salvas?\nEsta ação é irreversível. Novas amostras continuarão sendo coletadas.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.start_task("clear_history", self.database.clear_samples, lambda _: self.refresh_history())

    def require_snapshot(self):
        if not self.latest:
            QMessageBox.information(self, "Coleta em andamento", "Aguarde a primeira amostra antes de exportar.")
            return False
        return True

    def export_pdf(self):
        if not self.require_snapshot():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Salvar relatório PDF", f"PC_CONTROL_{datetime.now():%Y%m%d_%H%M}.pdf", "PDF (*.pdf)")
        if path:
            snapshot = self.latest
            self.start_task("pdf", lambda: export_pdf(snapshot, self.database, path, self.shared.read()["smart"]), self.export_complete, self.export_button)

    def export_csv(self):
        page = self.pages["history"]
        path, _ = QFileDialog.getSaveFileName(self, "Exportar amostras", "PC_CONTROL_historico.csv", "CSV (*.csv)")
        if path:
            since = time.time()-page.period.currentData()
            self.start_task("csv", lambda: export_csv(self.database, path, since), self.export_complete)

    def export_hardware(self):
        if not self.require_snapshot():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Salvar inventário de hardware", "PC_CONTROL_hardware.json", "JSON (*.json)")
        if path:
            snapshot = self.latest
            self.start_task("hardware_export", lambda: export_hardware(snapshot, path), self.export_complete)

    def export_temperature_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar temperaturas por sensor", "PC_CONTROL_temperaturas.csv", "CSV (*.csv)")
        if path:
            since = time.time()-self.pages["history"].period.currentData()
            self.start_task("thermal_csv", lambda: export_temperature_csv(self.database, path, since), self.export_complete)

    def export_complete(self, path):
        self.statusBar().showMessage(f"Arquivo salvo: {path}", 10000)
        if not self.exit_pending:
            QMessageBox.information(self, "Exportação concluída", f"Arquivo salvo em:\n{path}")

    def save_settings(self, updates):
        old = self.settings.snapshot()
        try:
            Settings.validate({**old, **updates})
            if updates["startup"] != old["startup"]:
                set_windows_startup(updates["startup"])
            try:
                self.settings.save(updates)
            except Exception:
                if updates["startup"] != old["startup"]:
                    set_windows_startup(old["startup"])
                raise
            QApplication.instance().setStyleSheet(stylesheet(self.settings.snapshot()))
            self.setWindowIcon(icon("logo", updates["accent"], 64))
            self.tray.setIcon(self.windowIcon())
            self.pages["settings"].status.setText("Configurações salvas e aplicadas.")
            self.start_task("prune", lambda: self.database.prune(int(updates["history_days"])))
            if self.latest:
                self.receive_snapshot(self.latest)
        except Exception as exc:
            QMessageBox.warning(self, "Configuração inválida", str(exc))

    @Slot()
    def exit_app(self):
        self.force_exit = True
        self.close()

    def closeEvent(self, event: QCloseEvent):
        if self.shutdown_done:
            self.tray.hide()
            event.accept()
            return
        if not self.force_exit and not self.exit_pending and self.settings.snapshot()["tray"] and self.tray.isVisible():
            self.hide()
            event.ignore()
            return
        event.ignore()
        if not self.exit_pending:
            self.exit_pending = True
            self.monitor.stop()
            self.sensors.stop()
            self.process_worker.stop()
            self.benchmark_cancel.set()
            self.centralWidget().setEnabled(False)
            self.statusBar().showMessage("Encerrando coletores e aguardando operações em andamento…")
            self.shutdown_timer = QTimer(self)
            self.shutdown_timer.timeout.connect(self.check_shutdown)
            self.shutdown_timer.start(100)

    @Slot()
    def check_shutdown(self):
        if not self.monitor.isRunning() and not self.sensors.isRunning() and not self.process_worker.isRunning() and not self.jobs and self.pool.activeThreadCount() == 0:
            self.shutdown_timer.stop()
            self.shutdown_done = True
            self.close()
            QApplication.instance().quit()
