"""Exercise the workflow menu and wizard navigation with real Tk widgets."""
import csv
import json
import tkinter as tk
from tkinter import ttk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from preferences import GAMESAVES, GAMESAVE_REPORTS, NATIVE_GAMESAVES, REMEMBER_FOLDERS, Preferences
from replicator import load_json, serialize_json
from wizard import WORKFLOWS, Wizard
from base_preview import ARCHIVE, REPLICATE, gamesave_entries, native_entries


LANDING_BUTTONS = (
    "Browse and Preview Bases",
    "Replicate a Base",
    "Archive, Shelve, and Restore",
    "Bulk Base Export",
    "Inspect or Repair Base File",
    "Strip Ownership from Base Exports",
    "Base Ownership Report Generator",
    "Gamesave Base Report Generator",
    "Duplicate Base Detection and Repair",
    "Gamesave Tools",
)


class WorkflowNavigationTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        with patch('wizard.Preferences', side_effect=lambda root: Preferences(
                root, self.directory / 'preferences.json')):
            self.wizard = Wizard(self.root)

    def widgets(self, parent, widget_type):
        for child in parent.winfo_children():
            if isinstance(child, widget_type):
                yield child
            yield from self.widgets(child, widget_type)

    def buttons(self):
        return list(self.widgets(self.wizard.body, ttk.Button))

    def click(self, label):
        matches = [button for button in self.buttons() if button.cget('text') == label]
        self.assertEqual(len(matches), 1, label)
        matches[0].invoke()
        self.root.update_idletasks()

    def heading(self):
        return self.wizard.body.winfo_children()[0].cget('text')

    def test_landing_has_ten_equally_sized_workflow_buttons(self):
        self.assertEqual(self.heading(), 'Choose a Workflow')
        self.assertEqual(tuple(button.cget('text') for button in self.buttons()), LANDING_BUTTONS)
        self.assertFalse(list(self.widgets(self.wizard.body, ttk.Radiobutton)))
        self.assertTrue(all(button.pack_info()['fill'] == 'x' for button in self.buttons()))
        self.root.update_idletasks()
        self.assertLessEqual(self.wizard.body.winfo_reqheight(), self.root.minsize()[1])
        self.assertTrue(self.root.cget('menu'))

    def test_replication_method_and_input_file_navigation(self):
        self.click('Replicate a Base')
        self.assertEqual(self.heading(), '1 of 4  |  Choose replication method')
        for index, method in enumerate(WORKFLOWS):
            radio = next(widget for widget in self.widgets(self.wizard.body, ttk.Radiobutton)
                         if widget.cget('text') == method)
            radio.invoke()
            self.click('Next')
            self.assertEqual(self.heading(), '2 of 4  |  Choose input files')
            self.assertEqual(self.wizard.mode.get(), index)
            self.click('Back')
            self.assertEqual(self.heading(), '1 of 4  |  Choose replication method')
            self.assertEqual(self.wizard.mode.get(), index)
        self.click('Back')
        self.assertEqual(self.heading(), 'Choose a Workflow')

    def test_separate_gamesave_folder_routes_in_all_input_workflows(self):
        json_folder = self.directory/'json-exports'
        native_folder = self.directory/'native-copies'
        json_folder.mkdir()
        native_folder.mkdir()
        self.wizard.preferences.update({GAMESAVES: str(json_folder), NATIVE_GAMESAVES: str(native_folder),
                                        REMEMBER_FOLDERS: False})
        for native, folder in ((False, json_folder), (True, native_folder)):
            label = 'Browse Native…' if native else 'Browse JSON…'
            for workflow in ('Replicate a Base', 'Archive, Shelve, and Restore', 'Bulk Base Export',
                             'Duplicate Base Detection and Repair'):
                with self.subTest(native=native, workflow=workflow):
                    self.wizard.show_workflow()
                    self.click(workflow)
                    if workflow == 'Replicate a Base':
                        self.wizard.mode.set(0)
                        self.click('Next')
                    with patch('native_gamesave_ui.filedialog.askopenfilename', return_value='') as browse:
                        self.click(label)
                    self.assertEqual(Path(browse.call_args.kwargs['initialdir']), folder)
                    self.assertEqual(browse.call_args.kwargs['filetypes'][0][1], 'save*.hg' if native else '*.json')
            self.wizard.show_explorer()
            with patch('native_gamesave_ui.filedialog.askopenfilename', return_value='') as browse:
                self.click('Native Steam gamesave (experimental, read-only)' if native else 'Gamesave JSON file')
            self.assertEqual(Path(browse.call_args.kwargs['initialdir']), folder)
            self.wizard.show_workflow()
            with patch('native_gamesave_ui.messagebox.askyesnocancel', return_value=not native), \
                    patch('native_gamesave_ui.filedialog.askopenfilename', return_value='') as browse:
                self.click('Gamesave Base Report Generator')
            self.assertEqual(Path(browse.call_args.kwargs['initialdir']), folder)
        self.wizard.show_workflow()
        self.click('Gamesave Tools')
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value='') as browse:
            self.click('Decode Gamesave to JSON')
        self.assertEqual(Path(browse.call_args.kwargs['initialdir']), native_folder)

    def test_gamesave_browse_history_is_independent_and_cancellation_is_safe(self):
        from native_gamesave_ui import choose_gamesave_file
        json_folder = self.directory/'json-exports'
        native_folder = self.directory/'native-copies'
        alternate = self.directory/'other-native'
        for folder in (json_folder, native_folder, alternate):
            folder.mkdir()
        self.wizard.preferences.update({GAMESAVES: str(json_folder), NATIVE_GAMESAVES: str(native_folder)})
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value=str(alternate/'save8.hg')) as browse:
            choose_gamesave_file(self.wizard, native=True)
        self.assertEqual(Path(browse.call_args.kwargs['initialdir']), native_folder)
        self.assertEqual(self.wizard.preferences.folder(NATIVE_GAMESAVES), str(alternate))
        self.assertEqual(self.wizard.preferences.folder(GAMESAVES), str(json_folder))
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value=''):
            choose_gamesave_file(self.wizard, native=True)
        self.assertEqual(self.wizard.preferences.folder(NATIVE_GAMESAVES), str(alternate))
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value=str(self.directory/'export.json')):
            choose_gamesave_file(self.wizard, native=False)
        self.assertEqual(self.wizard.preferences.folder(GAMESAVES), str(self.directory))
        self.assertEqual(self.wizard.preferences.folder(NATIVE_GAMESAVES), str(alternate))
        self.wizard.preferences.update({REMEMBER_FOLDERS: False})
        with patch('native_gamesave_ui.filedialog.askopenfilename', return_value=str(native_folder/'save.hg')):
            choose_gamesave_file(self.wizard, native=True)
        self.assertEqual(self.wizard.preferences.folder(NATIVE_GAMESAVES), str(alternate))
        self.wizard.preferences.update({NATIVE_GAMESAVES: str(self.directory/'missing')})
        self.assertIsNone(self.wizard.initial_gamesave_folder(native=True))
        self.assertEqual(self.wizard.initial_gamesave_folder(), str(self.directory))

    def test_file_handoff_rejects_duplicate_keys_even_if_last_value_matches(self):
        from base_preview import file_entry
        record = dict(Name='Same', GalacticAddress='0xAAA', Objects=[])
        source = self.directory/'base.nmsbase'
        source.write_bytes(serialize_json(record))
        entry = file_entry(source)
        source.write_text('{"Name":"Other","Name":"Same","GalacticAddress":"0xAAA","Objects":[]}', encoding='utf-8')
        destination = self.directory/'save.json'
        destination.write_bytes(serialize_json({'PersistentPlayerBases': [record]}))
        with patch('wizard.messagebox.askyesnocancel', return_value=True), \
                patch('wizard.filedialog.askopenfilename', return_value=str(destination)), \
                patch('wizard.messagebox.showerror') as error:
            self.assertFalse(self.wizard.send_to_workflow(entry, REPLICATE))
        self.assertIn('Duplicate JSON key', error.call_args.args[1])

    def test_preview_handoff_preselects_exact_duplicate_name_source(self):
        base = dict(Name='Same', GalacticAddress='0xAAA', Position=[1,2,3],
                    Forward=[0,0,1], Owner={'UID':'player'}, Objects=[{'ObjectID':'^BASE_FLAG'}])
        second = {**base, 'GalacticAddress':'0xBBB'}
        path = self.directory / 'save.json'
        path.write_bytes(serialize_json({'PlayerStateData': {'PersistentPlayerBases': [base, second]}}))
        entries = gamesave_entries(path)
        self.click('Browse and Preview Bases')
        with patch('wizard.messagebox.askyesnocancel', return_value=True) as choose, \
                patch('wizard.filedialog.askopenfilename') as browse:
            self.assertTrue(self.wizard.send_to_workflow(entries[1], REPLICATE))
        self.assertIn(path.name, choose.call_args.args[1])
        browse.assert_not_called()
        self.assertEqual(self.heading(), '3 of 4  |  Choose bases')
        self.assertEqual(self.wizard.mode.get(), 0)
        self.assertEqual(self.wizard.source_picker.current(), 1)
        self.wizard.target_picker.current(0)
        with patch.object(self.wizard, 'open_previews') as preview:
            self.wizard.preview_picker(self.wizard.source_picker, self.wizard.source_bases,
                                       self.wizard.source_data, path)
            self.assertEqual(preview.call_args.args[0][0].record, second)
        self.assertEqual(self.wizard.source_picker.current(), 1)
        self.assertEqual(self.wizard.target_picker.current(), 0)

    def test_cancel_explorer_handoff_does_not_change_workflow_or_source(self):
        base = dict(Name='Base', GalacticAddress='0xAAA', Objects=[])
        path = self.directory / 'save.json'
        path.write_bytes(serialize_json({'PlayerStateData': {'PersistentPlayerBases': [base]}}))
        before = path.read_bytes()
        self.click('Browse and Preview Bases')
        with patch('wizard.messagebox.askyesnocancel', side_effect=[False, True]), \
                patch('wizard.filedialog.askopenfilename', return_value='') as browse:
            self.assertFalse(self.wizard.send_to_workflow(gamesave_entries(path)[0], REPLICATE))
        self.assertNotIn('initialfile', browse.call_args.kwargs)
        self.assertEqual(self.heading(), 'Browse and Preview Bases')
        self.assertEqual(path.read_bytes(), before)

    def test_queued_handoff_activates_main_before_dialog_and_returns_only_on_cancel(self):
        for completed in (True, False):
            with self.subTest(completed=completed):
                wizard = Wizard.__new__(Wizard)
                wizard.root = Mock()
                wizard.root.state.return_value = 'iconic'
                wizard.root.grab_current.return_value = None
                wizard.root.winfo_id.return_value = 123
                wizard.root.after_idle.side_effect = lambda callback: callback()
                viewer, entry = Mock(), Mock()
                with patch('preview_session.activate_foreground') as activate:
                    def handoff(*args):
                        wizard.root.deiconify.assert_called_once()
                        wizard.root.lift.assert_called_once()
                        activate.assert_called_once_with(123)
                        wizard.root.focus_set.assert_called_once()
                        return completed
                    wizard.send_to_workflow = Mock(side_effect=handoff)
                    wizard.queue_handoff(entry, REPLICATE, viewer)
                wizard.send_to_workflow.assert_called_once_with(entry, REPLICATE)
                self.assertEqual(viewer.raise_.call_count, 0 if completed else 1)

    def test_companion_incoming_requires_explicit_destination(self):
        base = dict(Name='From Aligner', GalacticAddress='0xAAA', Objects=[])
        source = self.directory / 'adjusted.nmsbase'
        source.write_bytes(serialize_json(base))
        original = source.read_bytes()
        destination = self.directory / 'save.json'
        destination.write_bytes(serialize_json({'PlayerStateData': {'PersistentPlayerBases': [base]}}))
        before = destination.read_bytes()
        self.wizard.receive_companion(str(source))
        self.assertEqual(self.heading(), 'Base received from NMS 3D Base Aligner')
        self.assertEqual([b.cget('text') for b in self.buttons()],
                         ['Replicate a Base', 'Inspect or Repair Base File', 'Preview Base', 'Cancel / Return to Workflows'])
        with patch('wizard.messagebox.askyesnocancel', return_value=True), \
                patch('wizard.filedialog.askopenfilename', return_value='') as picker, \
                patch('wizard.messagebox.showinfo'):
            self.click('Replicate a Base')
        picker.assert_called_once()
        self.assertEqual(self.heading(), 'Base received from NMS 3D Base Aligner')
        with patch('wizard.messagebox.askyesnocancel', return_value=True), \
                patch('wizard.filedialog.askopenfilename', return_value=str(destination)):
            self.click('Replicate a Base')
        self.assertEqual(self.wizard.source_record, base)
        self.assertEqual(self.wizard.target_picker.current(), -1)
        self.assertEqual(self.wizard.source_path, source)
        self.assertEqual(destination.read_bytes(), before)
        self.assertEqual(source.read_bytes(), original)
        self.assertNotIn(str(self.wizard.source), self.wizard.browsed_paths)

    def test_invalid_incoming_returns_to_landing(self):
        with patch('wizard.messagebox.showerror') as error:
            self.wizard.receive_companion(str(self.directory / 'missing.nmsbase'))
        error.assert_called_once()
        self.assertEqual(self.heading(), 'Choose a Workflow')

    def test_companion_cancel_and_failure_leave_active_workflow(self):
        from companion_handoff import ALIGNER
        from base_preview import file_entry
        path = self.directory / 'test.nmsbase'
        path.write_bytes(serialize_json(dict(Name='Base', GalacticAddress='0x1', Objects=[])))
        self.click('Replicate a Base')
        self.wizard.preferences.update({ALIGNER: str(self.directory)})
        window = Mock(closed=False)
        with patch('wizard.companion_status', return_value=(self.directory / 'aligner.exe', 'OK')), \
                patch('wizard.launch_aligner') as launch, \
                patch('wizard.messagebox.askyesno', return_value=False):
            self.wizard.queue_companion(file_entry(path), window)
            self.root.update_idletasks()
            launch.assert_not_called()
        window.raise_.assert_called_once()
        with patch('wizard.companion_status', return_value=(self.directory / 'aligner.exe', 'OK')), \
                patch('wizard.launch_aligner', side_effect=OSError('failed')), \
                patch('wizard.messagebox.askyesno', return_value=True), \
                patch('wizard.messagebox.showerror') as error:
            self.wizard.queue_companion(file_entry(path), window)
            self.root.update_idletasks()
        error.assert_called_once()
        self.assertEqual(window.raise_.call_count, 2)
        self.assertEqual(self.heading(), '1 of 4  |  Choose replication method')

    def test_review_preview_retains_exact_gamesave_path(self):
        base = dict(Name='Base', GalacticAddress='0xAAA', Objects=[])
        source = self.directory / 'save.json'
        source.write_bytes(serialize_json({'PlayerStateData': {'PersistentPlayerBases': [
            base, {**base, 'GalacticAddress':'0xBBB'}]}}))
        self.click('Replicate a Base')
        self.click('Next')
        self.wizard.destination.set(str(source))
        self.click('Load bases')
        self.wizard.source_picker.current(0)
        self.wizard.target_picker.current(1)
        self.click('Review')
        with patch.object(self.wizard, 'open_previews') as preview:
            self.click('Preview Source Base')
            entry = preview.call_args.args[0][0]
            self.assertEqual(entry.kind, 'gamesave')
            self.assertEqual(entry.path, ('PlayerStateData', 'PersistentPlayerBases', 0))
            entry.recheck()

    def test_replication_completes_and_returns_to_landing(self):
        source = dict(Name='Source', GalacticAddress='0xAAA', Position=[1, 2, 3],
                      Forward=[0, 0, 1], Owner={'UID': 'player'},
                      Objects=[{'ObjectID': '^BASE_FLAG'}, {'ObjectID': '^WALL'}])
        destination = dict(Name='Destination', GalacticAddress='0xBBB', Position=[4, 5, 6],
                           Forward=[0, 0, 1], Owner={'UID': 'player'},
                           Objects=[{'ObjectID': '^BASE_FLAG'}])
        gamesave = {'PlayerStateData': {'PersistentPlayerBases': [source, destination]}}
        path = self.directory / 'input.json'
        original = serialize_json(gamesave)
        path.write_bytes(original)
        output = self.directory / 'output.json'

        self.click('Replicate a Base')
        self.click('Next')
        self.wizard.destination.set(str(path))
        self.click('Load bases')
        self.assertEqual(self.heading(), '3 of 4  |  Choose bases')
        self.wizard.source_picker.current(0)
        self.wizard.target_picker.current(1)
        self.click('Review')
        self.assertEqual(self.heading(), '4 of 4  |  Review and export')
        with patch('wizard.filedialog.asksaveasfilename', return_value=str(output)):
            self.click('Choose output and export')
        self.assertEqual(self.heading(), 'Export complete')
        result = load_json(output)['PlayerStateData']['PersistentPlayerBases']
        self.assertEqual(result, [source, {**destination, 'Objects': source['Objects']}])
        self.assertEqual(path.read_bytes(), original)
        self.assertTrue(output.with_suffix('.nmsbase').is_file())
        self.click('Return to Workflows')
        self.assertEqual(self.heading(), 'Choose a Workflow')

    def test_other_workflow_pages_return_to_landing(self):
        for label, heading, back in (
            ('Archive, Shelve, and Restore', 'Archive, Shelve, and Restore', 'Back'),
            ('Bulk Base Export', 'Bulk Base Export', 'Back'),
            ('Strip Ownership from Base Exports', 'Strip base ownership', 'Back'),
            ('Duplicate Base Detection and Repair', 'Duplicate Base Detection and Repair',
             'Return to Workflows'),
            ('Gamesave Tools', 'Gamesave Tools', 'Return to Workflows'),
        ):
            with self.subTest(workflow=label):
                self.click(label)
                self.assertEqual(self.heading(), heading)
                self.click(back)
                self.assertEqual(self.heading(), 'Choose a Workflow')

    def test_native_tools_encoding_gate_and_cancel(self):
        self.click('Gamesave Tools')
        with patch('native_gamesave_ui.messagebox.askyesno', return_value=False) as gate:
            self.click('Encode JSON to Native Gamesave (template required)')
            self.assertIn('Only one base Objects array', gate.call_args.args[1])
        with patch('native_gamesave_ui.choose_native', return_value=''):
            self.click('Decode Gamesave to JSON')
        self.assertEqual(self.heading(), 'Gamesave Tools')

    def native_fixture(self):
        import json, struct
        import native_gamesave as native
        data = {'Version':4748,'PlayerStateData':{'PersistentPlayerBases':[
            {'Name':'From','GalacticAddress':'0xAAA','Objects':[{'ObjectID':'^PART'}]},
            {'Name':'To','GalacticAddress':'0xBBB','Objects':[]}]}}
        payload = json.dumps(data,separators=(',',':')).encode('latin-1') + b'\0'
        source = self.directory/'save.hg'
        compressed = native.pack_blocks(payload)
        source.write_bytes(compressed)
        words = [0]*108
        words[0],words[1] = 0xEEEEEEBE,0x7D4
        words[14] = words[21] = len(payload)
        words[15],words[17] = len(compressed),4748-512
        meta = native.metadata_path(source)
        meta.write_bytes(native._crypt_metadata(struct.pack('<108I',*words),2,decrypt=False))
        mapping = self.directory/'map.json'
        keys = ['Version','PlayerStateData','PersistentPlayerBases','Name','GalacticAddress','Objects','ObjectID']
        mapping.write_text(json.dumps({key:key for key in keys}),encoding='utf-8')
        return data, source, mapping, compressed

    def test_native_replication_wizard_creates_separate_pair(self):
        import native_gamesave as native
        data, source, mapping, compressed = self.native_fixture()
        def immediate(wizard, title, operation, complete, back, **kwargs):
            complete(operation())
        self.click('Replicate a Base')
        self.wizard.mode.set(0)
        self.click('Next')
        self.wizard.destination.set(str(source))
        with patch('wizard.messagebox.askyesno',return_value=True), patch('wizard.choose_mapping',return_value=str(mapping)), patch('wizard.run_task',side_effect=immediate):
            self.click('Load bases')
        self.assertEqual(self.heading(),'3 of 4  |  Choose bases')
        self.wizard.source_picker.current(0)
        self.wizard.target_picker.current(1)
        self.click('Review')
        with patch('wizard.messagebox.askyesnocancel',return_value=True), patch('wizard.messagebox.askyesno',return_value=True), patch('wizard.filedialog.askdirectory',return_value=str(self.directory)), patch('wizard.simpledialog.askstring',return_value='native-output'), patch('wizard.run_task',side_effect=immediate):
            self.click('Choose output and export')
        self.assertEqual(self.heading(),'Export complete')
        result = native.open_native(self.directory/'native-output'/'save.hg',require_metadata=True)
        after = native.readable_data(result.payload,native.load_mapping(mapping))
        self.assertEqual(after['PlayerStateData']['PersistentPlayerBases'][1]['Objects'],data['PlayerStateData']['PersistentPlayerBases'][0]['Objects'])
        self.assertTrue((self.directory/'native-output'/'replicated-base.nmsbase').exists())
        self.assertEqual(source.read_bytes(),compressed)

    def test_native_explorer_no_map_cancel_and_preview_routing(self):
        self.click('Browse and Preview Bases')
        label = 'Native Steam gamesave (experimental, read-only)'
        with patch('wizard.choose_native', return_value=str(self.directory/'save.hg')), \
                patch('wizard.choose_mapping', return_value=''):
            self.click(label)
        self.assertEqual(self.heading(), 'Browse and Preview Bases')
        data, source, mapping, _ = self.native_fixture()
        def immediate(wizard, title, operation, complete, back):
            complete(operation())
        with patch('wizard.choose_native', return_value=str(source)), \
                patch('wizard.choose_mapping', return_value=str(mapping)), \
                patch('wizard.run_task', side_effect=immediate), \
                patch.object(self.wizard, 'open_previews') as preview:
            self.click(label)
        entry = preview.call_args.args[0][0]
        self.assertEqual(entry.kind, 'native')
        self.assertEqual(entry.record, data['PlayerStateData']['PersistentPlayerBases'][0])
        self.assertEqual(entry.actions, (REPLICATE, ARCHIVE))
        self.assertEqual(entry.native_input.mapping_path, mapping.resolve())

    def test_native_explorer_same_save_handoff_exports_verified_pair(self):
        import native_gamesave as native
        from gamesave_input import load_native_input
        data, source, mapping, compressed = self.native_fixture()
        original_meta = native.metadata_path(source).read_bytes()
        entry = native_entries(load_native_input(source, mapping))[0]
        self.click('Browse and Preview Bases')
        with patch('wizard.messagebox.askyesnocancel', return_value=True), \
                patch('wizard.messagebox.askyesno', return_value=True), \
                patch('wizard.choose_mapping') as choose, patch('wizard.filedialog.askopenfilename') as browse:
            self.assertTrue(self.wizard.send_to_workflow(entry, REPLICATE))
        choose.assert_not_called()
        browse.assert_not_called()
        self.assertEqual(self.wizard.source_picker.current(), 0)
        self.assertIs(self.wizard.native_source, self.wizard.native_destination)
        self.wizard.target_picker.current(1)
        self.click('Review')
        def immediate(wizard, title, operation, complete, back, **kwargs):
            complete(operation())
        with patch('wizard.messagebox.askyesnocancel', return_value=True), \
                patch('wizard.messagebox.askyesno', return_value=True), \
                patch('wizard.filedialog.askdirectory', return_value=str(self.directory)), \
                patch('wizard.simpledialog.askstring', return_value='handoff-output'), \
                patch('wizard.run_task', side_effect=immediate):
            self.click('Choose output and export')
        result = native.open_native(self.directory/'handoff-output'/'save.hg', require_metadata=True)
        after = native.readable_data(result.payload, native.load_mapping(mapping))
        bases = data['PlayerStateData']['PersistentPlayerBases']
        self.assertEqual(after['PlayerStateData']['PersistentPlayerBases'], [bases[0], {**bases[1], 'Objects':bases[0]['Objects']}])
        self.assertEqual(source.read_bytes(), compressed)
        self.assertEqual(native.metadata_path(source).read_bytes(), original_meta)

    def test_mixed_explorer_replication_and_native_archive(self):
        from archive import store_bases
        from gamesave_input import load_native_input
        data, source, mapping, compressed = self.native_fixture()
        json_path = self.directory/'2026-12-30_Gamesave_02.json'
        json_path.write_bytes(serialize_json(data))
        native_entry = native_entries(load_native_input(source, mapping))[0]
        for entry, destination in ((native_entry, json_path), (gamesave_entries(json_path)[0], source)):
            self.wizard.show_explorer()
            with patch('wizard.messagebox.askyesnocancel', side_effect=[False, destination.suffix == '.json']), \
                    patch('wizard.messagebox.askyesno', return_value=True), \
                    patch('wizard.choose_mapping', return_value=str(mapping)), \
                    patch('wizard.filedialog.askopenfilename', return_value=str(destination)) as browse:
                self.assertTrue(self.wizard.send_to_workflow(entry, REPLICATE))
            self.assertNotIn('initialfile', browse.call_args.kwargs)
            self.assertEqual(self.wizard.source_picker.current(), 0)
            self.assertEqual(self.wizard.mode.get(), 1)
            self.assertEqual(self.wizard.native_source is not None, entry.kind == 'native')
            self.assertEqual(self.wizard.native_destination is not None, destination == source)
        self.wizard.show_explorer()
        self.assertTrue(self.wizard.send_to_workflow(native_entry, ARCHIVE))
        self.assertEqual(self.wizard.archive.selected, {0})
        self.assertIsNotNone(self.wizard.archive.native_input)
        archive = self.wizard.archive
        output = self.directory/'archived.json'
        archive.finish(lambda: store_bases(archive.save, archive.source, [archive.bases[0]],
                       'archive', self.directory/'backups', output), output)
        self.assertEqual(load_json(output)['PlayerStateData']['PersistentPlayerBases'],
                         data['PlayerStateData']['PersistentPlayerBases'][1:])
        self.assertEqual(len(list((self.directory/'backups').glob('*.nmsbase'))), 1)
        self.assertEqual(source.read_bytes(), compressed)

    def test_native_snapshot_to_aligner_and_stale_source_refusal(self):
        import native_gamesave as native
        from companion_handoff import ALIGNER, ALIGNER_EXE, MARKER, PROTOCOL, launch_aligner
        from gamesave_input import load_native_input
        data, source, mapping, compressed = self.native_fixture()
        entry = native_entries(load_native_input(source, mapping))[0]
        folder = self.directory/'aligner'
        folder.mkdir()
        (folder/ALIGNER_EXE).touch()
        (folder/MARKER).write_text(PROTOCOL, encoding='ascii')
        self.wizard.preferences.update({ALIGNER: str(folder)})
        with patch('preview_session.PreviewWindows') as viewer:
            self.wizard.open_previews([entry], explorer=True, title='Native Gamesave Preview')
        self.assertEqual(viewer.return_value.open.call_args.kwargs['companion'], self.wizard.queue_companion)
        with patch('companion_handoff.subprocess.Popen', return_value=Mock(pid=71)) as spawn, \
                patch('companion_handoff.allow_foreground'):
            snapshot = launch_aligner(entry, folder, self.directory/'snapshots')
            self.assertEqual(load_json(snapshot), data['PlayerStateData']['PersistentPlayerBases'][0])
            self.assertEqual(source.read_bytes(), compressed)
            spawn.assert_called_once()
            # Change only the unselected base: the entire native source must still be rejected.
            import json
            data['PlayerStateData']['PersistentPlayerBases'][1]['Name'] = 'Changed'
            source.write_bytes(native.pack_blocks(json.dumps(data).encode('latin-1') + b'\0'))
            with self.assertRaisesRegex(ValueError, 'changed'):
                launch_aligner(entry, folder, self.directory/'snapshots')
            spawn.assert_called_once()

    def test_native_handoff_rejects_changed_mapping_and_missing_metadata(self):
        from gamesave_input import load_native_input
        import native_gamesave as native
        _, source, mapping, _ = self.native_fixture()
        entry = native_entries(load_native_input(source, mapping))[0]
        self.wizard.show_explorer()
        original_mapping = mapping.read_bytes()
        mapping.write_text('{}', encoding='utf-8')
        with patch('wizard.messagebox.showerror') as error:
            self.assertFalse(self.wizard.send_to_workflow(entry, ARCHIVE))
            self.assertIn('mapping', error.call_args.args[1].lower())
        mapping.write_bytes(original_mapping)
        # An otherwise compatible mapping with a different unused entry is also stale.
        import json
        changed = json.loads(original_mapping)
        changed['Extra'] = 'Extra'
        mapping.write_text(json.dumps(changed), encoding='utf-8')
        with patch('wizard.messagebox.showerror') as error:
            self.assertFalse(self.wizard.send_to_workflow(entry, ARCHIVE))
            self.assertIn('changed', error.call_args.args[1].lower())
        mapping.write_bytes(original_mapping)
        native.metadata_path(source).unlink()
        with patch('wizard.messagebox.askyesnocancel', return_value=True), \
                patch('wizard.messagebox.askyesno', return_value=True), patch('wizard.messagebox.showerror') as error:
            self.assertFalse(self.wizard.send_to_workflow(entry, REPLICATE))
            error.assert_called_once()
        self.assertEqual(self.heading(), 'Browse and Preview Bases')

    def test_canceling_direct_file_and_folder_pickers_keeps_landing(self):
        for label, picker in (
            ('Inspect or Repair Base File', 'askopenfilename'),
            ('Base Ownership Report Generator', 'askdirectory'),
            ('Gamesave Base Report Generator', 'askopenfilename'),
        ):
            with self.subTest(workflow=label), patch('native_gamesave_ui.messagebox.askyesnocancel', return_value=True), \
                    patch(f'base_file_ui.filedialog.{picker}', return_value='') as dialog:
                self.click(label)
                dialog.assert_called_once()
                self.assertEqual(self.heading(), 'Choose a Workflow')

    def test_failed_gamesave_report_preview_returns_to_landing(self):
        with patch('native_gamesave_ui.messagebox.askyesnocancel', return_value=True), \
                patch('base_file_ui.filedialog.askopenfilename', return_value='missing.json'), \
                patch('base_file_ui.prepare_report_rows', side_effect=ValueError('Bad save')), \
                patch('base_file_ui.messagebox.showerror') as error:
            self.click('Gamesave Base Report Generator')
            error.assert_called_once()
        self.assertEqual(self.heading(), 'Choose a Workflow')

    def report_fixture(self):
        return {'Version': 4748, 'BaseContext': {'PlayerStateData': {'PersistentPlayerBases': [
            {'Name': 'Synthetic Base', 'GalacticAddress': '0x1001001001001',
             'Owner': {'UID': 'synthetic-player'}, 'Position': [1, 2, 3],
             'Objects': [{'ObjectID': '^BUILDSAVE'}, {'ObjectID': '^PART'}]}
        ]}}}

    def assert_report_created(self, folder):
        self.assertEqual(self.heading(), 'Gamesave base report created')
        csv_path, = folder.glob('My_Bases_Detail_*.csv')
        summary_path, = folder.glob('My_Bases_Summary_*.md')
        with csv_path.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['Base Name'], 'Synthetic Base')
        self.assertEqual(rows[0]['Base Parts'], '2')
        self.assertIn('Gamesave Base Report Summary', summary_path.read_text(encoding='utf-8'))
        self.assertEqual(self.root.cget('cursor'), '')

    def test_json_gamesave_report_button_creates_both_reports(self):
        source = self.directory / 'synthetic;save.json'
        source.write_bytes(serialize_json(self.report_fixture()))
        before = source.read_bytes()
        output = self.directory / 'reports'
        self.wizard.preferences.update({GAMESAVE_REPORTS: str(output)})
        with patch('native_gamesave_ui.choose_gamesave_file', return_value=str(source)), \
                patch('base_file_ui.messagebox.showerror') as error, \
                patch.object(self.root, 'report_callback_exception') as callback_error:
            self.click('Gamesave Base Report Generator')
            self.assertEqual(self.heading(), 'Gamesave Base Report Generator')
            self.click('Generate Reports')
            error.assert_not_called()
            callback_error.assert_not_called()
        self.assert_report_created(output)
        self.assertEqual(source.read_bytes(), before)

    def test_native_gamesave_report_button_creates_both_reports(self):
        from native_gamesave import pack_blocks
        data = self.report_fixture()
        source = self.directory / 'save8.hg'
        before = pack_blocks(json.dumps(data).encode('utf-8') + b'\0')
        source.write_bytes(before)
        mapping = self.directory / 'mapping.json'
        keys = ('Version', 'BaseContext', 'PlayerStateData', 'PersistentPlayerBases', 'Name',
                'GalacticAddress', 'Owner', 'UID', 'Position', 'Objects', 'ObjectID')
        mapping.write_text(json.dumps({key: key for key in keys}), encoding='utf-8')

        def immediate(wizard, title, operation, complete, back):
            complete(operation())

        with patch('native_gamesave_ui.choose_gamesave_file', return_value=str(source)), \
                patch('native_gamesave_ui.choose_mapping', return_value=str(mapping)), \
                patch('native_gamesave_ui.run_task', side_effect=immediate), \
                patch('base_file_ui.messagebox.showerror') as error, \
                patch.object(self.root, 'report_callback_exception') as callback_error:
            self.click('Gamesave Base Report Generator')
            self.assertEqual(self.heading(), 'Gamesave Base Report Generator')
            self.click('Generate Reports')
            error.assert_not_called()
            callback_error.assert_not_called()
        self.assert_report_created(self.directory)
        self.assertEqual(source.read_bytes(), before)

    def test_gamesave_report_unexpected_failure_is_visible_and_retryable(self):
        source = self.directory / 'synthetic.json'
        source.write_bytes(serialize_json(self.report_fixture()))
        with patch('native_gamesave_ui.choose_gamesave_file', return_value=str(source)), \
                patch('base_file_ui.messagebox.showerror') as error, \
                patch.object(self.root, 'report_callback_exception') as callback_error:
            self.click('Gamesave Base Report Generator')
            with patch('base_file_ui.generate_reports', side_effect=NameError('unexpected failure')):
                self.click('Generate Reports')
            error.assert_called_once()
            self.assertIn('NameError: unexpected failure', error.call_args.args[1])
            self.assertEqual(self.heading(), 'Gamesave Base Report Generator')
            self.assertEqual(self.root.cget('cursor'), '')
            self.assertFalse(list(self.directory.glob('My_Bases_*')))
            self.click('Generate Reports')
            callback_error.assert_not_called()
            error.assert_called_once()
        self.assert_report_created(self.directory)


if __name__ == '__main__':
    unittest.main()
