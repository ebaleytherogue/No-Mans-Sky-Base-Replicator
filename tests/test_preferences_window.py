"""Preferences dialog placement and persistence without touching user settings."""
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import ttk
from unittest import TestCase
from unittest.mock import Mock, patch

from preferences import (GAMESAVES, NATIVE_GAMESAVES, PREFERENCES_POSITION, REMEMBER_FOLDERS, REMEMBER_WINDOW,
                         Preferences, preferences_location)


class LocationTests(TestCase):
    def test_monitor_and_invalid_position_fallbacks(self):
        root, dialog = Mock(), Mock()
        root.winfo_x.return_value = 300
        root.winfo_y.return_value = 200
        root.winfo_width.return_value = 800
        root.winfo_height.return_value = 600
        dialog.winfo_reqwidth.return_value = 600
        dialog.winfo_reqheight.return_value = 500

        def monitor(widget, rect, nearest=False):
            if nearest:
                return (0, 0, 1920, 1040)
            if -1920 <= rect[0] < 0 and 0 <= rect[1] < 1040:
                return (-1920, 0, 0, 1040)
            return None

        with patch('preferences.monitor_work_area', side_effect=monitor):
            self.assertEqual(preferences_location(root, dialog, [-1600, 100]), (-1600, 100))
            for saved in (None, [], [2000, 100], [-1600, 1030], ['1', 2], [True, 2], [10**30, 2]):
                with self.subTest(saved=saved):
                    self.assertEqual(preferences_location(root, dialog, saved), (400, 250))


class PreferencesWindowTests(TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')
        self.addCleanup(self.root.destroy)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'folders.json'
        self.root.geometry('750x640+150+100')
        self.root.update()
        self.prefs = Preferences(self.root, self.path)
        self.saved, self.canceled = Mock(), Mock()

    def show(self):
        self.prefs.show(self.saved, self.canceled)
        self.root.update()
        return self.root.grab_current()

    def control(self, widget, label):
        for child in widget.winfo_children():
            if isinstance(child, (ttk.Button, ttk.Checkbutton)) and child.cget('text') == label:
                return child
            found = self.control(child, label)
            if found is not None:
                return found

    def move(self, dialog, x, y):
        dialog.geometry(f'+{x}+{y}')
        self.root.update()
        self.assertEqual((dialog.winfo_x(), dialog.winfo_y()), (x, y))

    def test_save_cancel_x_and_reload(self):
        dialog = self.show()
        center = preferences_location(self.root, dialog, None)
        self.assertEqual((dialog.winfo_x(), dialog.winfo_y()), center)
        self.control(dialog, 'Remember window location').invoke()
        self.move(dialog, 100, 80)
        self.control(dialog, 'Save').invoke()
        self.saved.assert_called_once()
        self.assertTrue(self.prefs.values[REMEMBER_WINDOW])
        self.assertEqual(self.prefs.values[PREFERENCES_POSITION], [100, 80])

        dialog = self.show()
        self.assertEqual((dialog.winfo_x(), dialog.winfo_y()), (100, 80))
        self.move(dialog, 120, 90)
        self.control(dialog, 'Remember browsed locations').invoke()
        self.control(dialog, 'Remember window location').invoke()
        self.control(dialog, 'Cancel').invoke()
        self.canceled.assert_called_once()
        self.assertTrue(self.prefs.values[REMEMBER_FOLDERS])
        self.assertTrue(self.prefs.values[REMEMBER_WINDOW])

        dialog = self.show()
        self.assertEqual((dialog.winfo_x(), dialog.winfo_y()), (120, 90))
        self.move(dialog, 140, 110)
        dialog.tk.call(dialog.protocol('WM_DELETE_WINDOW'))
        self.assertEqual(self.canceled.call_count, 2)
        self.assertEqual(self.prefs.values[PREFERENCES_POSITION], [140, 110])
        self.prefs = Preferences(self.root, self.path)
        dialog = self.show()
        self.assertEqual((dialog.winfo_x(), dialog.winfo_y()), (140, 110))

        self.control(dialog, 'Remember window location').invoke()
        self.control(dialog, 'Save').invoke()
        self.assertFalse(self.prefs.values[REMEMBER_WINDOW])
        self.assertEqual(self.prefs.values[PREFERENCES_POSITION], [])
        dialog = self.show()
        self.assertEqual((dialog.winfo_x(), dialog.winfo_y()), center)
        self.move(dialog, 110, 90)
        self.control(dialog, 'Cancel').invoke()
        self.assertEqual(self.prefs.values[PREFERENCES_POSITION], [])

    def test_native_gamesaves_folder_is_editable_and_persistent(self):
        native = self.path.parent/'native-copies'
        native.mkdir()
        json_folder = self.path.parent/'json-exports'
        json_folder.mkdir()
        self.prefs.update({GAMESAVES: str(json_folder)})
        dialog = self.show()
        panel = dialog.winfo_children()[0]
        children = panel.winfo_children()
        label = next(widget for widget in children if isinstance(widget, ttk.Label)
                     and widget.cget('text') == NATIVE_GAMESAVES)
        row = children[children.index(label) + 1]
        entry = next(widget for widget in row.winfo_children() if isinstance(widget, ttk.Entry))
        self.assertEqual(entry.get(), '')
        entry.insert(0, str(native))
        self.control(dialog, 'Save').invoke()
        reloaded = Preferences(self.root, self.path)
        self.assertEqual(reloaded.folder(NATIVE_GAMESAVES), str(native))
        self.assertEqual(reloaded.folder(GAMESAVES), str(json_folder))
