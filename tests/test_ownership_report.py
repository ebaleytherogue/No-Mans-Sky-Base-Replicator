import csv
from datetime import datetime
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from base_file_ui import ownership_report
from ownership_report import HEADINGS, generate_ownership_report
from preferences import OWNERSHIP_REPORT_FOLDER, Preferences, REMEMBER_FOLDERS
from replicator import ReplicationError


NOW = datetime(2026, 12, 4, 9, 5)


class OwnershipReportTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / 'Bases'
        self.folder.mkdir()

    def write_base(self, filename, name, **fields):
        path = self.folder / filename
        path.write_text(json.dumps({
            'Name': name, 'GalacticAddress': '0x2021060818869E',
            'BaseType': {'PersistentBaseTypes': 'HomePlanetBase'},
            'Position': [1, 2, 3], 'Forward': [0, 0, 1], 'Objects': [],
            **fields,
        }), encoding='utf-8')
        return path

    def read_rows(self, report):
        with report.open(encoding='utf-8-sig', newline='') as handle:
            return list(csv.DictReader(handle))

    def test_nonrecursive_name_sort_and_source_preservation(self):
        first = self.write_base('Z.NMSBASE', 'alpha')
        self.write_base('A.nmsbase', 'Beta')
        bad = self.folder / 'bad.nmsbase'
        bad.write_bytes(b'{')
        nested = self.folder / 'nested'
        nested.mkdir()
        (nested / 'skip.nmsbase').write_bytes(b'{}')
        (self.folder / 'A.nmsbase.terrain.json').write_bytes(b'{}')
        source = first.read_bytes()
        result = generate_ownership_report(self.folder, NOW)
        output, count, issues = result.output, result.count, result.issues
        self.assertEqual(output, self.folder / 'Base Ownership_Bases_2026-12-04_0905.csv')
        self.assertEqual((count, issues), (3, 1))
        rows = self.read_rows(output)
        self.assertEqual([row['Source filename'] for row in rows], ['Z.NMSBASE', 'A.nmsbase', 'bad.nmsbase'])
        self.assertEqual(rows[0]['Ownership completeness'], 'No populated ownership metadata')
        self.assertEqual(rows[-1]['Parsing status'], 'Invalid')
        self.assertTrue(rows[-1]['Error description'])
        self.assertEqual(first.read_bytes(), source)
        original = output.read_bytes()
        repeated = generate_ownership_report(self.folder, NOW).output
        self.assertEqual(repeated.stem, output.stem + '_2')
        self.assertEqual(output.read_bytes(), original)

    def test_identifiers_formulas_and_additional_owner_fields(self):
        owner = {'UID': 76561198051224284, 'LID': '00012345678901234567',
                 'USN': '  =1+1', 'PTK': 'ST', 'TS': 1771736985, 'FutureField': 'present'}
        self.write_base('base.nmsbase', '@name', Owner=owner, LastEditedById='000123',
                        LastEditedByUsername='\tformula', PlatformToken='001',
                        Objects=[{'Owner': {'USN': 'object owner'}}])
        result = generate_ownership_report(self.folder, NOW)
        output, issues = result.output, result.issues
        row, = self.read_rows(output)
        self.assertEqual(issues, 0)
        self.assertEqual(row['Base name (Name)'], "'@name")
        self.assertEqual(row['Owner user ID (Owner.UID)'], "'76561198051224284")
        self.assertEqual(row['Owner local ID (Owner.LID)'], "'00012345678901234567")
        self.assertEqual(row['Owner username (Owner.USN)'], "'  =1+1")
        self.assertEqual(row['Owner timestamp (Owner.TS)'], "'1771736985")
        self.assertEqual(row['Last editor ID (LastEditedById)'], "'000123")
        self.assertEqual(row['Last editor username (LastEditedByUsername)'], "'\tformula")
        self.assertEqual(row['Base platform token (PlatformToken)'], "'001")
        self.assertEqual(row['Ownership completeness'], 'Complete owner record')
        self.assertEqual(json.loads(row['Raw owner (Owner)']), owner)
        self.assertNotIn('object owner', output.read_text(encoding='utf-8-sig'))

    def test_bundled_nmse_exports_decode_integer_and_hex_addresses(self):
        archive = Path(__file__).resolve().parents[1] / 'Base_Replicator_Base_Templates.zip'
        with ZipFile(archive) as bundle:
            exports = [name for name in bundle.namelist() if name.endswith('.nmsbase')]
            for name in exports:
                (self.folder / Path(name).name).write_bytes(bundle.read(name))
        result = generate_ownership_report(self.folder, NOW)
        output, count, issues = result.output, result.count, result.issues
        self.assertEqual((count, issues), (len(exports), 0))
        rows = self.read_rows(output)
        # Preserve the known address fixtures even when other templates are added or renamed.
        first = next(row for row in rows if row['Raw galactic address (GalacticAddress)'].endswith('0x2021060818869E'))
        last = next(row for row in rows if row['Raw galactic address (GalacticAddress)'] == "'4534506301727717")
        self.assertEqual(first['Galaxy index (RealityIndex)'], '6')
        self.assertEqual(first['Galaxy name'], 'Budullangr')
        self.assertEqual(first['Portal address (hex glyphs)'], "'20210818869E")
        self.assertEqual(first['Signal booster coordinates'], '0E9D:0087:0987:0021')
        self.assertEqual(first['Galactic voxel X (VoxelX)'], '1694')
        self.assertEqual(first['Solar system index (SolarSystemIndex)'], '33')
        self.assertEqual(first['Planet index (PlanetIndex)'], '2')
        self.assertEqual(first['Position X'], '-12416.71875')
        self.assertEqual(first['Forward Z'], '0.5575153231620789')
        self.assertEqual(last['Raw galactic address (GalacticAddress)'], "'4534506301727717")
        self.assertEqual(last['Galaxy name'], 'Wotyarogii')

    def test_structured_address_and_malformed_metadata(self):
        self.write_base('a.nmsbase', 'A', GalacticAddress={
            'RealityIndex': 9, 'VoxelX': -1, 'VoxelY': -2, 'VoxelZ': -3, 'SolarSystemIndex': 1,
        }, Owner={'UID': '42'})
        self.write_base('b.nmsbase', 'B', GalacticAddress='unknown', Owner=[], Position=None)
        (self.folder / 'nan.nmsbase').write_text(
            '{"GalacticAddress":123,"Objects":[NaN]}', encoding='utf-8')
        result = generate_ownership_report(self.folder, NOW)
        output, issues = result.output, result.issues
        self.assertEqual(issues, 2)
        valid, malformed, invalid = self.read_rows(output)
        self.assertEqual(valid['Galaxy name'], 'Eissentam')
        self.assertEqual(valid['Portal address (hex glyphs)'], '')
        self.assertEqual(valid['Galactic voxel X (VoxelX)'], '-1')
        self.assertEqual(valid['Ownership completeness'], 'Partial ownership metadata')
        self.assertEqual(malformed['Parsing status'], 'Metadata issues')
        self.assertIn('GalacticAddress', malformed['Error description'])
        self.assertIn('Owner', malformed['Error description'])
        self.assertIn('Position', malformed['Error description'])
        self.assertEqual(invalid['Parsing status'], 'Invalid')

    def test_empty_folder_creates_no_csv(self):
        with self.assertRaisesRegex(ReplicationError, 'No .nmsbase files'):
            generate_ownership_report(self.folder, NOW)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_recursive_columns_counts_dates_and_duplicate_filenames(self):
        source = self.write_base('same.nmsbase', 'Identical name', Objects=[{}, {}])
        timestamp = datetime(2026, 12, 3, 12, 35, 45).timestamp()
        os.utime(source, (timestamp, timestamp))
        nested = self.folder / 'Other' / 'Deep'
        nested.mkdir(parents=True)
        duplicate = nested / source.name
        duplicate.write_bytes(source.read_bytes())
        bad = nested / 'broken.nmsbase'
        bad.write_bytes(b'{')
        (nested / 'sidecar.json').write_bytes(b'{}')
        progress = Mock()
        result = generate_ownership_report(self.folder, NOW, recursive=True, progress=progress)
        self.assertEqual((result.count, result.issues, result.folders, result.skipped), (3, 1, 2, ()))
        self.assertEqual(result.output.parent, self.folder)
        with result.output.open(encoding='utf-8-sig', newline='') as handle:
            header = next(csv.reader(handle))
        self.assertEqual(header, HEADINGS)
        self.assertEqual(header[1:6], ['Base type (BaseType.PersistentBaseTypes)', 'Base part count',
                                      'Source filename', 'Source foldername', 'Source file last modified'])
        username = header.index('Owner username (Owner.USN)')
        self.assertEqual(header[username + 1], 'Owner user ID (Owner.UID)')
        self.assertEqual(header[-2:], ['Forward Z', 'Parsing status'])
        self.assertIn('Error description', header)
        first, second, invalid = self.read_rows(result.output)
        self.assertEqual([first['Source foldername'], second['Source foldername']], [str(self.folder), str(nested)])
        self.assertEqual(first['Source file last modified'], '2026-12-03 12:35:45')
        self.assertEqual(first['Base part count'], '2')
        self.assertEqual(second['Base part count'], '2')
        self.assertEqual(invalid['Source filename'], bad.name)
        self.assertEqual(invalid['Source foldername'], str(nested))
        self.assertTrue(invalid['Source file last modified'])
        self.assertEqual(invalid['Base part count'], '')
        self.assertEqual(invalid['Parsing status'], 'Invalid')
        self.assertEqual(duplicate.read_bytes(), source.read_bytes())
        progress.assert_any_call(f'Scanning folder: {nested}', 0, 0)
        progress.assert_any_call('Processed 3 of 3 files', 3, 3)
        progress.assert_called_with('Writing CSV report...', 3, 3)

    def test_recursive_scan_skips_inaccessible_paths_and_links(self):
        self.write_base('root.nmsbase', 'Root')
        blocked = self.folder / 'Blocked'
        blocked.mkdir()
        linked = self.folder / 'Linked'
        linked.mkdir()
        readable = self.folder / 'Readable'
        readable.mkdir()
        (readable / 'child.nmsbase').write_bytes((self.folder / 'root.nmsbase').read_bytes())
        original_iterdir = Path.iterdir
        def iterdir(path):
            if path in (blocked, linked):
                raise PermissionError('Access denied')
            return original_iterdir(path)
        from base_files import is_link
        with patch.object(Path, 'iterdir', iterdir), patch('base_files.is_link', side_effect=lambda p: p == linked or is_link(p)):
            result = generate_ownership_report(self.folder, NOW, recursive=True)
        self.assertEqual((result.count, result.issues, result.folders), (2, 0, 2))
        self.assertEqual(len(result.skipped), 1)
        self.assertIn(str(blocked), result.skipped[0])
        self.assertIn('Access denied', result.skipped[0])

    def test_no_accessible_exports_reports_skipped_paths(self):
        blocked = self.folder / 'Blocked'
        blocked.mkdir()
        original_iterdir = Path.iterdir
        def iterdir(path):
            if path == blocked:
                raise PermissionError('Access denied')
            return original_iterdir(path)
        with patch.object(Path, 'iterdir', iterdir):
            with self.assertRaisesRegex(ReplicationError, 'Skipped inaccessible paths'):
                generate_ownership_report(self.folder, NOW, recursive=True)
        self.assertEqual(list(self.folder.glob('*.csv')), [])

    def test_checked_scope_and_cancel_do_not_generate_early(self):
        nested = self.folder / 'Nested'
        nested.mkdir()
        (nested / 'child.nmsbase').write_bytes(self.write_base('root.nmsbase', 'Root').read_bytes())
        wizard = Mock()
        wizard.preferences.folder.return_value = None
        with patch('base_file_ui.filedialog.askdirectory', return_value=str(self.folder)), \
                patch('base_file_ui.tk.BooleanVar') as recursive, patch('base_file_ui.ttk.Checkbutton'), \
                patch('base_file_ui.ttk.Label') as label, patch('base_file_ui.ttk.Button'), \
                patch('base_file_ui.ttk.Progressbar'):
            recursive.return_value.get.return_value = True
            ownership_report(wizard)
            self.assertEqual(list(self.folder.glob('*.csv')), [])
            self.assertEqual(wizard.navigation.call_args.kwargs['back_label'], 'Cancel')
            wizard.navigation.call_args.args[0]()
            wizard.show_workflow.assert_called_once()
            self.assertEqual(list(self.folder.glob('*.csv')), [])
            ownership_report(wizard)
            wizard.navigation.call_args.args[2]()
            report, = self.folder.glob('*.csv')
            self.assertEqual(len(self.read_rows(report)), 2)
            self.assertTrue(any('Folders containing exports: 2' in call.kwargs.get('text', '')
                                for call in label.call_args_list))
            self.assertTrue(any('Include sub-folders: Yes' == call.kwargs.get('text')
                                for call in label.call_args_list))

    def test_workflow_remembers_folder_and_offers_both_open_actions(self):
        self.write_base('a.nmsbase', 'A')
        wizard = Mock()
        wizard.preferences = Preferences(wizard.root, self.folder.parent / 'preferences.json')
        with patch('base_file_ui.filedialog.askdirectory', return_value=str(self.folder)) as picker, (
            patch('base_file_ui.ttk.Label')
        ), patch('base_file_ui.ttk.Button') as button, patch('base_file_ui.tk.BooleanVar') as recursive, (
            patch('base_file_ui.ttk.Checkbutton')
        ), patch('base_file_ui.ttk.Progressbar'), patch('base_file_ui.os.startfile') as start:
            recursive.return_value.get.return_value = False
            ownership_report(wizard)
            self.assertIsNone(picker.call_args.kwargs['initialdir'])
            self.assertFalse(recursive.call_args.kwargs['value'])
            self.assertEqual(list(self.folder.glob('*.csv')), [])
            self.assertEqual(wizard.navigation.call_args.args[1], 'Generate report')
            wizard.navigation.call_args.args[2]()
            wizard.folder_buttons.assert_called_once_with([self.folder])
            button.call_args.kwargs['command']()
            start.assert_called_once()
            self.assertEqual(Path(start.call_args.args[0]).suffix, '.csv')
            reloaded = Preferences(wizard.root, wizard.preferences.path)
            self.assertEqual(reloaded.folder(OWNERSHIP_REPORT_FOLDER), str(self.folder))
            reloaded.update({REMEMBER_FOLDERS: False})
            wizard.preferences = reloaded
            picker.return_value = str(self.folder.parent)
            with patch('base_file_ui.messagebox.showerror'):
                ownership_report(wizard)
            self.assertEqual(picker.call_args.kwargs['initialdir'], str(self.folder))
            self.assertEqual(reloaded.folder(OWNERSHIP_REPORT_FOLDER), str(self.folder))
