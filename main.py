import argparse
import sys

from PyQt6.QtWidgets import QApplication

from launcher import LauncherWindow
from shared.app import app_icon
from shared.windows import set_windows_app_id
from tools.junction import JunctionToolWindow


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="")
    parser.add_argument("--destination", default="")
    parser.add_argument("--autorun", action="store_true")
    parser.add_argument("--elevated", action="store_true")
    args = parser.parse_args()

    set_windows_app_id()
    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())

    if args.autorun:
        window = JunctionToolWindow(
            autorun_source=args.source,
            autorun_destination=args.destination,
            autorun=True,
        )
    else:
        window = LauncherWindow()

    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
