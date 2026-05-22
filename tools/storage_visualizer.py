import os
import stat
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, Qt, pyqtSignal as Signal
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from tools.base import BaseToolWindow

REPARSE_POINT_FLAG = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)


def format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if value < 1024 or unit == "PB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


def is_reparse_directory(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        stats = path.stat(follow_symlinks=False)
        attributes = getattr(stats, "st_file_attributes", 0)
        return bool(attributes & REPARSE_POINT_FLAG)
    except OSError:
        return False


def measure_path(path: Path) -> tuple[int, int, int]:
    skipped = 0
    excluded = 0
    try:
        if path.is_symlink():
            return 0, skipped, 1
        if path.is_file():
            return path.stat(follow_symlinks=False).st_size, skipped, excluded
        if not path.is_dir():
            return 0, skipped, excluded
        if is_reparse_directory(path):
            return 0, skipped, 1
    except OSError:
        return 0, 1, 0

    total_size = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as iterator:
                for entry in iterator:
                    try:
                        if entry.is_symlink():
                            excluded += 1
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            entry_stats = entry.stat(follow_symlinks=False)
                            attributes = getattr(entry_stats, "st_file_attributes", 0)
                            if attributes & REPARSE_POINT_FLAG:
                                excluded += 1
                                continue
                            stack.append(Path(entry.path))
                            continue
                        if entry.is_file(follow_symlinks=False):
                            total_size += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        skipped += 1
        except OSError:
            skipped += 1
    return total_size, skipped, excluded


@dataclass(slots=True)
class StorageEntry:
    path: Path
    name: str
    is_dir: bool
    size_bytes: int
    percent_of_parent: float


class StorageScanWorker(QObject):
    scan_ready = Signal(int, str, int)
    row_found = Signal(int, object)
    scan_finished = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, path: str, scan_id: int) -> None:
        super().__init__()
        self.path = Path(path)
        self.scan_id = scan_id

    def run(self) -> None:
        try:
            total_size, skipped, excluded = measure_path(self.path)
            self.scan_ready.emit(self.scan_id, str(self.path), total_size)

            child_entries: list[tuple[Path, bool]] = []
            try:
                with os.scandir(self.path) as iterator:
                    for entry in iterator:
                        try:
                            entry_path = Path(entry.path)
                            if entry.is_symlink():
                                excluded += 1
                                continue
                            is_dir = entry.is_dir(follow_symlinks=False)
                            if is_dir:
                                entry_stats = entry.stat(follow_symlinks=False)
                                attributes = getattr(entry_stats, "st_file_attributes", 0)
                                if attributes & REPARSE_POINT_FLAG:
                                    excluded += 1
                                    continue
                            child_entries.append((entry_path, is_dir))
                        except OSError:
                            skipped += 1
            except OSError as exc:
                raise RuntimeError(f"Unable to scan folder: {self.path}\n{exc}") from exc

            max_workers = min(16, max(4, (os.cpu_count() or 4) * 2))
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {executor.submit(measure_path, entry_path): (entry_path, is_dir) for entry_path, is_dir in child_entries}
                for future in as_completed(futures):
                    entry_path, is_dir = futures[future]
                    try:
                        size_bytes, child_skipped, child_excluded = future.result()
                    except Exception:
                        size_bytes, child_skipped, child_excluded = 0, 1, 0
                    skipped += child_skipped
                    excluded += child_excluded
                    percent = (size_bytes / total_size * 100.0) if total_size > 0 else 0.0
                    self.row_found.emit(
                        self.scan_id,
                        StorageEntry(
                            path=entry_path,
                            name=entry_path.name or str(entry_path),
                            is_dir=is_dir,
                            size_bytes=size_bytes,
                            percent_of_parent=percent,
                        ),
                    )

            self.scan_finished.emit(
                self.scan_id,
                {
                    "path": str(self.path),
                    "total_size": total_size,
                    "skipped": skipped,
                    "excluded": excluded,
                    "item_count": len(child_entries),
                },
            )
        except Exception as exc:
            self.failed.emit(self.scan_id, str(exc))


