from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QMainWindow

from shared.app import app_icon


class BaseToolWindow(QMainWindow):
    tool_closed = Signal()

    def __init__(self, title: str, minimum_size: tuple[int, int] = (820, 560)) -> None:
        super().__init__()
        self.setWindowTitle(title)
        self.setWindowIcon(app_icon())
        self.resize(*minimum_size)
        self.setMinimumSize(*minimum_size)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.tool_closed.emit()
        super().closeEvent(event)
