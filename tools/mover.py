from pathlib import Path

from PyQt6.QtCore import QObject, QThread, pyqtSignal as Signal
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from shared.app import quote_command, run_command
from tools.base import BaseToolWindow


class MoveWorker(QObject):
    log = Signal(str)
    finished = Signal(bool, str)

    def __init__(self, source_path: str, destination_root: str, conflict_mode: str, folder_mode: str) -> None:
        super().__init__()
        self.source_path = Path(source_path)
        self.destination_root = Path(destination_root)
        self.conflict_mode = conflict_mode
        self.folder_mode = folder_mode

    def run(self) -> None:
        try:
            self._run()
        except Exception as exc:  # pragma: no cover - UI safety net
            self.finished.emit(False, str(exc))

    def _run(self) -> None:
        source = self.source_path.resolve(strict=False)
        destination_root = self.destination_root.resolve()

        if not source.exists():
            raise RuntimeError(f"Source path does not exist: {source}")
        if not destination_root.exists():
            raise RuntimeError(f"Destination directory does not exist: {destination_root}")
        if not destination_root.is_dir():
            raise RuntimeError(f"Destination path is not a folder: {destination_root}")

        final_target = destination_root / source.name if source.is_file() or self.folder_mode == "folder" else destination_root

        if source == final_target:
            raise RuntimeError("Source and destination are the same path.")
        if source.is_dir() and (destination_root == source or source in destination_root.parents):
            raise RuntimeError("Destination directory cannot be inside the source folder.")

        self.log.emit(f"Preparing move from: {source}")
        self.log.emit(f"Target path will be: {final_target}")

        if source.is_dir():
            self._move_folder(source, final_target)
        else:
            self._move_file(source, final_target)

        self.finished.emit(
            True,
            f"Move completed successfully.\n\nSource: {source}\nTarget: {final_target}",
        )

    def _move_folder(self, source: Path, final_target: Path) -> None:
        final_target.mkdir(parents=True, exist_ok=True)
        command = [
            "robocopy",
            str(source),
            str(final_target),
            "/E",
            "/MOVE",
            "/R:2",
            "/W:1",
            "/XJ",
            "/NFL",
            "/NDL",
            "/NP",
        ]
        if self.conflict_mode == "skip":
            command.extend(["/XO", "/XN", "/XC"])

        self.log.emit("Running robocopy for folder move.")
        self.log.emit("Command: " + quote_command(command))

        exit_code, output = run_command(command)
        if output:
            self.log.emit(output)
        if exit_code >= 8:
            raise RuntimeError(f"robocopy failed with exit code {exit_code}.")
        if source.exists():
            try:
                source.rmdir()
            except OSError as exc:
                if self.conflict_mode == "skip":
                    self.log.emit("Some source items remain because conflicting destination files were skipped.")
                    return
                raise RuntimeError(f"Folder contents moved, but the source folder still exists: {source}") from exc

    def _move_file(self, source: Path, final_target: Path) -> None:
        destination_root = final_target.parent
        if final_target.exists():
            if self.conflict_mode == "skip":
                self.log.emit(f"Skipping file because destination already exists: {final_target}")
                return
            final_target.unlink()
            self.log.emit(f"Replacing existing destination file: {final_target}")

        command = [
            "robocopy",
            str(source.parent),
            str(destination_root),
            source.name,
            "/MOV",
            "/R:2",
            "/W:1",
            "/NFL",
            "/NDL",
            "/NP",
        ]

        self.log.emit("Running robocopy for file move.")
        self.log.emit("Command: " + quote_command(command))

        exit_code, output = run_command(command)
        if output:
            self.log.emit(output)
        if exit_code >= 8:
            raise RuntimeError(f"robocopy failed with exit code {exit_code}.")
        if source.exists() or not final_target.exists():
            raise RuntimeError("File move did not complete as expected.")


