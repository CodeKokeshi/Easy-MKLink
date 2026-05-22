from collections.abc import Callable

from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.app import app_icon
from tools.base import BaseToolWindow
from tools.junction import JunctionToolWindow
from tools.mover import MoverToolWindow
from tools.storage_visualizer import StorageVisualizerWindow


class ToolCard(QFrame):
    def __init__(self, title: str, description: str, button_text: str, accent: str) -> None:
        super().__init__()
        self.button = QPushButton(button_text)
        self.setObjectName("toolCard")
        self.setProperty("accent", accent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        body_label = QLabel(description)
        body_label.setObjectName("cardBody")
        body_label.setWordWrap(True)

        layout.addWidget(title_label)
        layout.addWidget(body_label, 1)
        action_row = QHBoxLayout()
        action_row.addStretch(1)
        action_row.addWidget(self.button)
        layout.addLayout(action_row)


class LauncherWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.active_tool: BaseToolWindow | None = None
        self.setWindowTitle("Easy MKLink")
        self.setWindowIcon(app_icon())
        self.resize(980, 640)
        self.setMinimumSize(900, 600)
        self._build_ui()
        self._apply_style()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QWidget { background: #07111f; color: #edf2ff; font-size: 13px; }
            QLabel#title { font-size: 34px; font-weight: 800; color: #f8fbff; }
            QLabel#subtitle { font-size: 15px; color: #9db1d9; }
            QFrame#heroCard, QFrame#toolCard {
                background: #0d1728;
                border: 1px solid #1b2740;
                border-radius: 22px;
            }
            QLabel#cardTitle { font-size: 20px; font-weight: 700; color: #f8fbff; }
            QLabel#cardBody { color: #95a8cf; line-height: 1.4; }
            QPushButton {
                background: #1d4ed8;
                border: none;
                border-radius: 12px;
                padding: 11px 18px;
                color: white;
                font-weight: 700;
            }
            QPushButton:hover { background: #2563eb; }
            """
        )

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(18)

        hero = QFrame()
        hero.setObjectName("heroCard")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(22, 22, 22, 22)
        hero_layout.setSpacing(8)

        title = QLabel("MKLink Automation")
        title.setObjectName("title")
        subtitle = QLabel("Choose one tool. Each launches in its own dedicated window and returns here when closed.")
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)

        hero_layout.addWidget(title)
        hero_layout.addWidget(subtitle)

        root.addWidget(hero)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)

        junction = ToolCard(
            "Junction Tool",
            "Relocate a folder, then replace its original path with a Windows junction.",
            "Open Junction Tool",
            "#2563eb",
        )
        mover = ToolCard(
            "App Mover",
            "Move files or folders with robocopy-based behavior tuned for long Windows paths.",
            "Open App Mover",
            "#0f766e",
        )
        visualizer = ToolCard(
            "Storage Visualizer",
            "Scan a folder, rank its contents by size, and drill down through storage-heavy subfolders.",
            "Open Visualizer",
            "#9333ea",
        )

        junction.button.clicked.connect(lambda: self.open_tool(JunctionToolWindow))
        mover.button.clicked.connect(lambda: self.open_tool(MoverToolWindow))
        visualizer.button.clicked.connect(lambda: self.open_tool(StorageVisualizerWindow))

        grid.addWidget(junction, 0, 0)
        grid.addWidget(mover, 0, 1)
        grid.addWidget(visualizer, 1, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(1, 1)

        root.addLayout(grid, 1)

    def open_tool(self, factory: Callable[[], BaseToolWindow]) -> None:
        if self.active_tool is not None:
            return
        tool = factory()
        tool.tool_closed.connect(self.on_tool_closed)
        self.active_tool = tool
        self.hide()
        tool.show()

    def on_tool_closed(self) -> None:
        self.active_tool = None
        self.show()
