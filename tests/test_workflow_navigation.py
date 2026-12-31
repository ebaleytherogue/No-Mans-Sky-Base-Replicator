"""Exercise the workflow menu and wizard navigation with real Tk widgets."""
import tkinter as tk
from tkinter import ttk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from preferences import Preferences
from replicator import load_json, serialize_json
from wizard import WORKFLOWS, Wizard
from base_preview import REPLICATE, gamesave_entries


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

    def test_preview_handoff_preselects_exact_duplicate_name_source(self):
        base = dict(Name='Same', GalacticAddress='0xAAA', Position=[1,2,3],
                    Forward=[0,0,1], Owner={'UID':'player'}, Objects=[{'ObjectID':'^BASE_FLAG'}])
        second = {**base, 'GalacticAddress':'0xBBB'}
        path = self.directory / 'save.json'
        path.write_bytes(serialize_json({'PlayerStateData': {'PersistentPlayerBases': [base, second]}}))
        entries = gamesave_entries(path)
        self.click('Browse and Preview Bases')
        with patch('wizard.filedialog.askopenfilename', return_value=str(path)):
            self.assertTrue(self.wizard.send_to_workflow(entries[1], REPLICATE))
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
        with patch('wizard.filedialog.askopenfilename', return_value=''):
            self.assertFalse(self.wizard.send_to_workflow(gamesave_entries(path)[0], REPLICATE))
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
        with patch('wizard.filedialog.askopenfilename', return_value='') as picker, \
                patch('wizard.messagebox.showinfo'):
            self.click('Replicate a Base')
        picker.assert_called_once()
        self.assertEqual(self.heading(), 'Base received from NMS 3D Base Aligner')
        with patch('wizard.filedialog.askopenfilename', return_value=str(destination)):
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

    def test_native_replication_wizard_creates_separate_pair(self):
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
        base = dict(Name='Native Preview', GalacticAddress='0xABC', Objects=[])
        data = {'PlayerStateData': {'PersistentPlayerBases': [base]}}
        def immediate(wizard, title, operation, complete, back):
            complete(operation())
        with patch('wizard.choose_native', return_value=str(self.directory/'save.hg')), \
                patch('wizard.choose_mapping', return_value=str(self.directory/'map.json')), \
                patch('wizard.mapped_document', return_value=data), \
                patch('wizard.run_task', side_effect=immediate), \
                patch.object(self.wizard, 'open_previews') as preview:
            self.click(label)
        entry = preview.call_args.args[0][0]
        self.assertEqual(entry.kind, 'native')
        self.assertEqual(entry.record, base)
        self.assertEqual(entry.actions, ())

    def test_canceling_direct_file_and_folder_pickers_keeps_landing(self):
        for label, picker in (
            ('Inspect or Repair Base File', 'askopenfilename'),
            ('Base Ownership Report Generator', 'askdirectory'),
            ('Gamesave Base Report Generator', 'askopenfilename'),
        ):
            with self.subTest(workflow=label), patch(f'base_file_ui.filedialog.{picker}', return_value='') as dialog:
                self.click(label)
                dialog.assert_called_once()
                self.assertEqual(self.heading(), 'Choose a Workflow')

    def test_failed_gamesave_report_preview_returns_to_landing(self):
        with patch('base_file_ui.filedialog.askopenfilename', return_value='missing.json'), \
                patch('base_file_ui.prepare_report_rows', side_effect=ValueError('Bad save')), \
                patch('base_file_ui.messagebox.showerror') as error:
            self.click('Gamesave Base Report Generator')
            error.assert_called_once()
        self.assertEqual(self.heading(), 'Choose a Workflow')


if __name__ == '__main__':
    unittest.main()