class MoverToolWindow(BaseToolWindow):
    def __init__(self) -> None:
        super().__init__("App Mover", (860, 620))
        self.thread: QThread | None = None
        self.worker: MoveWorker | None = None

        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText(r"C:\Path\To\FileOrFolder")
        self.source_input.setClearButtonEnabled(True)

        self.destination_input = QLineEdit()
        self.destination_input.setPlaceholderText(r"D:\MovedItems")
        self.destination_input.setClearButtonEnabled(True)

        self.folder_mode = QComboBox()
        self.folder_mode.addItem("Move folder contents into destination", "contents")
        self.folder_mode.addItem("Move folder into destination", "folder")

        self.conflict_mode = QComboBox()
        self.conflict_mode.addItem("Replace", "replace")
        self.conflict_mode.addItem("Skip", "skip")

        self.browse_file_button = QPushButton("File...")
        self.browse_folder_button = QPushButton("Folder...")
        self.destination_button = QPushButton("Browse...")
        self.start_button = QPushButton("Move")

        self.status_log = QPlainTextEdit()
        self.status_log.setReadOnly(True)
        self.status_log.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._build_ui()
        self._connect_signals()
        self._apply_style()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow { background: #0b1220; }
            QWidget { color: #e2e8f0; font-size: 13px; }
            QLabel#heroTitle { font-size: 22px; font-weight: 700; color: #f8fafc; }
            QLabel#heroBody { color: #94a3b8; }
            QLineEdit, QPlainTextEdit, QComboBox {
                background: #111827;
                border: 1px solid #334155;
                border-radius: 10px;
                padding: 10px;
                color: #f8fafc;
            }
            QComboBox QAbstractItemView {
                background: #111827;
                color: #f8fafc;
                selection-background-color: #1d4ed8;
            }
            QPushButton {
                background: #0f766e;
                border: none;
                border-radius: 10px;
                padding: 10px 16px;
                color: white;
                font-weight: 600;
            }
            QPushButton:hover { background: #0d9488; }
            QPushButton:disabled { background: #334155; color: #94a3b8; }
            """
        )

    def _build_ui(self) -> None:
        page = QWidget()
        root_layout = QVBoxLayout(page)
        root_layout.setContentsMargins(20, 20, 20, 20)
        root_layout.setSpacing(14)

        title = QLabel("App Mover")
        title.setObjectName("heroTitle")
        intro = QLabel("Move a file or folder into another directory using robocopy to handle long paths better than Explorer.")
        intro.setObjectName("heroBody")
        intro.setWordWrap(True)
        root_layout.addWidget(title)
        root_layout.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)

        source_buttons = QHBoxLayout()
        source_buttons.setSpacing(8)
        source_buttons.addWidget(self.browse_file_button)
        source_buttons.addWidget(self.browse_folder_button)

        source_button_host = QWidget()
        source_button_host.setLayout(source_buttons)

        grid.addWidget(QLabel("Source Path"), 0, 0)
        grid.addWidget(self.source_input, 0, 1)
        grid.addWidget(source_button_host, 0, 2)

        grid.addWidget(QLabel("Destination Directory"), 1, 0)
        grid.addWidget(self.destination_input, 1, 1)
        grid.addWidget(self.destination_button, 1, 2)

        grid.addWidget(QLabel("Folder Behavior"), 2, 0)
        grid.addWidget(self.folder_mode, 2, 1, 1, 2)

        grid.addWidget(QLabel("On Conflict"), 3, 0)
        grid.addWidget(self.conflict_mode, 3, 1)

        root_layout.addLayout(grid)

        notes = QLabel(
            "This tool only moves the selected file or folder. It does not create a junction. "
            "By default, selecting a folder moves that folder's contents directly into the destination directory."
        )
        notes.setWordWrap(True)
        root_layout.addWidget(notes)

        hint = QLabel(
            "Hint: Junction Tool relocates the selected folder itself into a new same-named folder. "
            "App Mover defaults to moving a selected folder's contents into the destination instead."
        )
        hint.setWordWrap(True)
        root_layout.addWidget(hint)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.start_button.setMinimumWidth(140)
        button_row.addWidget(self.start_button)
        root_layout.addLayout(button_row)

        root_layout.addWidget(QLabel("Status"))
        root_layout.addWidget(self.status_log, 1)

        self.setCentralWidget(page)

    def _connect_signals(self) -> None:
        self.browse_file_button.clicked.connect(self.pick_source_file)
        self.browse_folder_button.clicked.connect(self.pick_source_folder)
        self.destination_button.clicked.connect(self.pick_destination_folder)
        self.start_button.clicked.connect(self.start_process)

    def pick_source_file(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(self, "Select Source File")
        if selected:
            self.source_input.setText(selected)

    def pick_source_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Select Source Folder")
        if selected:
            self.source_input.setText(selected)

    def pick_destination_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Select Destination Directory")
        if selected:
            self.destination_input.setText(selected)

    def append_log(self, message: str) -> None:
        self.status_log.appendPlainText(message)

    def set_running(self, running: bool) -> None:
        self.source_input.setEnabled(not running)
        self.destination_input.setEnabled(not running)
        self.folder_mode.setEnabled(not running)
        self.conflict_mode.setEnabled(not running)
        self.browse_file_button.setEnabled(not running)
        self.browse_folder_button.setEnabled(not running)
        self.destination_button.setEnabled(not running)
        self.start_button.setEnabled(not running)
        self.start_button.setText("Working..." if running else "Move")

    def validate_inputs(self) -> tuple[bool, str]:
        source_text = self.source_input.text().strip()
        destination_text = self.destination_input.text().strip()

        if not source_text:
            return False, "Select a source file or folder."
        if not destination_text:
            return False, "Select a destination directory."

        source = Path(source_text)
        destination = Path(destination_text)

        if not source.exists():
            return False, "The source path does not exist."
        if not destination.exists():
            return False, "The destination directory does not exist."
        if not destination.is_dir():
            return False, "The destination path must be a folder."
        if source.resolve() == destination.resolve():
            return False, "Source and destination cannot be the same path."
        if source.is_dir() and (
            destination.resolve() == source.resolve() or source.resolve() in destination.resolve().parents
        ):
            return False, "Destination directory cannot be inside the source folder."

        return True, ""

    def start_process(self) -> None:
        valid, message = self.validate_inputs()
        if not valid:
            QMessageBox.warning(self, "Input Error", message)
            return

        source = self.source_input.text().strip()
        destination = self.destination_input.text().strip()
        source_path = Path(source)
        if source_path.exists() and source_path.is_dir() and self.folder_mode.currentData() == "contents":
            target_preview = destination
        else:
            target_preview = str(Path(destination) / source_path.name)
        conflict_label = self.conflict_mode.currentText()
        folder_label = self.folder_mode.currentText()

        confirmation = QMessageBox.question(
            self,
            "Confirm Move",
            "This will move the selected item into the destination directory.\n\n"
            f"Source: {source}\n"
            f"Target: {target_preview}\n"
            f"Folder behavior: {folder_label}\n"
            f"Conflicts: {conflict_label}\n\n"
            "Continue?",
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return

        self.status_log.clear()
        self.append_log("Starting move.")
        self.set_running(True)

        self.thread = QThread(self)
        self.worker = MoveWorker(
            source,
            destination,
            self.conflict_mode.currentData(),
            self.folder_mode.currentData(),
        )
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.log.connect(self.append_log)
        self.worker.finished.connect(self.on_worker_finished)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.finished.connect(self._clear_thread_refs)

        self.thread.start()

    def _clear_thread_refs(self) -> None:
        self.thread = None
        self.worker = None

    def on_worker_finished(self, success: bool, message: str) -> None:
        self.set_running(False)
        if success:
            self.append_log("Completed successfully.")
            QMessageBox.information(self, "Done", message)
        else:
            self.append_log("Operation failed.")
            self.append_log(message)
            QMessageBox.critical(self, "Failed", message)
