from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtSvg import QSvgRenderer


COLORS = {"cpu": "#43d9f2", "gpu": "#9b8afb", "ram": "#f4b86a", "disk": "#68dfb1", "up": "#a997fc"}

PATHS = {
    "overview": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 3v3m6-3v3M9 18v3m6-3v3M3 9h3m-3 6h3m12-6h3m-3 6h3"/>',
    "gpu": '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="13" cy="12" r="3.5"/><path d="M6 10v4m-1 7h5m8-3v3"/>',
    "ram": '<rect x="3" y="7" width="18" height="10" rx="1.5"/><path d="M7 10v4m5-4v4m5-4v4M6 17v3m4-3v3m4-3v3m4-3v3"/>',
    "disk": '<path d="M5 4h14l3 10v6H2v-6zM2 14h20m-5 3h1"/><circle cx="6" cy="17" r=".5"/>',
    "network": '<path d="M3 9a14 14 0 0 1 18 0M6 12a9 9 0 0 1 12 0m-9 3a4 4 0 0 1 6 0"/><circle cx="12" cy="19" r="1"/>',
    "processes": '<path d="M4 5h16M4 12h16M4 19h16m-12-16v4m8 3v4m-5 3v4"/>',
    "hardware": '<rect x="3" y="3" width="18" height="14" rx="2"/><path d="M8 21h8m-4-4v4m-5-11h3l2-4 2 7 2-3h2"/>',
    "thermal": '<path d="M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0Z"/><path d="M12 8v10m6-11h3m-3 4h2"/>',
    "health": '<path d="M12 3 3 6v6c0 5 9 9 9 9s9-4 9-9V6Z"/><path d="m8 12 3 3 5-6"/>',
    "benchmark": '<path d="M4 19V9m8 10V4m8 15v-7M2 21h20"/>',
    "history": '<path d="M3 11a9 9 0 1 1 2 7M3 4v7h7m2-5v6l4 2"/>',
    "settings": '<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3"/><circle cx="16" cy="17" r="3"/>',
    "export": '<path d="M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5"/>',
    "refresh": '<path d="M20 8a8 8 0 0 0-14-3L3 8m0-5v5h5m-4 8a8 8 0 0 0 14 3l3-3m0 5v-5h-5"/>',
    "logo": '<path d="M4 7V4h6M20 7V4h-6M4 17v3h6m10-3v3h-6M7 12h3l2-5 2 10 2-5h2"/>',
}


