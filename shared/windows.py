import ctypes
import subprocess
import sys
from pathlib import Path


def set_windows_app_id() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aikawa.MKLinkAutomation")
    except Exception:
        pass


def is_running_as_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def build_windows_params(parts: list[str]) -> str:
    return subprocess.list2cmdline(parts)


def relaunch_junction_as_admin(source: str, destination: str) -> bool:
    if getattr(sys, "frozen", False):
        executable = sys.executable
        params = build_windows_params(["--elevated", "--autorun", "--source", source, "--destination", destination])
    else:
        executable = sys.executable
        params = build_windows_params(
            [str(Path(__file__).resolve().parent.parent / "main.py"), "--elevated", "--autorun", "--source", source, "--destination", destination]
        )

    result = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        executable,
        params,
        None,
        1,
    )
    return result > 32
