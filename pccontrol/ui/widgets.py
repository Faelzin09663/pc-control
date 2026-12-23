from __future__ import annotations

from collections import deque
import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEasingCurve, Property, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QPushButton, QScrollArea, QSizePolicy, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from pccontrol.ui.theme import COLORS, icon, palette

NA = "Não disponível"


def number(value, unit="", digits=1):
    return f"{value:,.{digits}f}{unit}".replace(",", " ") if value is not None else "—"


def byte_size(value, rate=False):
    if value is None:
        return "—"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(value) < 1024 or unit == "PiB":
            return f"{value:.1f} {unit}" + ("/s" if rate else "")
        value /= 1024


def duration(seconds):
    if seconds is None:
        return "—"
    seconds = int(seconds)
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes = seconds//60
    return (f"{days}d " if days else "") + f"{hours:02d}h {minutes:02d}m"


def temperature(value, settings):
    if value is None:
        return "—"
    return f"{value*9/5+32:.1f} °F" if settings["temperature_unit"] == "F" else f"{value:.1f} °C"


def label(text="", object_name=None, muted=False, wrap=False):
    widget = QLabel(text)
    if object_name:
        widget.setObjectName(object_name)
    if muted:
        widget.setProperty("muted", True)
    widget.setWordWrap(wrap)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def button(text, callback, primary=False, name=None):
    widget = QPushButton(text)
    if name:
        widget.setIcon(icon(name))
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        widget.setObjectName("Primary")
    widget.clicked.connect(callback)
    return widget


def row(*widgets, stretch=False):
    layout = QHBoxLayout()
    layout.setSpacing(12)
    for widget in widgets:
        layout.addWidget(widget, 1 if stretch else 0)
    return layout


class Card(QFrame):
    def __init__(self, title=None, subtitle=None):
        super().__init__()
        self.setObjectName("Card")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(20, 18, 20, 18)
        self.layout.setSpacing(12)
        if title:
            self.layout.addWidget(label(title, "CardTitle"))
        if subtitle:
            self.layout.addWidget(label(subtitle, muted=True, wrap=True))