def icon(name, color="#93a4b8", size=24):
    body = PATHS.get(name, PATHS["hardware"])
    data = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    renderer = QSvgRenderer(QByteArray(data.encode()))
    pixmap = QPixmap(size*2, size*2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def palette(theme="dark"):
    return ({"bg": "#0b1017", "side": "#0f151e", "card": "#121b26", "raised": "#192433",
             "line": "#253141", "text": "#ecf3fc", "muted": "#8e9fb5"} if theme == "dark" else
            {"bg": "#edf2f7", "side": "#f8fbff", "card": "#ffffff", "raised": "#e5edf6",
             "line": "#cedae7", "text": "#15263a", "muted": "#53677e"})


def stylesheet(settings):
    c = palette(settings["theme"])
    a = settings["accent"]
    return f"""
        * {{ font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 13px; }}
        QMainWindow, QDialog, QWidget#Root {{ background: {c['bg']}; color: {c['text']}; }}
        QWidget {{ color: {c['text']}; }}
        QWidget#Sidebar {{ background: {c['side']}; border-right: 1px solid {c['line']}; }}
        QLabel {{ background: transparent; border: none; }}
        QLabel#Muted, QLabel[muted='true'] {{ color: {c['muted']}; }}
        QLabel#Eyebrow {{ color: {a}; font-size: 10px; font-weight: 700; letter-spacing: 2px; }}
        QLabel#PageTitle {{ font-size: 29px; font-weight: 700; letter-spacing: -1px; }}
        QLabel#CardTitle {{ font-size: 14px; font-weight: 600; }}
        QLabel#BigValue {{ font-size: 30px; font-weight: 600; }}
        QLabel#HeroName {{ font-size: 24px; font-weight: 650; letter-spacing: -.5px; }}
        QLabel#Badge {{ color: {a}; background: {c['raised']}; border-radius: 10px; padding: 5px 10px; font-size: 11px; }}
        QFrame#Card {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 14px; }}
        QFrame#Hero {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 16px; }}
        QFrame#Divider {{ background: {c['line']}; max-height: 1px; border: none; }}
        QPushButton {{ background: {c['raised']}; border: 1px solid {c['line']}; border-radius: 8px; padding: 8px 13px; font-weight: 600; }}
        QPushButton:hover {{ border-color: {a}; background: {c['card']}; }}
        QPushButton:pressed {{ background: {c['line']}; }}
        QPushButton:disabled {{ color: {c['muted']}; border-color: {c['line']}; }}
        QPushButton#Primary {{ background: {a}; color: #07141d; border: none; }}
        QPushButton#Danger {{ color: #ff8d9b; }}
        QPushButton#Nav {{ text-align: left; padding: 10px 13px; border: none; border-radius: 9px; background: transparent; color: {c['muted']}; font-weight: 500; }}
        QPushButton#Nav:hover {{ background: {c['raised']}; color: {c['text']}; }}
        QPushButton#Nav:checked {{ color: {a}; background: {c['raised']}; font-weight: 650; border-left: 3px solid {a}; }}
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateTimeEdit {{ background: {c['bg']}; border: 1px solid {c['line']}; border-radius: 7px; padding: 7px; min-height: 20px; selection-background-color: {a}; selection-color: #07141d; }}
        QLineEdit:focus, QComboBox:focus {{ border-color: {a}; }}
        QComboBox QAbstractItemView {{ background: {c['card']}; color: {c['text']}; selection-background-color: {c['raised']}; border: 1px solid {c['line']}; }}
        QScrollArea {{ background: transparent; border: none; }}
        QScrollArea > QWidget > QWidget {{ background: transparent; }}
        QScrollBar:vertical {{ background: transparent; width: 7px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {c['line']}; border-radius: 3px; min-height: 25px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
        QScrollBar:horizontal {{ background: transparent; height: 7px; }}
        QScrollBar::handle:horizontal {{ background: {c['line']}; border-radius: 3px; }}
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
        QTableWidget, QTableView, QTreeWidget {{ background: {c['card']}; alternate-background-color: {c['side']}; border: none; gridline-color: {c['line']}; selection-background-color: {c['raised']}; selection-color: {a}; outline: none; }}
        QTableWidget::item, QTableView::item, QTreeWidget::item {{ padding: 7px; border: none; }}
        QHeaderView::section {{ background: {c['card']}; color: {c['muted']}; border: none; border-bottom: 1px solid {c['line']}; padding: 9px 7px; font-size: 11px; font-weight: 600; }}
        QTableCornerButton::section {{ background: {c['card']}; border: none; }}
        QCheckBox {{ spacing: 9px; padding: 5px 0; }}
        QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {c['line']}; border-radius: 4px; background: {c['bg']}; }}
        QCheckBox::indicator:checked {{ background: {a}; border-color: {a}; }}
        QProgressBar {{ background: {c['raised']}; border: none; border-radius: 4px; height: 7px; text-align: center; }}
        QProgressBar::chunk {{ background: {a}; border-radius: 4px; }}
        QTabWidget::pane {{ border: none; background: transparent; }}
        QTabBar::tab {{ background: {c['raised']}; color: {c['muted']}; padding: 10px 17px; margin-right: 5px; border-radius: 7px; }}
        QTabBar::tab:selected {{ color: {a}; }}
        QTextEdit, QPlainTextEdit {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['line']}; border-radius: 10px; padding: 10px; }}
        QMenu {{ background: {c['card']}; border: 1px solid {c['line']}; padding: 5px; }}
        QMenu::item {{ padding: 8px 20px; border-radius: 4px; }}
        QMenu::item:selected {{ background: {c['raised']}; }}
        QToolTip {{ background: {c['raised']}; color: {c['text']}; border: 1px solid {c['line']}; padding: 6px; }}
        QStatusBar {{ background: {c['bg']}; color: {c['muted']}; font-size: 11px; }}
        QGroupBox {{ border: 1px solid {c['line']}; border-radius: 10px; margin-top: 18px; padding: 18px 12px 12px; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 5px; font-weight: 600; }}
    """