class StorageEntryRow(QFrame):
    clicked = Signal(Path, bool)

    def __init__(self, entry: StorageEntry, compact: bool = False) -> None:
        super().__init__()
        self.entry = entry
        self.compact = compact
        self.setObjectName("storageRowCompact" if compact else "storageRow")
        self.setFrameShape(QFrame.Shape.NoFrame)
        cursor = Qt.CursorShape.PointingHandCursor if entry.is_dir and not compact else Qt.CursorShape.ArrowCursor
        self.setCursor(QCursor(cursor))

        prefix = QLabel("EXPANDED" if compact else ("FOLDER" if entry.is_dir else "FILE"))
        prefix.setObjectName("itemType")
        name_label = QLabel(entry.name)
        name_label.setObjectName("itemName")
        size_label = QLabel(format_bytes(entry.size_bytes))
        size_label.setObjectName("itemSize")
        percent_label = QLabel(f"{entry.percent_of_parent:.1f}%")
        percent_label.setObjectName("itemPercent")

        progress = QProgressBar()
        progress.setRange(0, 1000)
        progress.setValue(max(0, min(1000, int(entry.percent_of_parent * 10))))
        progress.setTextVisible(False)
        progress.setFixedHeight(10 if compact else 12)
        progress.setStyleSheet(self._progress_style(entry.percent_of_parent))

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        header.addWidget(prefix)
        header.addWidget(name_label, 1)
        header.addWidget(size_label)
        header.addWidget(percent_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(progress)

    def _progress_style(self, percent: float) -> str:
        if percent > 50:
            chunk = "#b91c1c"
        elif percent >= 20:
            chunk = "#ea580c"
        else:
            chunk = "#2563eb"
        return (
            "QProgressBar { background: #1f2937; border: none; border-radius: 6px; }"
            f"QProgressBar::chunk {{ background: {chunk}; border-radius: 6px; }}"
        )

    def mousePressEvent(self, event) -> None:
        if not self.compact and self.entry.is_dir and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.entry.path, True)
        super().mousePressEvent(event)


