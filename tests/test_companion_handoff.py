"""Companion capability, exact record snapshots and safe cleanup."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from base_preview import PreviewEntry, file_entry, gamesave_entries, library_entries
from archive import store_bases, Template
from replicator import find_bases
from companion_handoff import (ALIGNER, ALIGNER_EXE, MARKER, PROTOCOL, SNAPSHOT_AGE,
                               companion_status, clean_stale_snapshots, incoming_entry, launch_aligner)
from preferences import Preferences, REMEMBER_FOLDERS
from replicator import ReplicationError, load_json, serialize_json


class CompanionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / 'Aligner space café'
        self.folder.mkdir()
        self.exe = self.folder / ALIGNER_EXE
        self.marker = self.folder / MARKER
        self.exe.touch()
        self.marker.write_text(PROTOCOL + '\n', encoding='utf-8')
        self.snapshots = self.root / 'snapshots'
        self.record = dict(Name='Base / café', GalacticAddress='0x123456', Owner={'UID':'123'},
                           BaseType={'PersistentBaseTypes':'HomePlanetBase'}, Position=[1,2,3],
                           Forward=[0,0,1], Objects=[{'ObjectID':'^SWITCH', 'Position':[0,0,0]},
                                                    {'ObjectID':'^U_POWERLINE', 'Extra':{'Endpoint':1}}])
        self.source = self.root / 'source café.nmsbase'
        self.source.write_bytes(serialize_json(self.record))

    def test_marker_validation_and_preferences(self):
        self.assertEqual(companion_status(self.folder)[0], self.exe)
        self.marker.unlink()
        self.assertIsNone(companion_status(self.folder)[0])
        self.marker.write_text('NMS_BASE_HANDOFF_V1:replicator')
        self.assertIsNone(companion_status(self.folder)[0])
        self.exe.unlink()
        self.assertIn('Missing executable', companion_status(self.folder)[1])
        self.assertIn('Not configured', companion_status('')[1])
        prefsfile = self.root / 'prefs.json'
        prefs = Preferences(Mock(), prefsfile)
        self.assertTrue(prefs.update({ALIGNER: str(self.folder).replace('\\','/'), REMEMBER_FOLDERS: False}))
        self.assertEqual(Preferences(Mock(), prefsfile).folder(ALIGNER), str(self.folder))
        self.assertTrue(prefs.update({ALIGNER: '   '}))
        self.assertEqual(Preferences(Mock(), prefsfile).folder(ALIGNER), '')

    def test_exact_snapshot_unique_cli_and_original_unchanged(self):
        before = self.source.read_bytes()
        entry = file_entry(self.source)
        with patch('companion_handoff.subprocess.Popen', return_value=Mock(pid=71)) as spawn, \
                patch('companion_handoff.allow_foreground') as foreground:
            one = launch_aligner(entry, self.folder, self.snapshots)
            spawn.assert_called_once_with([str(self.exe), '--open-base', str(one)],
                                          cwd=str(self.folder), shell=False)
            foreground.assert_called_once_with(71)
            two = launch_aligner(entry, self.folder, self.snapshots)
        self.assertNotEqual(one, two)
        self.assertEqual(load_json(one), self.record)
        self.assertEqual(load_json(two), self.record)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertIn('café', one.name)

    def test_gamesave_and_placeholder_recheck(self):
        save = self.root / 'save.json'
        save.write_bytes(serialize_json({'PlayerStateData':{'PersistentPlayerBases':[self.record]}}))
        entry = gamesave_entries(save)[0]
        placeholder = PreviewEntry(self.record, self.source, 'placeholder')
        with patch('companion_handoff.subprocess.Popen', return_value=Mock(pid=71)), \
                patch('companion_handoff.allow_foreground'):
            for item in (entry, placeholder):
                self.assertEqual(load_json(launch_aligner(item, self.folder, self.snapshots)), self.record)
        save.write_bytes(serialize_json({'PlayerStateData':{'PersistentPlayerBases':[{**self.record,'Name':'Changed'}]}}))
        with patch('companion_handoff.subprocess.Popen') as spawn:
            with self.assertRaisesRegex(ReplicationError, 'changed'):
                launch_aligner(entry, self.folder, self.snapshots)
            spawn.assert_not_called()

    def test_archived_shelved_and_placeholder_catalogs_preserve_records(self):
        record = {**self.record, 'Objects': [
            dict(ObjectID='^BASE_FLAG', Position=[0,0,0], Up=[0,1,0], At=[0,0,1]),
            *self.record['Objects']]}
        save = {'PlayerStateData': {'PersistentPlayerBases': [record]}}
        source = self.root / 'full-save.json'
        source.write_bytes(serialize_json(save))
        base = find_bases(save)[0]
        template_record = {**record, 'Objects': [record['Objects'][0]]}
        template = Template(None, 'Template', template_record)
        placeholder = self.root / 'placeholder'
        placeholder.mkdir()
        (placeholder / 'one.nmsbase').write_bytes(serialize_json(template_record))
        candidates, errors = library_entries(placeholder, 'Placeholder_Bases')
        self.assertFalse(errors)
        self.assertEqual(len(candidates), 1)
        for action in ('archive', 'shelve'):
            folder = self.root / action
            store_bases(save, source, [base], action, folder, self.root / (action + '.json'),
                        template if action == 'shelve' else None)
            entries, errors = library_entries(folder, 'Archived_Bases')
            self.assertFalse(errors)
            self.assertEqual(len(entries), 1)
            candidates.extend(entries)
        with patch('companion_handoff.subprocess.Popen', return_value=Mock(pid=71)), \
                patch('companion_handoff.allow_foreground'):
            for entry in candidates:
                original = entry.source.read_bytes()
                snapshot = launch_aligner(entry, self.folder, self.snapshots)
                self.assertEqual(load_json(snapshot), entry.record)
                self.assertEqual(entry.source.read_bytes(), original)

    def test_cleanup_does_not_follow_directory_link(self):
        outside = self.root / 'outside'
        outside.mkdir()
        external = outside / 'base-external.nmsbase'
        external.write_bytes(self.source.read_bytes())
        self.snapshots.mkdir()
        link = self.snapshots / ('a' * 32)
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Directory symlinks unavailable')
        clean_stale_snapshots(self.snapshots, now=time.time() + SNAPSHOT_AGE + 100)
        self.assertTrue(external.exists())
        self.assertTrue(link.is_symlink())

    def test_failed_launch_and_legacy_rejection(self):
        entry = file_entry(self.source)
        with patch('companion_handoff.subprocess.Popen', side_effect=OSError('failed')):
            with self.assertRaisesRegex(OSError, 'failed'):
                launch_aligner(entry, self.folder, self.snapshots)
        self.assertEqual(list(self.snapshots.iterdir()), [])
        self.marker.unlink()
        with patch('companion_handoff.subprocess.Popen') as spawn:
            with self.assertRaisesRegex(ReplicationError, 'Incompatible'):
                launch_aligner(entry, self.folder, self.snapshots)
            spawn.assert_not_called()

    def test_cleanup_only_owned_stale_exact_layout(self):
        entry = file_entry(self.source)
        with patch('companion_handoff.subprocess.Popen', return_value=Mock(pid=71)), \
                patch('companion_handoff.allow_foreground'):
            old, fresh, extra = [launch_aligner(entry,self.folder,self.snapshots) for _ in range(3)]
        age = time.time() - SNAPSHOT_AGE - 100
        unmanaged = self.snapshots / ('f' * 32)
        unmanaged.mkdir()
        (unmanaged / 'base-external.nmsbase').write_bytes(self.source.read_bytes())
        (extra.parent / 'user-file.nmsbase').write_bytes(self.source.read_bytes())
        for directory in (old.parent, extra.parent, unmanaged):
            for child in directory.iterdir():
                os.utime(child, (age,age))
            os.utime(directory,(age,age))
        clean_stale_snapshots(self.snapshots)
        self.assertFalse(old.exists())
        for path in (fresh, extra, unmanaged / 'base-external.nmsbase', self.source):
            self.assertTrue(path.exists())

    def test_incoming_valid_invalid_missing_and_non_address(self):
        self.assertEqual(incoming_entry(self.source).record, self.record)
        self.assertEqual(incoming_entry(self.source).actions, ('Replicate a Base','Inspect or Repair Base File'))
        with self.assertRaises(OSError):
            incoming_entry(self.root / 'missing.nmsbase')
        self.source.write_text('{bad', encoding='utf-8')
        with self.assertRaises(ValueError):
            incoming_entry(self.source)
        self.source.write_bytes(serialize_json({'PlayerStateData':{},'Objects':[],'GalacticAddress':'0x1'}))
        with self.assertRaises(ReplicationError):
            incoming_entry(self.source)
        record = dict(self.record)
        del record['GalacticAddress']
        self.source.write_bytes(serialize_json(record))
        self.assertEqual(incoming_entry(self.source).actions, ('Inspect or Repair Base File',))


if __name__ == '__main__':
    unittest.main()