class Page(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.body = QWidget()
        self.layout = QVBoxLayout(self.body)
        self.layout.setContentsMargins(0, 0, 9, 0)
        self.layout.setSpacing(16)
        self.setWidget(self.body)


class Ring(QWidget):
    def __init__(self, color, size=94, percent=True):
        super().__init__()
        self.color = color
        self.percent = percent
        self._value = 0.0
        self.available = False
        self.dark = True
        self.setFixedSize(size, size)
        self.animation = QPropertyAnimation(self, b"value", self)
        self.animation.setDuration(450)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_value(self):
        return self._value

    def _set_value(self, value):
        self._value = value
        self.update()

    value = Property(float, _get_value, _set_value)

    def set_value(self, value, settings):
        self.dark = settings["theme"] == "dark"
        self.available = value is not None
        self.animation.stop()
        self.animation.setStartValue(self._value)
        self.animation.setEndValue(float(value or 0))
        self.animation.start()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(7, 7, self.width()-14, self.height()-14)
        p.setPen(QPen(QColor("#263344" if self.dark else "#dce6ef"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, 90*16, -360*16)
        p.setPen(QPen(QColor(self.color), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self.available:
            p.drawArc(rect, 90*16, -int(min(100, self._value)*360/100*16))
        p.setPen(QColor("#ecf3fc" if self.dark else "#15263a"))
        p.setFont(QFont("Segoe UI", 18, QFont.Weight.DemiBold))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, (f"{self._value:.0f}" + ("%" if self.percent else "")) if self.available else "—")
        p.end()


class Chart(QWidget):
    def __init__(self, names, colors=None, percent=False, height=160, mini=False, unit="%", absolute_time=False):
        super().__init__()
        self.names = names
        self.colors = colors or [COLORS["cpu"], COLORS["gpu"], COLORS["ram"]]
        self.percent, self.mini, self.unit = percent, mini, unit
        self.absolute_time = absolute_time
        self.history = deque(maxlen=7200)
        self.plot = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem(orientation="bottom")} if absolute_time else None)
        self.plot.setMinimumHeight(height)
        self.plot.setMaximumHeight(height)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.showGrid(x=False, y=not mini, alpha=.12)
        self.plot.getPlotItem().setContentsMargins(0, 0, 0, 0)
        self.plot.setClipToView(True)
        if mini:
            self.plot.hideAxis("left")
            self.plot.hideAxis("bottom")
        else:
            self.plot.setLabel("left", unit)
            self.plot.setLabel("bottom", "data e hora" if absolute_time else "segundos")
        self.curves = []
        for index, name in enumerate(names):
            color = self.colors[index % len(self.colors)]
            curve = self.plot.plot(pen=pg.mkPen(color, width=1.8), connect="finite", name=name)
            self.curves.append(curve)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        if not mini and len(names) > 1:
            legend = QHBoxLayout()
            for i, name in enumerate(names):
                marker = label(f"●  {name}")
                marker.setStyleSheet(f"color: {self.colors[i % len(self.colors)]}; font-size: 11px;")
                legend.addWidget(marker)
            legend.addStretch()
            layout.addLayout(legend)
        layout.addWidget(self.plot)
        if percent:
            self.plot.setYRange(0, 100, padding=.02)

    def push(self, timestamp, values, settings):
        self.history.append((timestamp, list(values)))
        cutoff = timestamp-settings["chart_seconds"]
        while self.history and self.history[0][0] < cutoff:
            self.history.popleft()
        self.draw(settings)

    def draw(self, settings):
        c = palette(settings["theme"])
        self.plot.setBackground(c["card"])
        for axis in ("left", "bottom"):
            self.plot.getAxis(axis).setTextPen(c["muted"])
            self.plot.getAxis(axis).setPen(c["line"])
        if not self.mini:
            y_unit = "°F" if self.unit == "°C" and settings["temperature_unit"] == "F" else self.unit
            self.plot.setLabel("left", y_unit, color=c["muted"])
            self.plot.setLabel("bottom", "data e hora" if self.absolute_time else "segundos", color=c["muted"])
        if not self.history:
            return
        latest = self.history[-1][0]
        x = np.array([t if self.absolute_time else t-latest for t, _ in self.history], dtype=float)
        use_fahrenheit = self.unit == "°C" and settings["temperature_unit"] == "F"
        for i, curve in enumerate(self.curves):
            y = np.array([values[i] if i < len(values) and values[i] is not None else np.nan for _, values in self.history], dtype=float)
            if use_fahrenheit:
                y = y*9/5+32
            fill = QColor(self.colors[i % len(self.colors)])
            fill.setAlpha(18 if settings["chart_fill"] else 0)
            curve.setFillLevel(0 if settings["chart_fill"] else None)
            curve.setBrush(fill)
            curve.setData(x, y, symbol="o" if len(x) == 1 and np.isfinite(y).any() else None, symbolSize=4,
                          symbolBrush=self.colors[i % len(self.colors)], symbolPen=None)
        if self.absolute_time:
            span = max(60, min(settings["chart_seconds"], latest-self.history[0][0]))
            self.plot.setXRange(latest-span, latest+span*.015, padding=0)
        else:
            self.plot.setXRange(-settings["chart_seconds"], 0, padding=0)


class MetricCard(Card):
    def __init__(self, key, title):
        super().__init__()
        self.color = COLORS[key]
        heading = QHBoxLayout()
        ico = label()
        ico.setPixmap(icon(key, self.color, 20).pixmap(20, 20))
        heading.addWidget(ico)
        heading.addWidget(label(title, "CardTitle"))
        heading.addStretch()
        live = label("AO VIVO", muted=True)
        live.setStyleSheet("font-size: 9px; letter-spacing: 1px;")
        heading.addWidget(live)
        self.layout.addLayout(heading)
        values = QHBoxLayout()
        self.ring = Ring(self.color, 90)
        values.addWidget(self.ring)
        info = QVBoxLayout()
        self.value = label("Aguardando", "CardTitle")
        self.value.setWordWrap(True)
        self.detail = label("Coletando métricas", muted=True, wrap=True)
        info.addWidget(self.value)
        info.addWidget(self.detail)
        values.addLayout(info, 1)
        self.layout.addLayout(values)
        self.chart = Chart([title], [self.color], percent=True, height=42, mini=True)
        self.layout.addWidget(self.chart)
        self.setMinimumWidth(190)

    def update_data(self, timestamp, percent, text, detail, settings):
        self.ring.set_value(percent, settings)
        self.value.setText(text)
        self.detail.setText(detail)
        self.chart.push(timestamp, [percent], settings)


class Details(Card):
    def __init__(self, title, fields):
        super().__init__(title)
        self.fields = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(14)
        for i, (key, name) in enumerate(fields):
            grid.addWidget(label(name, muted=True), i, 0)
            value = label("—", wrap=True)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(value, i, 1)
            self.fields[key] = value
        grid.setColumnStretch(1, 1)
        self.layout.addLayout(grid)

    def update_values(self, values):
        for key, value in values.items():
            if key in self.fields:
                self.fields[key].setText(NA if value is None else str(value))


class SortItem(QTableWidgetItem):
    def __init__(self, value, display=None):
        super().__init__(str(display if display is not None else value if value is not None else "—"))
        self.setData(Qt.ItemDataRole.UserRole, value)
        self.setToolTip(self.text())

    def __lt__(self, other):
        a, b = self.data(Qt.ItemDataRole.UserRole), other.data(Qt.ItemDataRole.UserRole)
        if a is None:
            return b is not None
        if b is None:
            return False
        if isinstance(a, (float, int)) and isinstance(b, (float, int)):
            return a < b
        return str(a).lower() < str(b).lower()


class DataTable(QTableWidget):
    def __init__(self, headers, height=240):
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSortingEnabled(True)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.horizontalHeader().setDefaultSectionSize(140)
        self.verticalHeader().setDefaultSectionSize(38)
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def fill(self, rows):
        self.setSortingEnabled(False)
        self.setRowCount(len(rows))
        for r, row_data in enumerate(rows):
            for c, cell in enumerate(row_data):
                item = SortItem(*cell) if isinstance(cell, tuple) else SortItem(cell)
                self.setItem(r, c, item)
        self.setSortingEnabled(True)
