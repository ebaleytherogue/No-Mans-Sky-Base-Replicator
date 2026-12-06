from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from archive import (Template, discover_templates, read_entry, restore_base, scan_catalog,
                     template_from_base,
                     store_bases, timestamped_json)
from replicator import ReplicationError, find_bases, get_at, load_json, serialize_json


def part(object_id):
    return dict(ObjectID=object_id, Position=[0, 0, 0], Up=[0, 1, 0], At=[0, 0, 1])


def record(name, location):
    return dict(Name=name, GalacticAddress=123, Position=[location, 0, 0], Forward=[0, 0, 1],
                Owner={'UID': 'owner'}, RID=f'rid-{location}',
                Objects=[part('^BASE_FLAG'), part(f'^PART{location}')])


class ArchiveTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.source = self.directory / 'original.json'
        self.archive = self.directory / 'Archived_Bases'
        self.shelf = self.directory / 'Shelved_Bases'
        self.save = {'PlayerStateData': {'PersistentPlayerBases': [
            record('Source', 1), record('Destination', 2), record('Third', 3)]},
            'TerrainEditData': {'Example': [1, 2, 3]}}
        self.original_bytes = serialize_json(self.save)
        self.source.write_bytes(self.original_bytes)
        self.bases = find_bases(self.save)

    def tearDown(self):
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_discovery_accepts_any_number_of_prefix_free_templates_and_skips_invalid_files(self):
        templates = self.directory / 'Placeholder_Bases'
        templates.mkdir()
        self.assertEqual(discover_templates(templates), [])
        names = ('zeta.nmsbase', 'Alpha base.NMSBASE', 'Beta.nmsbase', 'Delta.nmsbase')
        for number, name in enumerate(names, 1):
            (templates / name).write_bytes(serialize_json(record(name, number)))
        (templates / 'Invalid.nmsbase').write_bytes(b'{"GalacticAddress": 123, "Objects": []}')
        errors = []
        found = discover_templates(templates, errors)
        self.assertEqual([item.path.name for item in found],
                         ['Alpha base.NMSBASE', 'Beta.nmsbase', 'Delta.nmsbase', 'zeta.nmsbase'])
        self.assertEqual([item.label for item in found],
                         ['Alpha base.NMSBASE', 'Beta.nmsbase', 'Delta.nmsbase', 'zeta.nmsbase'])
        self.assertEqual(len(errors), 1)
        self.assertIn('Invalid.nmsbase', errors[0])
        for name in ('Beta.nmsbase', 'Delta.nmsbase', 'zeta.nmsbase'):
            (templates / name).unlink()
        self.assertEqual([item.path.name for item in discover_templates(templates)],
                         ['Alpha base.NMSBASE'])

    def test_existing_gamesave_base_can_supply_placeholder_construction(self):
        source = get_at(self.save, self.bases[1].path)
        template = template_from_base(source, self.bases[1].name)
        output = timestamped_json(self.directory)
        targets = [self.bases[0], self.bases[2]]
        stored = store_bases(self.save, self.source, targets, 'shelve', self.shelf,
                             output, template)
        modified = load_json(output)
        for base in targets:
            shelved = get_at(modified, base.path)
            original = get_at(self.save, base.path)
            self.assertEqual(shelved['Objects'], source['Objects'])
            for field in ('Name', 'Owner', 'RID', 'GalacticAddress', 'Position', 'Forward'):
                self.assertEqual(shelved[field], original[field])
        for path, base in zip(stored, targets):
            self.assertEqual(read_entry(path).record, get_at(self.save, base.path))
        self.assertEqual(source, get_at(self.save, self.bases[1].path))

    def test_existing_gamesave_base_placeholder_requires_one_base_computer(self):
        invalid = deepcopy(get_at(self.save, self.bases[1].path))
        invalid['Objects'] = [part('^PART_ONLY')]
        with self.assertRaisesRegex(ReplicationError, 'exactly one Base Computer'):
            template_from_base(invalid, 'Invalid')

    def test_archive_batch_then_restore_complete_record(self):
        output = timestamped_json(self.directory)
        paths = store_bases(self.save, self.source, [self.bases[0], self.bases[2]],
                            'archive', self.archive, output)
        removed = load_json(output)
        self.assertEqual([base.name for base in find_bases(removed)], ['Destination'])
        catalog, errors = scan_catalog(self.archive, self.shelf)
        self.assertEqual(len(catalog), 2)
        self.assertEqual(errors, [])
        restored = timestamped_json(self.directory)
        result = restore_base(removed, output, read_entry(paths[0]), restored, self.shelf)
        self.assertEqual(result.backups, [])
        self.assertEqual(get_at(load_json(restored), self.bases[0].path), get_at(self.save, self.bases[0].path))
        self.assertEqual(load_json(restored)['TerrainEditData'], self.save['TerrainEditData'])
        self.assertTrue(paths[0].is_file())

    def test_original_restore_moves_shelf_pair_only_after_export(self):
        shelved_path = timestamped_json(self.directory)
        template_record = record('Template test fixture', 9)
        template_record['Objects'].pop()
        template = Template(self.directory / 'unused', 'Test fixture', template_record)
        paths = store_bases(self.save, self.source, [self.bases[0]], 'shelve',
                            self.shelf, shelved_path, template)
        shelved = load_json(shelved_path)
        output = timestamped_json(self.directory)
        entry = read_entry(paths[0])
        with patch('archive.write_outputs', side_effect=OSError('disk write failed')):
            with self.assertRaises(OSError):
                restore_base(shelved, shelved_path, entry, output, self.shelf)
        self.assertTrue(paths[0].is_file())
        self.assertFalse(output.exists())
        result = restore_base(shelved, shelved_path, entry, output, self.shelf)
        self.assertEqual(load_json(output), self.save)
        self.assertEqual(result.moved_to.parent.name, 'Exported_Bases')
        self.assertEqual(read_entry(result.moved_to).record, entry.record)
        self.assertEqual(scan_catalog(self.shelf), ([], []))

    def test_cross_location_shelves_before_writing_and_keeps_archive(self):
        paths = store_bases(self.save, self.source, [self.bases[0]], 'export', self.archive)
        entry = read_entry(paths[0])
        output = timestamped_json(self.directory)
        blocked = self.directory / 'Blocked'
        blocked.write_text('A file occupies the backup directory path.')
        with self.assertRaises(OSError):
            restore_base(self.save, self.source, entry, output, blocked, self.bases[1])
        self.assertFalse(output.exists())
        result = restore_base(self.save, self.source, entry, output, self.shelf, self.bases[1])
        expected = deepcopy(self.save)
        original_destination = get_at(self.save, self.bases[1].path)
        get_at(expected, self.bases[1].path)['Objects'] = entry.record['Objects']
        self.assertEqual(load_json(output), expected)
        self.assertEqual(read_entry(result.backups[0]).record, original_destination)
        self.assertTrue(paths[0].is_file())

    def test_restore_refuses_a_conflicting_base_at_the_original_location(self):
        entry = read_entry(store_bases(self.save, self.source, [self.bases[0]], 'export', self.archive)[0])
        conflicting = deepcopy(self.save)
        get_at(conflicting, self.bases[0].path)['RID'] = 'unrelated'
        output = timestamped_json(self.directory)
        with self.assertRaisesRegex(ReplicationError, 'conflicts'):
            restore_base(conflicting, self.source, entry, output, self.shelf)
        self.assertFalse(output.exists())

    def test_exported_bases_collision_keeps_the_shelf_pair(self):
        shelved_path = timestamped_json(self.directory)
        template = Template(self.directory / 'unused', 'Test fixture', record('Template fixture', 9))
        path = store_bases(self.save, self.source, [self.bases[0]], 'shelve',
                           self.shelf, shelved_path, template)[0]
        entry = read_entry(path)
        exports = self.directory / 'Exported_Bases'
        exports.mkdir()
        collision = exports / path.name
        collision.write_bytes(b'existing export')
        output = timestamped_json(self.directory)
        result = restore_base(load_json(shelved_path), shelved_path, entry, output, self.shelf)
        self.assertIn('Could not move', result.move_warning)
        self.assertEqual(load_json(output), self.save)
        self.assertEqual(read_entry(path), entry)
        self.assertEqual(collision.read_bytes(), b'existing export')
