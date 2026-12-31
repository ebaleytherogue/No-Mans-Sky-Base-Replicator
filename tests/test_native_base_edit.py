"""Synthetic targeted native base-edit validation; no real saves in tests."""
from pathlib import Path
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import struct
import tempfile
import unittest
from unittest.mock import patch

import native_gamesave as n
import native_base_edit as edit
from replicator import find_bases, get_at


MAP = {'v':'Version','c':'BaseContext','p':'PlayerStateData','b':'PersistentPlayerBases',
       'n':'Name','a':'GalacticAddress','o':'Objects','i':'ObjectID','x':'Position',
       'u':'Opaque','q':'Owner'}
SRC = ('BaseContext','PlayerStateData','PersistentPlayerBases',0)
DST = ('BaseContext','PlayerStateData','PersistentPlayerBases',1)
PAYLOAD = (b'{ "v":4748, "u":"unrelated \\"}][ \\u00e9", "c":{"p":{"b":['
           b'{"n":"Source","a":"0xAAA","q":"s","o":[{"i":"^PART","x":[0.30000001192092898,2,3],"u":"\xe9"}]},'
           b'{"n":"Destination","a":"0xBBB","q":"d","o" : [ {"i":"^OTHER"}, {"i":"^MORE"} ] },'
           b'{"n":"Unrelated","a":"0xCCC","o":[{"i":"^OTHER"}]}]}}}\0')


class NativeBaseEditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.document = self.make_document(self.root/'source', PAYLOAD)

    def make_document(self, folder, payload, *, name='save.hg', version=4748):
        folder.mkdir()
        path = folder/name
        data = n.pack_blocks(payload)
        path.write_bytes(data)
        words = [0]*108
        words[0], words[1] = 0xEEEEEEBE, 0x7D4
        words[14] = words[21] = len(payload)
        words[15] = len(data)
        words[17] = version-512
        words[86] = 9999
        n.metadata_path(path).write_bytes(n._crypt_metadata(struct.pack('<108I', *words), n.slot_number(path), decrypt=False))
        return n.open_native(path, require_metadata=True)

    def test_same_save_exact_splice_and_unchanged_other_values(self):
        c = edit.prepare_replication_candidate(self.document, MAP, DST, self.document, MAP, SRC)
        original = self.document.payload
        self.assertEqual(c.source_objects, 1)
        self.assertEqual(c.replaced_objects, 2)
        self.assertEqual(c.payload[:c.original_start], original[:c.original_start])
        self.assertEqual(c.payload[c.original_start+c.inserted_length:], original[c.original_end:])
        self.assertIn(b'0.30000001192092898', c.payload[c.original_start:c.original_start+c.inserted_length])
        self.assertIn(b'\xe9', c.payload[c.original_start:c.original_start+c.inserted_length])
        src = n.readable_data(original, MAP)
        dst = n.readable_data(c.payload, MAP)
        target = get_at(dst, DST)
        self.assertEqual(target['Objects'], get_at(src, SRC)['Objects'])
        self.assertEqual(target['Owner'], 'd')
        self.assertEqual(target['GalacticAddress'], '0xBBB')
        target['Objects'] = get_at(src, DST)['Objects']
        self.assertEqual(src, dst)

    def test_cross_save_remaps_only_keys_and_preserves_precision(self):
        other_map = {f'new_{key}':value for key,value in MAP.items()}
        other_raw = edit._remap_fragment(PAYLOAD[:-1].decode('latin-1'), MAP, edit._reverse(other_map)).encode('latin-1') + b'\0'
        other = self.make_document(self.root/'other', other_raw, name='save2.hg')
        c = edit.prepare_replication_candidate(self.document, MAP, DST, other, other_map, SRC)
        copied = c.payload[c.original_start:c.original_start+c.inserted_length]
        self.assertIn(b'"i":"^PART"', copied)
        self.assertNotIn(b'new_', copied)
        self.assertIn(b'0.30000001192092898', copied)

    def test_reject_same_path_missing_path_mismatched_version_and_reverse_collision(self):
        with self.assertRaises(n.NativeSaveError):
            edit.prepare_replication_candidate(self.document, MAP, SRC, self.document, MAP, SRC)
        with self.assertRaises(n.NativeSaveError):
            edit.prepare_replication_candidate(self.document, MAP, DST[:-1]+(100,), self.document, MAP, SRC)
        bad_map = dict(MAP, z='Objects')
        with self.assertRaises(n.NativeSaveError):
            edit.prepare_replication_candidate(self.document, bad_map, DST, self.document, bad_map, SRC)
        other = self.make_document(self.root/'other', PAYLOAD.replace(b'4748', b'4749'), version=4749)
        with self.assertRaisesRegex(n.NativeSaveError,'version'):
            edit.prepare_replication_candidate(self.document, MAP, DST, other, MAP, SRC)

    def test_missing_destination_construction_key_fails_closed(self):
        other = self.make_document(self.root/'other', PAYLOAD.replace(b'"i":"^PART"',b'"extra":1,"i":"^PART"'))
        with self.assertRaisesRegex(n.NativeSaveError, 'no verified destination mapping'):
            edit.prepare_replication_candidate(self.document, MAP, DST, other, dict(MAP, extra='NewField'), SRC)

    def test_new_pair_sizes_slot_unknown_metadata_and_source_unchanged(self):
        d = self.document
        folder, c = edit.write_replication_test_pair(d, MAP, DST, d, MAP, SRC, self.root/'candidate')
        out = n.open_native(folder/d.source.name, require_metadata=True)
        self.assertEqual(out.payload, c.payload)
        expected = list(d.metadata_words)
        expected[14] = expected[21] = len(c.payload)
        expected[15] = len(out.data)
        self.assertEqual(out.metadata_words, tuple(expected))
        self.assertEqual(d.source.read_bytes(), d.data)
        self.assertEqual(n.metadata_path(d.source).read_bytes(), d.metadata)
        with self.assertRaises(FileExistsError):
            edit.write_replication_test_pair(d, MAP, DST, d, MAP, SRC, folder)

    def test_mixed_json_and_base_sources_preserve_tokens(self):
        d = self.document
        source = self.root/'source.json'
        source.write_text(n.export_text(d.payload, MAP), encoding='utf-8')
        candidate = edit.prepare_json_replication_candidate(d, MAP, DST, source, SRC, source_bytes=source.read_bytes())
        self.assertIn(b'0.30000001192092898', candidate.payload[candidate.original_start:candidate.original_start+candidate.inserted_length])
        base = self.root/'source.nmsbase'
        base.write_text('{"Name":"Test","GalacticAddress":"0xAAA","Objects":[{"ObjectID":"^PART","Position":[0.30000001192092898,2,3]}]}', encoding='utf-8')
        candidate = edit.prepare_json_replication_candidate(d, MAP, DST, base, (), source_bytes=base.read_bytes())
        self.assertIn(b'0.30000001192092898', candidate.payload[candidate.original_start:candidate.original_start+candidate.inserted_length])
        previous = base.read_bytes()
        base.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(n.NativeSaveError,'changed'):
            edit.prepare_json_replication_candidate(d, MAP, DST, base, (), source_bytes=previous)

    def test_template_encoding_exact_and_single_edit_only(self):
        d = self.document
        source = self.root/'edited.json'
        text = n.export_text(d.payload, MAP)
        source.write_text(text, encoding='utf-8')
        self.assertEqual(edit.prepare_template_encoding(d, MAP, source).payload, d.payload)
        edited = text.replace('[ {"ObjectID":"^OTHER"}, {"ObjectID":"^MORE"} ]', '[{"ObjectID":"^NEW"}]')
        self.assertNotEqual(edited, text)
        source.write_text(edited, encoding='utf-8')
        c = edit.prepare_template_encoding(d, MAP, source)
        self.assertEqual(get_at(n.readable_data(c.payload, MAP), DST)['Objects'][0]['ObjectID'], '^NEW')
        source.write_text(edited.replace('0.30000001192092898','0.30000001192092899'), encoding='utf-8')
        with self.assertRaises(n.NativeSaveError):
            edit.prepare_template_encoding(d, MAP, source)
        source.write_text(edited.replace('0xBBB','0xDDD'), encoding='utf-8')
        with self.assertRaisesRegex(n.NativeSaveError,'unrelated'):
            edit.prepare_template_encoding(d, MAP, source)

    def test_cli_native_and_mixed_replication(self):
        from main import main
        mapping = self.root/'map.json'
        mapping.write_text(json.dumps(MAP), encoding='utf-8')
        d = self.document
        src = self.root/'readable.json'
        src.write_text(n.export_text(d.payload, MAP), encoding='utf-8')
        common = ['replicate','--source-base','Source','--destination-base','Destination']
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            # native -> native and sidecar
            folder = self.root/'native-output'
            self.assertEqual(main(common+['--source',str(d.source),'--destination',str(d.source),'--destination-mapping',str(mapping),'--native-output-dir',str(folder)]),0)
            self.assertTrue((folder/'replicated-base.nmsbase').exists())
            result = n.open_native(folder/d.source.name,require_metadata=True)
            self.assertEqual(len(get_at(n.readable_data(result.payload,MAP),DST)['Objects']),1)
            # JSON -> native readable output, must preserve original exact source number
            prefix = self.root/'mapped-result'
            self.assertEqual(main(common+['--source',str(src),'--destination',str(d.source),'--destination-mapping',str(mapping),'--output-prefix',str(prefix)]),0)
            self.assertIn('0.30000001192092898',prefix.with_suffix('.json').read_text(encoding='utf-8'))
            # native -> JSON destination (existing JSON serializer)
            self.assertEqual(main(common+['--source',str(d.source),'--source-mapping',str(mapping),'--destination',str(src),'--output-prefix',str(self.root/'json-result')]),0)
            self.assertEqual(main(common+['--source',str(src),'--destination',str(d.source),'--destination-mapping',str(mapping),'--native-output-dir',str(folder)]),2)

    def test_partial_pair_write_failure_rolls_back_only_new_files(self):
        folder = self.root/'failed-partial'
        original_open = Path.open
        def fail_metadata(path, *args, **kwargs):
            mode = args[0] if args else kwargs.get('mode', 'r')
            if path.parent == folder and path.name.startswith('mf_') and mode == 'xb':
                raise OSError('simulated second-file write failure')
            return original_open(path, *args, **kwargs)
        d = self.document
        with patch.object(Path, 'open', fail_metadata):
            with self.assertRaisesRegex(OSError, 'second-file'):
                edit.write_replication_test_pair(d, MAP, DST, d, MAP, SRC, folder)
        self.assertFalse(folder.exists())
        self.assertEqual(d.source.read_bytes(), d.data)
        self.assertEqual(n.metadata_path(d.source).read_bytes(), d.metadata)

    def test_stale_source_and_rollback(self):
        other = self.make_document(self.root/'other', PAYLOAD, name='save2.hg')
        other.source.write_bytes(b'changed')
        with self.assertRaisesRegex(n.NativeSaveError, 'changed'):
            edit.prepare_replication_candidate(self.document, MAP, DST, other, MAP, SRC)
        folder = self.root/'failed'
        d = self.document
        with patch('native_gamesave.open_native', side_effect=n.NativeSaveError('simulated verification failure')):
            with self.assertRaises(n.NativeSaveError):
                edit.write_replication_test_pair(d, MAP, DST, d, MAP, SRC, folder)
        self.assertFalse(folder.exists())
        self.assertEqual(d.source.read_bytes(), d.data)
        self.assertEqual(n.metadata_path(d.source).read_bytes(), d.metadata)


if __name__ == '__main__':
    unittest.main()
