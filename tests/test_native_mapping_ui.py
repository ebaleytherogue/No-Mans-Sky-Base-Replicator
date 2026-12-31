"""Private mapping chooser: synthetic saves and isolated preferences only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk
from unittest import TestCase
from unittest.mock import patch

from native_gamesave import NativeSaveError, pack_blocks, load_mapping
from native_gamesave_ui import choose_mapping, mapping_candidates, validate_mapping_for_save
from preferences import NATIVE_MAPPING, Preferences


class MappingFixture:
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / 'save8.hg'
        self.raw = pack_blocks(b'{"q":17,"r":[{"s":"Base"}]}\0')
        self.source.write_bytes(self.raw)
        self.mapping = self.folder / 'save8.private-key-map.json'
        self.reference = self.folder / 'export.json'
        self.reference.write_text('{"Version":17,"Bases":[{"Name":"Base"}]}', encoding='utf-8')
        self.default = self.folder / 'default.json'
        self.keys = {'q': 'Version', 'r': 'Bases', 's': 'Name'}


class MappingTests(MappingFixture, TestCase):
    def test_detect_and_validate_candidates(self):
        self.assertEqual(mapping_candidates(self.source, str(self.default)), [])
        self.default.write_text(json.dumps(self.keys), encoding='utf-8')
        self.mapping.write_text(json.dumps(self.keys), encoding='utf-8')
        self.assertEqual(mapping_candidates(self.source, str(self.default)), [self.mapping, self.default])
        self.assertEqual(mapping_candidates(self.source, str(self.mapping)), [self.mapping])
        self.assertEqual(validate_mapping_for_save(self.source, self.mapping), 3)
        self.mapping.write_text('{"q":"Version"}', encoding='utf-8')
        with self.assertRaisesRegex(NativeSaveError, 'incomplete'):
            validate_mapping_for_save(self.source, self.mapping)
        self.assertEqual(self.source.read_bytes(), self.raw)


class MappingDialogTests(MappingFixture, TestCase):
    def setUp(self):
        super().setUp()
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.prefs_path = self.folder / 'prefs.json'
        self.wizard = SimpleNamespace(root=self.root, preferences=Preferences(self.root, self.prefs_path))

    def widgets(self, widget, cls):
        for child in widget.winfo_children():
            if isinstance(child, cls):
                yield child
            yield from self.widgets(child, cls)

    def button(self, dialog, prefix, cls=ttk.Button):
        return next(w for w in self.widgets(dialog, cls) if w.cget('text').startswith(prefix))

    def choose(self, action, **kwargs):
        errors = []
        def start():
            dialog = self.root.grab_current()
            try:
                action(dialog)
            except Exception as exc:
                errors.append(exc)
                dialog.destroy()

        def timeout():
            errors.append(AssertionError('Mapping dialog did not complete'))
            dialog = self.root.grab_current()
            if dialog:
                dialog.destroy()

        self.root.after(5, start)
        timer = self.root.after(5000, timeout)
        try:
            result = choose_mapping(self.wizard, self.source, **kwargs)
        finally:
            self.root.after_cancel(timer)
        if errors:
            raise errors[0]
        return result

    def test_suggested_map_and_persistent_default(self):
        self.mapping.write_text(json.dumps(self.keys), encoding='utf-8')
        def action(dialog):
            self.assertEqual(next(self.widgets(dialog, ttk.Combobox)).get(), str(self.mapping))
            self.button(dialog, 'Use this mapping', ttk.Checkbutton).invoke()
            self.button(dialog, 'Validate and Continue').invoke()
        self.assertEqual(self.choose(action), str(self.mapping))
        self.assertEqual(Path(Preferences(self.root, self.prefs_path).values[NATIVE_MAPPING]), self.mapping)
        self.assertEqual(self.choose(lambda d: self.button(d, 'Cancel').invoke()), '')

    def test_default_from_preferences_and_clear(self):
        self.default.write_text(json.dumps(self.keys), encoding='utf-8')
        self.wizard.preferences.update({NATIVE_MAPPING: str(self.default)})
        def action(dialog):
            self.assertEqual(next(self.widgets(dialog, ttk.Combobox)).get(), str(self.default))
            self.button(dialog, 'Validate and Continue').invoke()
        self.assertEqual(self.choose(action), str(self.default))
        self.wizard.preferences.show(lambda: None)
        dialog = self.root.grab_current()
        entries = list(self.widgets(dialog, ttk.Entry))
        mapping_entry = next(entry for entry in entries if entry.get() == str(self.default))
        self.button(mapping_entry.master, 'Clear').invoke()
        self.button(dialog, 'Save').invoke()
        self.assertEqual(Preferences(self.root, self.prefs_path).values[NATIVE_MAPPING], '')

    def test_create_mapping_and_resume_with_new_path(self):
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value=str(self.reference)), \
                patch('native_gamesave_ui.filedialog.asksaveasfilename', return_value=str(self.mapping)), \
                patch('native_gamesave_ui.messagebox.askyesno', return_value=True), \
                patch('native_gamesave_ui.messagebox.showinfo'):
            result = self.choose(lambda d: self.button(d, 'Create New Private Mapping').invoke())
        self.assertEqual(result, str(self.mapping))
        self.assertEqual(load_mapping(self.mapping), self.keys)
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(self.wizard.preferences.values[NATIVE_MAPPING], '')

    def test_cancel_creation_keeps_workflow_and_files_unchanged(self):
        def action(dialog):
            self.button(dialog, 'Create New Private Mapping').invoke()
            self.button(dialog, 'Cancel').invoke()
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value=''):
            self.assertEqual(self.choose(action), '')
        self.assertFalse(self.mapping.exists())
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_incompatible_map_stays_in_dialog_and_allows_other_map(self):
        self.mapping.write_text('{"q":"Version"}', encoding='utf-8')
        self.default.write_text(json.dumps(self.keys), encoding='utf-8')
        def action(dialog):
            self.button(dialog, 'Validate and Continue').invoke()
            def retry():
                status = [str(w.cget('text')) for w in self.widgets(dialog, ttk.Label)]
                if not any('Mapping check failed' in value for value in status):
                    dialog.after(25, retry)
                    return
                self.button(dialog, 'Browse').invoke()
                self.button(dialog, 'Validate and Continue').invoke()
            dialog.after(25, retry)
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value=str(self.default)):
            self.assertEqual(self.choose(action), str(self.default))
