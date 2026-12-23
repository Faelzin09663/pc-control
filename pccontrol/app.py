from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import multiprocessing
import os
import sys


def main():
    multiprocessing.freeze_support()
    from PySide6.QtCore import QLockFile, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    from pccontrol.config import Settings
    from pccontrol.ui.theme import stylesheet
    from pccontrol.ui.window import MainWindow

    if os.name == "nt":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PCControl.Desktop.1")
    app = QApplication(sys.argv)
    app.setApplicationName("PC CONTROL")
    app.setOrganizationName("PC CONTROL")
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    try:
        settings = Settings()
    except OSError as exc:
        QMessageBox.critical(None, "PC CONTROL", f"Não foi possível criar a pasta de dados locais:\n{exc}")
        return 1
    instance_lock = QLockFile(str(settings.directory / "app.lock"))
    instance_lock.setStaleLockTime(30000)
    if not instance_lock.tryLock(100):
        QMessageBox.information(None, "PC CONTROL", "O PC CONTROL já está aberto. Procure o ícone na bandeja do sistema.")
        return 0
    handler = RotatingFileHandler(settings.directory / "pccontrol.log", maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
    app.setStyleSheet(stylesheet(settings.snapshot()))

    def exception_handler(kind, value, tb):
        logging.critical("Exceção não tratada", exc_info=(kind, value, tb))
        QMessageBox.critical(None, "PC CONTROL", f"Ocorreu um erro inesperado:\n{value}\n\nDetalhes foram gravados no log da pasta de dados.")

    sys.excepthook = exception_handler
    window = MainWindow(settings)
    window.show()
    app.exec()
    instance_lock.unlock()
    return 0


if __name__ == "__main__":
    sys.exit(main())
