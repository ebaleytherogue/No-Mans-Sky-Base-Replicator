from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from archive import read_entry, restore_base, store_bases
from base_files import OwnershipOptions, base_files_in, inspect_base, repair_copy, strip_file
from preferences import GAMESAVES, REMEMBER_FOLDERS, REMEMBER_WINDOW, Preferences
from replicator import ReplicationError, find_bases, load_json, serialize_json


def record():
    return {'Name': 'Base', 'GalacticAddress': 123, 'Position': [1, 2, 3], 'Forward': [0, 0, 1],
            'Owner': {'UID': 'owner'}, 'LastEditedById': 'editor', 'LastEditedByUsername': 'Player',
            'PlatformToken': 'token', 'BaseType': {'PersistentBaseTypes': 'HomePlanetBase'},
            'Objects': [{'ObjectID': '^BASE_FLAG', 'Position': [0, 0, 0], 'Up': [0, 1, 0], 'At': [0, 0, 1]}]}


class BaseFileTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.source = self.folder / 'original.nmsbase'
        self.output = self.folder / 'repaired.nmsbase'

    def test_repair_copy_preserves_source_and_normalizes_legacy_type(self):
        base = record()
        base['BaseType'] = 'HomePlanetBase'
        original = b'\xef\xbb\xbf' + serialize_json(base)
        self.source.write_bytes(original)
        _, issues, repairs = inspect_base(original)
        self.assertFalse(issues)
        self.assertEqual(len(repairs), 2)
        repair_copy(self.source, self.output)
        self.assertEqual(load_json(self.output), record())
        self.assertFalse(self.output.read_bytes().startswith(b'\xef\xbb\xbf'))
        self.assertEqual(self.source.read_bytes(), original)
        with self.assertRaises(ReplicationError):
            repair_copy(self.source, self.output)

    def test_diagnoses_bad_data_without_guessing_location_or_objects(self):
        base = record()
        base['GalacticAddress'] = None
        base['Objects'][0]['Up'] = [0, 1]
        original = serialize_json(base)
        self.source.write_bytes(original)
        _, issues, _ = inspect_base(original)
        self.assertEqual(len(issues), 2)
        self.assertIn('GalacticAddress', issues[0])
        self.assertIn('Object 1', issues[1])
        with self.assertRaises(ReplicationError):
            repair_copy(self.source, self.output, 'FreighterBase')
        self.assertFalse(self.output.exists())
        self.assertEqual(self.source.read_bytes(), original)
        self.assertIn('Duplicate JSON key', inspect_base(b'{"Objects":[],"Objects":[]}')[1][0])
        self.assertTrue(inspect_base(b'{"Objects":')[1])

    def test_explicit_type_edit_preserves_other_type_fields(self):
        base = record()
        base['BaseType']['Extra'] = 9
        original = serialize_json(base)
        self.source.write_bytes(original)
        with self.assertRaises(ReplicationError):
            repair_copy(self.source, self.output, 'HomePlanetBase')
        repair_copy(self.source, self.output, 'PlayerShipBase')
        base['BaseType']['PersistentBaseTypes'] = 'PlayerShipBase'
        self.assertEqual(load_json(self.output), base)
        self.assertEqual(self.source.read_bytes(), original)

    def test_stripping_scope_and_failed_files(self):
        nested = self.folder / 'nested'
        nested.mkdir()
        child = nested / 'child.NMSBASE'
        corrupt = self.folder / 'broken.nmsbase'
        save = self.folder / 'save.json'
        disguised = self.folder / 'save.nmsbase'
        base = record()
        self.source.write_bytes(serialize_json(base))
        ship = {**base, 'BaseType': {'PersistentBaseTypes': 'FreighterBase'}}
        del ship['GalacticAddress']
        child.write_bytes(serialize_json(ship))
        corrupt.write_bytes(b'{')
        save_data = serialize_json({**base, 'PlayerStateData': {'PersistentPlayerBases': [base]}})
        save.write_bytes(save_data)
        disguised.write_bytes(save_data)
        self.assertEqual(set(base_files_in(self.folder)), {self.source, corrupt, disguised})
        self.assertEqual(set(base_files_in(self.folder, True)), {self.source, child, corrupt, disguised})
        self.assertTrue(strip_file(self.source))
        self.assertFalse(strip_file(self.source))
        self.assertTrue(strip_file(child))
        for path in (save, corrupt, disguised):
            with self.assertRaises(ValueError):
                strip_file(path)
        self.assertEqual(save.read_bytes(), save_data)
        self.assertEqual(disguised.read_bytes(), save_data)
        self.assertEqual(corrupt.read_bytes(), b'{')
        for key in ('Owner', 'LastEditedById', 'LastEditedByUsername', 'PlatformToken'):
            del base[key]
        self.assertEqual(load_json(self.source), base)

    def test_archive_type_change_is_copy_only_and_remains_visible_in_catalog(self):
        base = record()
        save = {'PersistentPlayerBases': [base]}
        source = self.folder / 'save.json'
        original = serialize_json(save)
        source.write_bytes(original)
        selected = find_bases(save)
        with self.assertRaisesRegex(ReplicationError, 'archiving a copy'):
            store_bases(save, source, selected, 'archive', self.folder, replacement_type='PlayerShipBase')
        [path] = store_bases(save, source, selected, 'export', self.folder,
                             replacement_type='PlayerShipBase', ownership_options=OwnershipOptions(True))
        entry = read_entry(path)
        self.assertTrue(entry.experimental_type)
        self.assertTrue(entry.ownership_removed)
        self.assertEqual(entry.record['BaseType']['PersistentBaseTypes'], 'PlayerShipBase')
        self.assertNotIn('Owner', entry.record)
        self.assertEqual(base['BaseType']['PersistentBaseTypes'], 'HomePlanetBase')
        self.assertEqual(source.read_bytes(), original)

    def test_redacted_archive_cannot_insert_an_unowned_base(self):
        save = {'PersistentPlayerBases': [record()]}
        source = self.folder / 'save.json'
        output = self.folder / 'evicted.json'
        for strip_in_bulk in (False, True):
            with self.subTest(strip_in_bulk=strip_in_bulk):
                flags = OwnershipOptions(enabled=not strip_in_bulk)
                [path] = store_bases(save, source, find_bases(save), 'export', self.folder,
                                     ownership_options=flags)
                if strip_in_bulk:
                    strip_file(path)
                removed = {'PersistentPlayerBases': []}
                with self.assertRaisesRegex(ReplicationError, 'existing base'):
                    restore_base(removed, source, read_entry(path), output, self.folder)
                self.assertFalse(output.exists())
                self.assertEqual(save['PersistentPlayerBases'], [record()])


class PreferencesTests(TestCase):
    def test_legacy_paths_browse_toggle_and_window_position(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'folders.json'
            legacy = {'Archived_Bases': str(Path(directory) / 'archive')}
            path.write_bytes(serialize_json(legacy))
            root = Mock()
            root.winfo_vrootwidth.return_value = 1920
            root.winfo_vrootheight.return_value = 1080
            prefs = Preferences(root, path)
            self.assertEqual(prefs.folder('Archived_Bases'), legacy['Archived_Bases'])
            self.assertTrue(prefs.folder('Placeholder_Bases'))
            self.assertFalse(prefs.values[REMEMBER_WINDOW])
            prefs.remember(GAMESAVES, directory)
            self.assertEqual(Preferences(root, path).folder(GAMESAVES), directory)
            prefs.update({REMEMBER_FOLDERS: False, REMEMBER_WINDOW: True})
            prefs.remember(GAMESAVES, Path(directory) / 'other')
            self.assertEqual(prefs.folder(GAMESAVES), directory)
            root.geometry.return_value = '750x520+140+90'
            root.state.return_value = 'normal'
            prefs.close()
            root.geometry.reset_mock()
            Preferences(root, path)
            root.geometry.assert_called_once_with('+140+90')
