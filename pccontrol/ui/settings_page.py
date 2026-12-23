from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLineEdit, QSpinBox,
                               QTableWidget, QTableWidgetItem, QHeaderView)

from pccontrol.ui.widgets import Card, Page, button, label, row


class SettingsPage(Page):
    def __init__(self, settings, save):
        super().__init__()
        self.settings = settings
        self.save_callback = save
        self.controls = {}
        values = settings.snapshot()
        appearance = Card("Aparência e atualização")
        form = QFormLayout()
        form.setSpacing(16)
        self.combo(form, "theme", "Tema", [("Escuro", "dark"), ("Claro", "light")], values)
        self.accent = QLineEdit(values["accent"])
        self.accent.setMaximumWidth(150)
        accent_row = QHBoxLayout()
        accent_row.addWidget(self.accent)
        accent_row.addWidget(button("Escolher cor", self.choose_color))
        accent_row.addStretch()
        form.addRow("Cor de destaque", accent_row)
        self.controls["accent"] = self.accent
        interval = QDoubleSpinBox()
        interval.setRange(.5, 10)
        interval.setSingleStep(.5)
        interval.setValue(values["interval"])
        interval.setSuffix(" s")
        form.addRow("Intervalo de atualização", interval)
        self.controls["interval"] = interval
        self.combo(form, "temperature_unit", "Unidade de temperatura", [("Celsius (°C)", "C"), ("Fahrenheit (°F)", "F")], values)
        self.combo(form, "chart_seconds", "Janela dos gráficos ao vivo", [("30 segundos", 30), ("2 minutos", 120), ("5 minutos", 300), ("15 minutos", 900), ("1 hora", 3600)], values)
        self.check(form, "chart_fill", "Preenchimento sob as curvas", values)
        appearance.layout.addLayout(form)
        self.layout.addWidget(appearance)
        behavior = Card("Aplicativo e dashboard")
        form = QFormLayout()
        self.check(form, "startup", "Iniciar com o Windows (somente este usuário)", values)
        self.check(form, "tray", "Minimizar para a bandeja ao fechar", values)
        self.check(form, "notifications", "Exibir notificações do sistema", values)
        for key, title in [("cpu", "Processador"), ("gpu", "GPU"), ("ram", "RAM"), ("disk", "Armazenamento")]:
            self.check(form, f"dashboard_{key}", f"Mostrar card de {title}", values)
        behavior.layout.addLayout(form)
        self.layout.addWidget(behavior)
        alerts = Card("Limites de alertas", "Use os limites recomendados pelo fabricante. As temperaturas de configuração e do banco de dados são sempre em °C.")
        form = QFormLayout()
        for key, title, lo, hi, suffix in [
            ("cpu_limit", "Uso da CPU", 1, 100, "%"), ("gpu_limit", "Uso da GPU", 1, 100, "%"),
            ("ram_limit", "Uso de RAM", 1, 100, "%"), ("disk_free_limit", "Espaço livre mínimo", 1, 50, "%"),
            ("temp_warning", "Temperatura de atenção", 20, 148, " °C"), ("temp_high", "Temperatura elevada", 21, 149, " °C"),
            ("temp_critical", "Temperatura crítica", 22, 150, " °C"), ("alert_seconds", "Duração antes de notificar", 0, 300, " s"),
            ("history_days", "Retenção do histórico", 1, 365, " dias")]:
            spin = QSpinBox()
            spin.setRange(lo, hi)
            spin.setValue(values[key])
            spin.setSuffix(suffix)
            form.addRow(title, spin)
            self.controls[key] = spin
        alerts.layout.addLayout(form)
        self.layout.addWidget(alerts)
        individual = Card("Limites por sensor", "Marque Personalizar apenas nos sensores que precisam de limites próprios. Os demais usam os limites gerais ou o crítico exposto pelo sensor.")
        self.sensors = QTableWidget(0, 5)
        self.sensors.setHorizontalHeaderLabels(["Componente / sensor", "Personalizar", "Atenção °C", "Elevada °C", "Crítica °C"])
        self.sensors.verticalHeader().hide()
        self.sensors.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.sensors.setMinimumHeight(200)
        self.sensor_controls = {}
        individual.layout.addWidget(self.sensors)
        self.layout.addWidget(individual)
        self.layout.addWidget(label(f"Dados locais: {settings.directory}\nAmostras a cada 5 s; retenção aplicada automaticamente. O aplicativo não envia telemetria.", muted=True, wrap=True))
        self.save_button = button("Salvar configurações", self.save, primary=True)
        self.layout.addLayout(row(self.save_button, button("Abrir pasta de dados", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(settings.directory))))))
        self.status = label("", muted=True, wrap=True)
        self.layout.addWidget(self.status)

    def check(self, form, key, title, values):
        widget = QCheckBox(title)
        widget.setChecked(values[key])
        form.addRow("", widget)
        self.controls[key] = widget

    def combo(self, form, key, title, items, values):
        widget = QComboBox()
        for name, value in items:
            widget.addItem(name, value)
        index = widget.findData(values[key])
        if index >= 0:
            widget.setCurrentIndex(index)
        form.addRow(title, widget)
        self.controls[key] = widget

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.accent.text()), self, "Cor de destaque")
        if color.isValid():
            self.accent.setText(color.name())

    def update_data(self, s, settings):
        readings = {x["id"]: f"{x.get('hardware') or ''} / {x['name']}" for x in s["sensors"] if x["kind"] == "Temperature"}
        for key in settings["component_limits"]:
            readings.setdefault(key, key+" (fora de leitura)")
        for key, name in readings.items():
            if key in self.sensor_controls:
                continue
            r = self.sensors.rowCount()
            self.sensors.insertRow(r)
            self.sensors.setItem(r, 0, QTableWidgetItem(name))
            check = QCheckBox()
            check.setChecked(key in settings["component_limits"])
            self.sensors.setCellWidget(r, 1, check)
            spins = []
            defaults = settings["component_limits"].get(key, {"warning": settings["temp_warning"], "high": settings["temp_high"], "critical": settings["temp_critical"]})
            for i, field in enumerate(("warning", "high", "critical"), 2):
                spin = QSpinBox()
                spin.setRange(20, 150)
                spin.setValue(int(defaults[field]))
                self.sensors.setCellWidget(r, i, spin)
                spins.append(spin)
            self.sensors.setRowHeight(r, 44)
            self.sensor_controls[key] = (check, spins)

    def save(self):
        updates = {}
        for key, widget in self.controls.items():
            if isinstance(widget, QCheckBox):
                updates[key] = widget.isChecked()
            elif isinstance(widget, QComboBox):
                updates[key] = widget.currentData()
            elif isinstance(widget, QLineEdit):
                updates[key] = widget.text().strip()
            else:
                updates[key] = widget.value()
        updates["component_limits"] = {key: dict(zip(("warning", "high", "critical"), [s.value() for s in spins]))
                                        for key, (check, spins) in self.sensor_controls.items() if check.isChecked()}
        self.save_callback(updates)
