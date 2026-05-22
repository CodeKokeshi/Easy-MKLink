from pathlib import Path

from PyQt6.QtCore import QObject, QThread, pyqtSignal as Signal
from PyQt6.QtWidgets import (
    QApplication,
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
from shared.windows import is_running_as_admin, relaunch_junction_as_admin
from tools.base import BaseToolWindow


class JunctionWorker(QObject):
    log = Signal(str)
    finished = Signal(bool, str)

    def __init__(self, source_dir: str, destination_root: str) -> None:
        super().__init__()
        self.source_dir = Path(source_dir)
        self.destination_root = Path(destination_root)

    def run(self) -> None:
        try:
            self._run()
        except Exception as exc:  # pragma: no cover - UI safety net
            self.finished.emit(False, str(exc))

    def _run(self) -> None:
        source = self.source_dir.resolve(strict=False)
        destination_root = self.destination_root.resolve()
        if not destination_root.exists():
            raise RuntimeError(f"Destination root does not exist: {destination_root}")
        if not destination_root.is_dir():
            raise RuntimeError(f"Destination root is not a folder: {destination_root}")

        final_target = destination_root / source.name

        if source.exists() and not source.is_dir():
            raise RuntimeError(f"Source path is not a folder: {source}")
        if source.exists() and source == final_target:
            raise RuntimeError("Source and destination are the same folder.")
        if destination_root == source or destination_root in source.parents:
            raise RuntimeError("Destination root cannot be inside the source folder.")
        if source in destination_root.parents:
            raise RuntimeError("Destination root cannot be the source folder or a child of it.")
        if source.exists() and final_target.exists():
            raise RuntimeError(
                f"Destination folder already exists. Choose a different output folder or remove: {final_target}"
            )

        if source.exists():
            self.log.emit(f"Preparing move from: {source}")
            self.log.emit(f"Target folder will be: {final_target}")

            final_target.mkdir(parents=True, exist_ok=False)

            try:
                self._robocopy_move_folder(source, final_target, purge_source=True)
                self._remove_empty_source(source)
                self._create_junction(source, final_target)
            except Exception:
                if final_target.exists() and not source.exists():
                    self.log.emit("Move completed before failure. Source folder is missing; review manually before retry.")
                raise
        else:
            if not final_target.exists() or not final_target.is_dir():
                raise RuntimeError(
                    "Source folder is missing, and the expected moved folder was not found in the output directory."
                )
            self.log.emit(f"Source folder is already missing: {source}")
            self.log.emit(f"Found moved folder at: {final_target}")
            self._create_junction(source, final_target)

        self.finished.emit(
            True,
            f"Junction created successfully.\n\nSource: {source}\nTarget: {final_target}",
        )

    def _robocopy_move_folder(self, source: Path, final_target: Path, purge_source: bool) -> None:
        command = [
            "robocopy",
            str(source),
            str(final_target),
            "/E",
            "/R:2",
            "/W:1",
            "/XJ",
            "/NFL",
            "/NDL",
            "/NP",
        ]
        if purge_source:
            command.append("/MOVE")

        self.log.emit("Running robocopy to move all contents, including long paths.")
        self.log.emit("Command: " + quote_command(command))

        exit_code, output = run_command(command)
        if output:
            self.log.emit(output)
        if exit_code >= 8:
            raise RuntimeError(f"robocopy failed with exit code {exit_code}.")

    def _remove_empty_source(self, source: Path) -> None:
        self.log.emit("Removing the original folder shell before creating the junction.")
        if not source.exists():
            self.log.emit("Source folder already removed by robocopy.")
            return

        try:
            source.rmdir()
        except OSError as exc:
            raise RuntimeError(
                f"Failed to remove the original source folder. It is not empty or is still in use: {source}"
            ) from exc

        if source.exists():
            raise RuntimeError(f"Failed to remove the original source folder: {source}")

    def _create_junction(self, source: Path, final_target: Path) -> None:
        self.log.emit("Creating junction with mklink /J.")
        command = ["cmd", "/c", "mklink", "/J", str(source), str(final_target)]
        exit_code, output = run_command(command)
        if output:
            self.log.emit(output)
        if exit_code != 0:
            raise RuntimeError("mklink failed. Run the app from an elevated shell if Windows blocks junction creation.")


class JunctionToolWindow(BaseToolWindow):
    def __init__(self, autorun_source: str = "", autorun_destination: str = "", autorun: bool = False) -> None:
        super().__init__("Junction Tool", (860, 620))
        self.thread: QThread | None = None
        self.worker: JunctionWorker | None = None

        self.source_input = QLineEdit()
        self.source_input.setPlaceholderText(r"C:\Users\Aikawa\AppData\Local\Packages")
        self.source_input.setClearButtonEnabled(True)

        self.destination_input = QLineEdit()
        self.destination_input.setPlaceholderText(r"D:\RelocatedFolders")
        self.destination_input.setClearButtonEnabled(True)

        self.source_button = QPushButton("Browse...")
        self.destination_button = QPushButton("Browse...")
        self.start_button = QPushButton("Start")
        self.elevation_label = QLabel()
        self.elevation_label.setWordWrap(True)

        self.status_log = QPlainTextEdit()
        self.status_log.setReadOnly(True)
        self.status_log.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.source_input.setText(autorun_source)
        self.destination_input.setText(autorun_destination)

        self._build_ui()
        self._connect_signals()
        self._update_elevation_notice()
        self._apply_style()

        if autorun:
            self.append_log("Elevated instance started. Continuing requested operation.")
            self.start_process()

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow { background: #111827; }
            QWidget { color: #e5e7eb; font-size: 13px; }
            QLabel#heroTitle { font-size: 22px; font-weight: 700; color: #f9fafb; }
            QLabel#heroBody { color: #9ca3af; }
            QLineEdit, QPlainTextEdit {
                background: #0f172a;
                border: 1px solid #374151;
                border-radius: 10px;
                padding: 10px;
                color: #f3f4f6;
            }
            QPushButton {
                background: #2563eb;
                border: none;
                border-radius: 10px;
                padding: 10px 16px;
                color: white;
                font-weight: 600;
            }
            QPushButton:hover { background: #3b82f6; }
            QPushButton:disabled { background: #334155; color: #94a3b8; }
            """
        )

    def _build_ui(self) -> None:
        page = QWidget()
        root_layout = QVBoxLayout(page)
        root_layout.setContentsMargins(20, 20, 20, 20)
        root_layout.setSpacing(14)

        title = QLabel("Junction Tool")
        title.setObjectName("heroTitle")
        intro = QLabel("Move a folder to another drive or directory, then replace the original path with a junction.")
        intro.setObjectName("heroBody")
        intro.setWordWrap(True)
        root_layout.addWidget(title)
        root_layout.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)

        grid.addWidget(QLabel("Source Folder"), 0, 0)
        grid.addWidget(self.source_input, 0, 1)
        grid.addWidget(self.source_button, 0, 2)

        grid.addWidget(QLabel("Output Directory"), 1, 0)
        grid.addWidget(self.destination_input, 1, 1)
        grid.addWidget(self.destination_button, 1, 2)

        root_layout.addLayout(grid)

        notes = QLabel(
            "The selected source folder itself will be relocated into the output directory. "
            "Example: source `C:\\Path\\Packages`, output `D:\\Moved` becomes `D:\\Moved\\Packages`, "
            "and the original path becomes a junction."
        )
        notes.setWordWrap(True)
        root_layout.addWidget(notes)
        root_layout.addWidget(self.elevation_label)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.start_button.setMinimumWidth(140)
        button_row.addWidget(self.start_button)
        root_layout.addLayout(button_row)

        root_layout.addWidget(QLabel("Status"))
        root_layout.addWidget(self.status_log, 1)

        self.setCentralWidget(page)

    def _connect_signals(self) -> None:
        self.source_button.clicked.connect(self.pick_source_folder)
        self.destination_button.clicked.connect(self.pick_destination_folder)
        self.start_button.clicked.connect(self.start_process)

    def pick_source_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Select Source Folder")
        if selected:
            self.source_input.setText(selected)

    def pick_destination_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if selected:
            self.destination_input.setText(selected)

    def append_log(self, message: str) -> None:
        self.status_log.appendPlainText(message)

    def _update_elevation_notice(self) -> None:
        if is_running_as_admin():
            self.elevation_label.setText("Running elevated. Junction creation is allowed.")
        else:
            self.elevation_label.setText(
                "Not running as administrator. Press Start and Windows will prompt for elevation before creating the junction."
            )

    def set_running(self, running: bool) -> None:
        self.source_input.setEnabled(not running)
        self.destination_input.setEnabled(not running)
        self.source_button.setEnabled(not running)
        self.destination_button.setEnabled(not running)
        self.start_button.setEnabled(not running)
        self.start_button.setText("Working..." if running else "Start")

    def validate_inputs(self) -> tuple[bool, str]:
        source_text = self.source_input.text().strip()
        destination_text = self.destination_input.text().strip()

        if not source_text:
            return False, "Select a source folder."
        if not destination_text:
            return False, "Select an output directory."

        source = Path(source_text)
        destination = Path(destination_text)
        source_name = source.name

        if not source_name:
            return False, "The source folder path is invalid."
        if source.exists() and not source.is_dir():
            return False, "The source path must be a folder."
        if not destination.exists():
            return False, "The output directory does not exist."
        if not destination.is_dir():
            return False, "The output path must be a folder."
        if source.exists() and source.resolve() == destination.resolve():
            return False, "Source folder and output directory cannot be the same."
        if not source.exists():
            recovery_target = destination / source_name
            if not recovery_target.exists():
                return False, "The source folder does not exist."

        return True, ""

    def start_process(self) -> None:
        valid, message = self.validate_inputs()
        if not valid:
            QMessageBox.warning(self, "Input Error", message)
            return

        source = self.source_input.text().strip()
        destination = self.destination_input.text().strip()
        target_preview = str(Path(destination) / Path(source).name)

        if not is_running_as_admin():
            accepted = QMessageBox.question(
                self,
                "Administrator Required",
                "This operation needs administrator rights to create the junction.\n\n"
                "Windows will show a UAC prompt and then reopen this app elevated with the same paths.\n\n"
                "Continue?",
            )
            if accepted != QMessageBox.StandardButton.Yes:
                return

            launched = relaunch_junction_as_admin(source, destination)
            if not launched:
                QMessageBox.critical(
                    self,
                    "Elevation Failed",
                    "Windows did not start the elevated instance. Approve the UAC prompt or launch the app as administrator.",
                )
                return
            QApplication.instance().quit()
            return

        confirmation = QMessageBox.question(
            self,
            "Confirm Move",
            "This will move the selected folder, remove the original folder, and create a junction.\n\n"
            f"Source: {source}\n"
            f"Target: {target_preview}\n\n"
            "Continue?",
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return

        self.status_log.clear()
        self.append_log("Starting operation.")
        self.set_running(True)

        self.thread = QThread(self)
        self.worker = JunctionWorker(source, destination)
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
