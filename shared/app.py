import shlex
import subprocess
import sys
from pathlib import Path

from PyQt6.QtGui import QIcon


def run_command(command: list[str]) -> tuple[int, str]:
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    output = "\n".join(
        part.strip()
        for part in (completed.stdout, completed.stderr)
        if part and part.strip()
    )
    return completed.returncode, output


def quote_command(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def resource_path(name: str) -> Path:
    return base_dir() / name


def app_icon() -> QIcon:
    ico_path = resource_path("move_icon.ico")
    png_path = resource_path("move_icon.png")

    if ico_path.exists():
        return QIcon(str(ico_path))
    if png_path.exists():
        return QIcon(str(png_path))
    return QIcon()