class StorageVisualizerWindow(BaseToolWindow):
    def __init__(self) -> None:
        super().__init__("Storage Visualizer", (1040, 700))
        self.thread: QThread | None = None
        self.worker: StorageScanWorker | None = None
        self.scan_id = 0
        self.root_path: Path | None = None
        self.current_path: Path | None = None
        self.current_total_size = 0
        self.current_entries: list[StorageEntry] = []
        self.current_skipped = 0
        self.current_excluded = 0

        self.path_label = QLabel("No folder selected")
        self.path_label.setObjectName("pathLabel")
        self.summary_label = QLabel("Choose a folder to visualize its storage usage.")
        self.summary_label.setObjectName("summaryLabel")
        self.back_button = QPushButton("Back")
        self.browse_button = QPushButton("Browse")
        self.refresh_button = QPushButton("Refresh")
        self.breadcrumb_host = QWidget()
        self.breadcrumb_layout = QHBoxLayout(self.breadcrumb_host)
        self.breadcrumb_layout.setContentsMargins(0, 0, 0, 0)
        self.breadcrumb_layout.setSpacing(6)

        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 0, 0, 0)
        self.results_layout.setSpacing(10)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.results_container)

        self._build_ui()
        self._connect_signals()
        self._apply_style()
        self._update_navigation_state()
        self._show_empty("Select a folder to begin.")

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow { background: #050816; }
            QWidget { color: #e5ecff; font-size: 13px; }
            QLabel#heroTitle { font-size: 28px; font-weight: 800; color: #f8fbff; }
            QLabel#heroBody, QLabel#summaryLabel { color: #9fb0d9; }
            QLabel#pathLabel { font-size: 16px; font-weight: 700; color: #f8fbff; }
            QLabel#emptyLabel { color: #6b7aa6; font-size: 15px; padding: 40px; }
            QFrame#chromeCard, QFrame#storageRow, QFrame#storageRowCompact, QFrame#branchNote {
                background: #0c1328;
                border: 1px solid #182243;
                border-radius: 18px;
            }
            QFrame#storageRowCompact { background: #0f1830; }
            QLabel#itemName { font-size: 15px; font-weight: 700; color: #f8fbff; }
            QLabel#itemType, QLabel#itemSize, QLabel#itemPercent, QLabel#branchLabel { color: #93a6d6; }
            QPushButton {
                background: #16203d;
                border: 1px solid #22315d;
                border-radius: 12px;
                padding: 10px 16px;
                color: #f8fbff;
                font-weight: 600;
            }
            QPushButton:hover { background: #1c2a52; }
            QPushButton:disabled { background: #0f172a; color: #63739d; border-color: #172033; }
            QScrollArea { border: none; background: transparent; }
            """
        )

    def _build_ui(self) -> None:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(22, 22, 22, 22)
        root.setSpacing(16)

        hero = QFrame()
        hero.setObjectName("chromeCard")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(18, 18, 18, 18)
        hero_layout.setSpacing(12)

        title = QLabel("Storage Visualizer")
        title.setObjectName("heroTitle")
        body = QLabel("Pick a folder, sort its first layer by size, then click a folder to expand only that branch.")
        body.setObjectName("heroBody")
        body.setWordWrap(True)

        button_row = QHBoxLayout()
        button_row.setSpacing(10)
        button_row.addWidget(self.back_button)
        button_row.addWidget(self.refresh_button)
        button_row.addWidget(self.browse_button)
        button_row.addStretch(1)

        hero_layout.addWidget(title)
        hero_layout.addWidget(body)
        hero_layout.addLayout(button_row)
        hero_layout.addWidget(self.path_label)
        hero_layout.addWidget(self.summary_label)
        hero_layout.addWidget(self.breadcrumb_host)

        root.addWidget(hero)
        root.addWidget(self.scroll_area, 1)
        self.setCentralWidget(page)

    def _connect_signals(self) -> None:
        self.back_button.clicked.connect(self.go_back_one_level)
        self.refresh_button.clicked.connect(self.refresh_current)
        self.browse_button.clicked.connect(self.choose_folder)

    def choose_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Select Folder to Scan", str(self.current_path or Path.home()))
        if selected:
            path = Path(selected)
            self.root_path = path
            self.start_scan(path)

    def refresh_current(self) -> None:
        if self.current_path is not None:
            self.start_scan(self.current_path)

    def go_back_one_level(self) -> None:
        if self.current_path is None or self.root_path is None:
            return
        if self.current_path == self.root_path:
            return
        self.start_scan(self.current_path.parent)

    def _update_navigation_state(self) -> None:
        has_path = self.current_path is not None
        at_root = self.current_path is None or self.root_path is None or self.current_path == self.root_path
        self.refresh_button.setEnabled(has_path)
        self.back_button.setEnabled(has_path and not at_root)

    def _clear_results_layout(self) -> None:
        while self.results_layout.count():
            item = self.results_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _show_empty(self, message: str) -> None:
        self._clear_results_layout()
        empty_label = QLabel(message)
        empty_label.setObjectName("emptyLabel")
        empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.results_layout.addWidget(empty_label)
        self.results_layout.addStretch(1)

    def _branch_chain(self) -> list[Path]:
        if self.root_path is None or self.current_path is None:
            return []
        chain: list[Path] = []
        node = self.current_path
        while True:
            chain.append(node)
            if node == self.root_path:
                break
            if node.parent == node:
                break
            node = node.parent
        return list(reversed(chain))

    def _update_breadcrumbs(self) -> None:
        while self.breadcrumb_layout.count():
            item = self.breadcrumb_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for index, path in enumerate(self._branch_chain()):
            label = path.name or path.drive or str(path)
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, target=path: self.start_scan(target))
            self.breadcrumb_layout.addWidget(button)
            if index < len(self._branch_chain()) - 1:
                chevron = QLabel(">")
                chevron.setStyleSheet("color: #6f82b5;")
                self.breadcrumb_layout.addWidget(chevron)
        self.breadcrumb_layout.addStretch(1)

    def set_loading_state(self, loading: bool) -> None:
        self.browse_button.setEnabled(not loading)
        self.refresh_button.setEnabled(not loading and self.current_path is not None)
        at_root = self.current_path is None or self.root_path is None or self.current_path == self.root_path
        self.back_button.setEnabled(not loading and self.current_path is not None and not at_root)
        if loading:
            self.current_entries = []
            self._show_empty("Scanning folder contents...")

    def start_scan(self, path: Path) -> None:
        self.current_path = path
        self.current_total_size = 0
        self.current_skipped = 0
        self.current_excluded = 0
        self.current_entries = []
        self.scan_id += 1
        active_scan = self.scan_id

        self.path_label.setText(str(path))
        self.summary_label.setText("Preparing scan...")
        self._update_breadcrumbs()
        self.set_loading_state(True)

        thread = QThread(self)
        worker = StorageScanWorker(str(path), active_scan)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.scan_ready.connect(self.on_scan_ready)
        worker.row_found.connect(self.on_row_found)
        worker.scan_finished.connect(self.on_scan_finished)
        worker.failed.connect(self.on_scan_failed)
        worker.scan_finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.scan_finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda: self._clear_worker_refs(thread))

        self.thread = thread
        self.worker = worker
        thread.start()

    def _clear_worker_refs(self, finished_thread: QThread) -> None:
        if self.thread is finished_thread:
            self.thread = None
            self.worker = None

    def _render_entries(self) -> None:
        self._clear_results_layout()

        if self.current_path is not None and self.root_path is not None and self.current_path != self.root_path:
            branch_note = QFrame()
            branch_note.setObjectName("branchNote")
            branch_layout = QVBoxLayout(branch_note)
            branch_layout.setContentsMargins(14, 12, 14, 12)
            branch_layout.setSpacing(8)

            note = QLabel("Focused branch")
            note.setObjectName("branchLabel")
            branch_layout.addWidget(note)

            for path in self._branch_chain()[1:]:
                percent = 100.0 if path == self.current_path else 0.0
                size_bytes = self.current_total_size if path == self.current_path else 0
                entry = StorageEntry(
                    path=path,
                    name=path.name or str(path),
                    is_dir=True,
                    size_bytes=size_bytes,
                    percent_of_parent=percent,
                )
                branch_layout.addWidget(StorageEntryRow(entry, compact=True))

            self.results_layout.addWidget(branch_note)

        if not self.current_entries:
            empty_label = QLabel("No eligible files or folders were found in this location.")
            empty_label.setObjectName("emptyLabel")
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.results_layout.addWidget(empty_label)
            self.results_layout.addStretch(1)
            return

        sorted_entries = sorted(self.current_entries, key=lambda entry: entry.size_bytes, reverse=True)
        for entry in sorted_entries:
            row = StorageEntryRow(entry)
            row.clicked.connect(self.on_row_clicked)
            self.results_layout.addWidget(row)
        self.results_layout.addStretch(1)

    def on_scan_ready(self, scan_id: int, path: str, total_size: int) -> None:
        if scan_id != self.scan_id or self.current_path is None or str(self.current_path) != path:
            return
        self.current_total_size = total_size
        self.summary_label.setText(f"Scanning {path} | total size {format_bytes(total_size)}")

    def on_row_found(self, scan_id: int, entry: StorageEntry) -> None:
        if scan_id != self.scan_id:
            return
        self.current_entries.append(entry)
        self._render_entries()

    def on_row_clicked(self, path: Path, is_dir: bool) -> None:
        if is_dir:
            self.start_scan(path)

    def on_scan_finished(self, scan_id: int, result: dict) -> None:
        if scan_id != self.scan_id:
            return
        self.current_skipped = result["skipped"]
        self.current_excluded = result["excluded"]
        self.set_loading_state(False)
        self._update_navigation_state()
        self._update_breadcrumbs()
        self._render_entries()
        self.summary_label.setText(
            f"{result['item_count']} items | total {format_bytes(result['total_size'])} | "
            f"skipped {result['skipped']} inaccessible | excluded {result['excluded']} linked entries"
        )

    def on_scan_failed(self, scan_id: int, message: str) -> None:
        if scan_id != self.scan_id:
            return
        self.set_loading_state(False)
        self._update_navigation_state()
        self._show_empty("Scan failed.")
        self.summary_label.setText(message)
