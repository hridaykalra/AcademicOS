"""Launch AcademicOS without requiring an internet connection."""

import argparse
import os
import sqlite3
import sys
from time import perf_counter


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Launch AcademicOS.")
    parser.add_argument("--smoke-test", action="store_true",
                        help="Open the window, report startup time and exit.")
    args = parser.parse_args(argv)
    started = perf_counter()
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        print("AcademicOS needs PySide6-Essentials to launch.", file=sys.stderr)
        return 1

    from .application.revisions import backfill
    from .application.study import recover
    from .application.workspace import Workspace
    from .bootstrap import activation_name, activation_server, activate_existing
    from .bootstrap import profile_directory, profile_lock
    from .storage.backup import active_database, export_profile
    from .storage.database import MigrationError, initialize
    from .ui.shell import Shell
    from .ui.theme import apply_theme

    os.umask(0o077)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("AcademicOS")
    app.setDesktopFileName("academicos")
    apply_theme(app)
    profile = profile_directory()
    try:
        with profile_lock(profile) as acquired:
            name = activation_name(profile)
            if not acquired:
                if activate_existing(name):
                    return 0
                raise RuntimeError("AcademicOS is still opening or the profile is busy.")
            database = active_database(profile)
            initialize(database, before_upgrade=lambda: export_profile(
                database, profile / "pre-migration.zip"
            ))
            Workspace(database).write(recover)
            Workspace(database).write(backfill)
            window = Shell(profile, database)
            server = activation_server(name, window.activate)
            try:
                window.show()
                if args.smoke_test:
                    window.operation_finished.connect(lambda *_: QTimer.singleShot(0, window.close))
                    print(f"Startup to window shown: {(perf_counter() - started) * 1000:.0f} ms")
                return app.exec()
            finally:
                server.close()
    except MigrationError as error:
        message = str(error)
    except (OSError, sqlite3.Error):
        message = "The local profile could not be opened. Check disk space and permissions."
    except RuntimeError as error:
        message = str(error)

    print(message, file=sys.stderr)
    if not args.smoke_test:
        QMessageBox.critical(None, "AcademicOS could not start", message)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
