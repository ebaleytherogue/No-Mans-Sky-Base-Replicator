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

    def test_landing_has_nine_equally_sized_workflow_buttons(self):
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
        ):
            with self.subTest(workflow=label):
                self.click(label)
                self.assertEqual(self.heading(), heading)
                self.click(back)
                self.assertEqual(self.heading(), 'Choose a Workflow')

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
