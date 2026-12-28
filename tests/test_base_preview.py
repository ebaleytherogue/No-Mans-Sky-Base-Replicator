from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from base_preview import (ARCHIVE, INSPECT, PLACEHOLDER, REPLICATE, PreviewEntry, file_entry,
                          folder_entries, gamesave_entries, library_entries, metadata,
                          model_folder_valid, preview_payload, render_preview)
from replicator import ReplicationError


def record(name='Same', address='0x123456'):
    return {'Name': name, 'GalacticAddress': address, 'BaseType': {'PersistentBaseTypes': 'HomePlanetBase'},
            'Owner': {'UID': 'private-player-id'}, 'Position': [0,0,0], 'Forward': [0,0,1],
            'Objects': [{'ObjectID': '^BASE_FLAG', 'Position': [0,0,0], 'Up': [0,1,0], 'At': [0,0,1]},
                        {'ObjectID': '^F_FLOOR', 'Position': [4,2,0], 'Up': [0,2,0], 'At': [0,0,2]}]}


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def save(self, name, data):
        file = self.root / name
        file.write_text(json.dumps(data), encoding='utf-8')
        return file

    def make_models(self, entries=None):
        folder = self.root / 'models'
        folder.mkdir(exist_ok=True)
        (folder / 'mesh.json').write_text(json.dumps({'vertices': [[0,0,0],[2,0,0],[0,1,0]],
                                                    'indices': [0,1,2]}))
        (folder / 'manifest.json').write_text(json.dumps({'schema':1,'parts': entries or {'F_FLOOR':'mesh.json'}}))
        return folder

    def test_geometry_payload_is_read_only_minimal_and_handles_missing_positions(self):
        base = record()
        base['Objects'] += [{'ObjectID':'^MISSING','Position':[1,2,3]},
                            {'ObjectID':'^BAD','Position':[float('inf'),0,0]}]
        original = deepcopy(base)
        payload = preview_payload(base, 'Test')
        self.assertEqual(base, original)
        self.assertEqual(payload['total'], 4)
        self.assertEqual(payload['skipped'], 1)
        self.assertEqual(payload['objects'][2]['Up'], None)
        self.assertNotIn('private-player-id', json.dumps(payload))
        self.assertEqual(payload['coverage'], 0)

    def test_models_optional_partial_coverage_and_invalid_path(self):
        folder = self.make_models()
        self.assertTrue(model_folder_valid(str(folder)))
        loaded = preview_payload(record(), 'base', str(folder))
        self.assertEqual(loaded['coverage'], 1)
        self.assertIn('F_FLOOR', loaded['models'])
        self.assertEqual(loaded['objects'][1]['Up'], [0,2,0])
        folder = self.make_models({'F_FLOOR':'../outside.json'})
        self.assertEqual(preview_payload(record(), 'base', folder)['coverage'], 0)
        self.assertFalse(model_folder_valid(self.root))

    def test_safe_embedded_data_and_no_editor_actions(self):
        html, payload = render_preview(record(), '</script><script>alert(1)</script>')
        self.assertNotIn('</script><script>alert(1)</script>', html)
        self.assertIn('\\u003c/script>', html)
        self.assertNotIn('private-player-id', html)
        self.assertNotIn('Download adjusted', html)
        self.assertIn('connect-src \'none\'', html)
        self.assertIn('class PreviewGPU', html)
        self.assertNotIn('/*PREVIEW_GPU*/', html)

    def test_exact_record_path_and_stale_handoff(self):
        first, second = record(), record(address='0xFF')
        path = self.save('save.json', {'BaseContext':{'PlayerStateData':{'PersistentPlayerBases':[first, second]}}})
        before = path.read_bytes()
        entries = gamesave_entries(path)
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(entries[0].path, entries[1].path)
        self.assertIn(ARCHIVE, entries[1].actions)
        self.assertEqual(entries[1].record, second)
        entries[1].recheck()
        self.assertEqual(path.read_bytes(), before)
        self.save('save.json', {'BaseContext':{'PlayerStateData':{'PersistentPlayerBases':[second, first]}}})
        with self.assertRaises(ReplicationError):
            entries[1].recheck()

    def test_folder_and_placeholder_compatibility(self):
        good = self.save('base.nmsbase', record())
        self.save('broken.nmsbase', {'wrong': 1})
        entries, errors = folder_entries(self.root)
        self.assertEqual(len(entries), 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(entries[0].actions, (REPLICATE, INSPECT))
        entries, errors = library_entries(self.root, 'Placeholder_Bases')
        self.assertEqual(entries[0].source, good.resolve())
        self.assertIn(PLACEHOLDER, entries[0].actions)
        self.assertIn('private-player-id', metadata(entries[0]))
        changed = record('changed')
        self.save('base.nmsbase', changed)
        with self.assertRaises(ReplicationError):
            entries[0].recheck()

    def test_recognized_non_address_export_only_inspect(self):
        base = record()
        del base['GalacticAddress']
        entry = file_entry(self.save('base.nmsbase', base))
        self.assertEqual(entry.actions, (INSPECT,))
        entry.recheck()


if __name__ == '__main__':
    unittest.main()
