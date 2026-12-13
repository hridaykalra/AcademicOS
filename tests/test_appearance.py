import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.pop("QT_QPA_PLATFORMTHEME", None)

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from academicos.storage.database import initialize
from academicos.ui.preferences import Preferences, import_theme, read_preferences, omarchy_colors
from academicos.ui.settings import SettingsDialog
from academicos.ui.shell import Shell
from academicos.ui.theme import luminance, readable


class AppearanceTests(unittest.TestCase):
    def test_portable_formats_and_malformed_files(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "theme.yaml"
            palette = "".join(f'  base{i:02X}: "{i:02x}1434"\n' for i in range(16))
            path.write_text("name: Midnight\npalette:\n" + palette)
            name, colors = import_theme(path)
            self.assertEqual((name, colors["accent"]), ("Midnight", "#0d1434"))
            path.write_text("name: Only one\n  base00: abcdef")
            with self.assertRaises(ValueError):
                import_theme(path)
            path = path.with_suffix(".json")
            path.write_text('{"format":"academicos-theme","version":1,"name":"Ink","colors":{"accent":"blue"}}')
            with self.assertRaises(ValueError):
                import_theme(path)
            path.write_text('{"font_size":100,"sidebar":[],"dashboard":[[],{}],"overrides":{"ink":"bad"}}')
            self.assertEqual(read_preferences(path), Preferences())
            path.write_text('background="#223344"\nforeground="#ffffff"\naccent="#53bb90"')
            self.assertEqual(omarchy_colors(path)["base"], "#223344")
        for surface in ("#000000", "#787878", "#ffffff"):
            levels = sorted(map(luminance, (surface, readable(surface, surface))))
            self.assertGreaterEqual((levels[1]+.05)/(levels[0]+.05), 4.5)

    def test_preview_cancel_save_and_reopen(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as root:
            root = Path(root)
            db = root / "academic.sqlite3"
            initialize(db)
            shell = Shell(root, db)
            shell.resize(800, 600)
            shell.show()
            for _ in range(300):
                if shell.is_idle():
                    break
                QTest.qWait(10)
            seen = []
            shell.navigation.settings_requested.disconnect(shell.open_settings)
            shell.navigation.settings_requested.connect(seen.append)
            shell.navigation.menu.actions()[2].trigger()
            self.assertEqual(seen, ["Themes"])
            dialog = SettingsDialog(shell, shell.preferences, shell.settings_path, "Themes")
            dialog.preview.connect(shell.apply_preferences)
            dialog.show()
            editor = dialog.tabs.currentWidget()
            dialog.select_theme("Nord inspired · Light")
            self.assertIs(dialog.tabs.currentWidget(), editor)
            dialog.set_value("sidebar", "Hidden")
            QTest.qWait(160)
            self.assertFalse(shell.navigation.sidebar.isVisible())
            self.assertTrue(shell.navigation.brand.isVisible())
            self.assertEqual(app.palette().window().color().name(), "#e9eff4")
            # A page hidden throughout the preview picks up the palette on first show.
            shell.navigate_without_loading(shell.syllabus)
            app.processEvents()
            self.assertIn("#e9eff4", shell.navigation.stack.currentWidget().styleSheet())
            dialog.reject()
            self.assertTrue(shell.navigation.sidebar.isVisible())
            self.assertFalse(shell.settings_path.exists())
            dialog = SettingsDialog(shell, shell.preferences, shell.settings_path)
            dialog.preview.connect(shell.apply_preferences)
            dialog.add_theme("Student", {"base":"#303030","accent":"#88bbcc"})
            dialog.move_section(1)
            dialog.draft.shortcuts["today"] = "Ctrl+1"
            dialog.set_value("animation", 0)
            dialog.save()
            shell.close()
            again = Shell(root, db)
            again.show()
            self.assertEqual(again.preferences.theme, "Student")
            self.assertEqual(again.preferences.dashboard[0], "checklist")
            self.assertEqual(again.shortcuts["today"].key().toString(), "Ctrl+1")
            # Qt fits the frame inside the available screen on restore.
            self.assertLessEqual(abs(again.width() - 800), 4)
            self.assertEqual(again.height(), 600)
            for _ in range(300):
                if again.is_idle():
                    break
                QTest.qWait(10)
            again.close()
            shell.deleteLater()
            again.deleteLater()
            app.processEvents()
