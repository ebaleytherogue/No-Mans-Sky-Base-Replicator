"""Synthetic native data only; no actual NMS or personal save files."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import hashlib
import json
import random
import struct
import tempfile
import unittest
from unittest.mock import patch

import native_gamesave as n
from main import main
from base_preview import PreviewEntry
from gamesave_base_report import prepare_report_data, prepare_report_rows
from replicator import find_bases, load_json, OutputExistsError


def literal_block(payload):
    """Construct a legal one-sequence raw LZ4 block for synthetic fixtures."""
    length = len(payload)
    prefix = bytes([min(length, 15) << 4])
    if length >= 15:
        count, remainder = divmod(length - 15, 255)
        prefix += b'\xff' * count + bytes([remainder])
    body = prefix + payload
    return n.HEADER.pack(n.MAGIC, len(body), length, 0) + body


def container(payload):
    return b''.join(literal_block(payload[i:i+n.BLOCK_SIZE])
                    for i in range(0, len(payload), n.BLOCK_SIZE))


class CodecTests(unittest.TestCase):
    def test_known_raw_lz4_overlap_vector(self):
        # 1 literal A, distance 1, match length 12, final 5 literals.
        raw = b'\x18A\x01\x00\x50BCDEF'
        self.assertEqual(n._decode_block(raw, 18), b'A' * 13 + b'BCDEF')

    def test_multiblock_and_latin1(self):
        payload = b'{"key":"' + b'a' * n.BLOCK_SIZE + b'\xe9"}\0'
        self.assertEqual(n.unpack_blocks(container(payload)), payload)
        self.assertTrue(n.export_text(payload).endswith('é"}'))

    def test_encoder_roundtrip_literals_matches_and_multiblock(self):
        generator = random.Random(42)
        for data in (b'a', b'abc'*10000, generator.randbytes(32768), b'A' * n.BLOCK_SIZE,
                     b'abcd' * 2048 + generator.randbytes(128) + b'xyz'*20000):
            with self.subTest(length=len(data)):
                compressed = n._encode_block(data)
                self.assertEqual(n._decode_block(compressed, len(data)), data)
        payload = b'{"x":"' + b'ABCD' * (n.BLOCK_SIZE//4 + 10) + b'"}\0'
        compressed = n.pack_blocks(payload)
        self.assertLess(len(compressed), len(payload))
        self.assertEqual(n.unpack_blocks(compressed), payload)
        with self.assertRaises(n.NativeSaveError):
            n.pack_blocks(b'not JSON\0')

    def test_malformed_frames(self):
        good = literal_block(b'{}\0')
        for raw in (b'', good[:-1], good+b'x', struct.pack('<4I', 0, 1, 1, 0)+b'x',
                    struct.pack('<4I', n.MAGIC, 1, 1, 1)+b'x',
                    struct.pack('<4I', n.MAGIC, 1, n.BLOCK_SIZE+1, 0)+b'x',
                    literal_block(b'{}'), literal_block(b'{}\0\0'),
                    literal_block(b'{')+literal_block(b'}\0')):
            with self.subTest(raw=raw[:25]), self.assertRaises(n.NativeSaveError):
                n.unpack_blocks(raw)
        with self.assertRaises(n.NativeSaveError):
            n.unpack_blocks(good, limit=2)

    def test_malformed_lz4(self):
        for raw, size in ((b'\xf0', 20), (b'\x10', 1), (b'\x00\0\0', 4),
                          (b'\x00\x01\x00', 4), (b'\x10A\x01', 6),
                          (b'\x10A\x01\x00', 5), (b'\x10A\x01\x00\x50BCDEF', 10), (b'\x1fA\x01\x00\x00\x40BCDE', 24), (b'\x10A', 2), (b'\x20AB', 1)):
            with self.subTest(raw=raw, size=size), self.assertRaises(n.NativeSaveError):
                n._decode_block(raw, size)

    def test_mapping_preserves_values_and_number_spellings(self):
        payload = b'{ "q":0.30000001192092898, "r":123456789012345678901234567890, "s":"q: \xe9 \\"", "t":[1e-100] }\0'
        expected = n.export_text(payload).replace('"q":', '"Precise":', 1).replace('"r":', '"Large":', 1).replace('"s":', '"String":', 1).replace('"t":', '"Array":', 1)
        mapped = n.export_text(payload, {'q':'Precise','r':'Large','s':'String','t':'Array'})
        self.assertEqual(mapped, expected)
        self.assertEqual(n.export_text(payload).encode('latin-1') + b'\0', payload)
        self.assertEqual(json.loads(mapped)['String'], 'q: é "')

    def test_unknown_duplicate_and_collision_fail_closed(self):
        with self.assertRaisesRegex(n.NativeSaveError, 'incomplete'):
            n.export_text(b'{"q":1,"unknown":2}\0', {'q':'Name'})
        with self.assertRaisesRegex(n.NativeSaveError, 'Duplicate'):
            n.export_text(b'{"q":1,"q":2}\0')
        with self.assertRaisesRegex(n.NativeSaveError, 'colliding'):
            n.export_text(b'{"q":1,"r":2}\0', {'q':'Name','r':'Name'})
        for payload in (b'{"x":NaN}\0', b'[]\0', b'{"x":}\0', b'{}'):
            with self.assertRaises(n.NativeSaveError):
                n.export_text(payload)
        self.assertEqual(n.export_text(b'{"x":1e999}\0', {'x':'Value'}), '{"Value":1e999}')
        with self.assertRaises(n.NativeSaveError):
            n.readable_data(b'{"x":1e999}\0', {'x':'Value'})

    def test_metadata_synthetic_independent_vector(self):
        # SHA-256 from a separate JavaScript BigInt implementation of the documented
        # six-round cipher and slot-key formula. NOT a real game metadata fixture.
        raw = struct.pack('<108I', *(i*17+3 for i in range(108)))
        encrypted = n._crypt_metadata(raw, 2, decrypt=False)
        self.assertEqual(hashlib.sha256(encrypted).hexdigest(),
                         'fff3f7d95a20ccc3579613e5d096dff94d95d0ba1d69eee3a22dbc45bb3d68d9')
        self.assertEqual(n._crypt_metadata(encrypted, 2, decrypt=True), raw)
        self.assertNotEqual(n._crypt_metadata(encrypted, 3, decrypt=True), raw)
        for size in (104, 360, 384, 431, 433):
            with self.assertRaises(n.NativeSaveError):
                n._crypt_metadata(bytes(size), 2, decrypt=True)

    def test_slot_names(self):
        self.assertEqual(n.slot_number(Path('save.hg')), 2)
        self.assertEqual(n.slot_label(Path('save2.hg')), 'Game slot 1 / Restore Point')
        self.assertEqual(n.slot_label(Path('save29.hg')), 'Game slot 15 / Autosave')
        self.assertEqual(n.slot_number(Path('save30.hg')), 31)
        for path in ('save1.hg','save31.hg','save0.hg','mf_save.hg','accountdata.hg','usersettings.hg','other.hg'):
            with self.assertRaises(n.NativeSaveError):
                n.slot_number(Path(path))


class PairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / 'save.hg'
        self.meta = self.folder / 'mf_save.hg'
        self.payload = b'{"p":{"b":[{"n":"Test","a":"0xABC","o":[]}]}}\0'
        self.data = container(self.payload)
        self.source.write_bytes(self.data)
        self.mapping = {'p':'PlayerStateData', 'b':'PersistentPlayerBases', 'n':'Name',
                        'a':'GalacticAddress', 'o':'Objects'}
        self.map_path = self.folder / 'map.json'
        self.map_path.write_text(json.dumps(self.mapping), encoding='utf-8')
        self.words = [0]*108
        self.words[0], self.words[1] = 0xEEEEEEBE, 0x7D4
        self.words[14] = self.words[21] = len(self.payload)
        self.words[15] = len(self.data)
        self.words[17] = 4231
        self.words[86] = 123456  # unknown, must survive unchanged backup
        self.write_metadata()

    def write_metadata(self, slot=2):
        self.meta.write_bytes(n._crypt_metadata(struct.pack('<108I', *self.words), slot, decrypt=False))

    def test_raw_and_mapped_exports_are_new_and_unchanged_inputs(self):
        doc = n.open_native(self.source)
        raw = n.export_json(doc, self.folder/'raw.json')
        mapped = n.export_json(doc, self.folder/'mapped.json', n.load_mapping(self.map_path))
        self.assertEqual(raw.read_text(encoding='utf-8'), self.payload[:-1].decode('latin-1'))
        self.assertEqual(find_bases(load_json(mapped))[0].name, 'Test')
        with self.assertRaises(OutputExistsError):
            n.export_json(doc, mapped, self.mapping)
        with self.assertRaises(n.NativeSaveError):
            n.export_json(doc, self.source, self.mapping)
        self.assertEqual(self.source.read_bytes(), self.data)
        self.assertTrue(self.meta.exists())

    def test_metadata_validation_and_backup(self):
        original_meta = self.meta.read_bytes()
        doc = n.open_native(self.source, require_metadata=True)
        self.assertEqual(doc.summary()['save_version'], 4743)
        self.assertEqual(doc.metadata_words[86], 123456)
        out = self.folder/'backup'
        n.backup_pair(doc, out)
        self.assertEqual((out/self.source.name).read_bytes(), self.data)
        self.assertEqual((out/self.meta.name).read_bytes(), original_meta)
        with self.assertRaises(FileExistsError):
            n.backup_pair(doc, out)
        self.assertEqual(self.source.read_bytes(), self.data)
        self.assertEqual(self.meta.read_bytes(), original_meta)

    def test_wrong_slot_size_or_format_and_missing_pair(self):
        self.write_metadata(slot=3)
        with self.assertRaises(n.NativeSaveError):
            n.open_native(self.source, require_metadata=True)
        self.words[15] += 1
        self.write_metadata()
        with self.assertRaisesRegex(n.NativeSaveError, 'sizes'):
            n.open_native(self.source, require_metadata=True)
        self.words[15] -= 1
        self.words[1] = 0x7D3
        self.write_metadata()
        with self.assertRaises(n.NativeSaveError):
            n.open_native(self.source, require_metadata=True)
        self.meta.unlink()
        with self.assertRaises(FileNotFoundError):
            n.open_native(self.source, require_metadata=True)
        self.assertEqual(n.open_native(self.source).payload, self.payload)

    def test_stale_backup_and_rollback(self):
        doc = n.open_native(self.source, require_metadata=True)
        out = self.folder/'backup'
        with patch('replicator.write_outputs', side_effect=OSError('synthetic write failure')):
            with self.assertRaises(OSError):
                n.backup_pair(doc, out)
        self.assertFalse(out.exists())
        self.meta.write_bytes(b'changed')
        with self.assertRaisesRegex(n.NativeSaveError, 'changed'):
            n.backup_pair(doc, out)
        self.assertFalse(out.exists())

    def test_report_matches_readable_export_and_native_preview_is_immutable(self):
        doc = n.open_native(self.source)
        data = n.readable_data(doc.payload, self.mapping)
        mapped = n.export_json(doc, self.folder/'mapped.json', self.mapping)
        self.assertEqual(prepare_report_data(data), prepare_report_rows(mapped))
        base = find_bases(data)[0]
        entry = PreviewEntry(data['PlayerStateData']['PersistentPlayerBases'][0], self.source, 'native', base.path)
        self.assertEqual(entry.actions, ())
        with self.assertRaises(ValueError):
            entry.recheck()
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_derive_private_candidate_from_matching_reference(self):
        reference = self.folder / 'ref.json'
        reference.write_text(n.export_text(self.payload, self.mapping), encoding='utf-8')
        candidate = n.derive_mapping(self.payload, reference)
        self.assertEqual(candidate, self.mapping)
        path = n.save_mapping(candidate, self.folder/'candidate.json')
        self.assertEqual(n.load_mapping(path), self.mapping)
        reference.write_text('{"PlayerStateData":{"PersistentPlayerBases":[{"Name":"Changed","GalacticAddress":"0xABC","Objects":[]}]}}', encoding='utf-8')
        with self.assertRaisesRegex(n.NativeSaveError, 'scalar values'):
            n.derive_mapping(self.payload, reference)
        reference.write_text('{"x":{"A":1},"y":{"B":1}}', encoding='utf-8')
        with self.assertRaisesRegex(n.NativeSaveError, 'ambiguous'):
            n.derive_mapping(b'{"x":{"q":1},"y":{"q":1}}\0', reference)
        reference.write_text('{"x":0.30000001192092898}', encoding='utf-8')
        with self.assertRaises(n.NativeSaveError):
            n.derive_mapping(b'{"q":0.30000001192092899}\0', reference)

    def test_reencoded_no_change_candidate(self):
        doc = n.open_native(self.source, require_metadata=True)
        original = self.meta.read_bytes()
        folder = n.write_reencoded_test_pair(doc, self.folder/'candidate')
        result = n.open_native(folder/self.source.name, require_metadata=True)
        self.assertEqual(result.payload, doc.payload)
        expected = list(doc.metadata_words)
        expected[15] = len(result.data)
        self.assertEqual(result.metadata_words, tuple(expected))
        self.assertEqual(self.source.read_bytes(), self.data)
        self.assertEqual(self.meta.read_bytes(), original)
        with self.assertRaises(FileExistsError):
            n.write_reencoded_test_pair(doc, folder)

    def test_cli_native_paths_and_encoding_gate(self):
        with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as errors:
            self.assertEqual(main(['native','list',str(self.source),'--mapping',str(self.map_path)]), 0)
            self.assertIn('Test', output.getvalue())
            self.assertEqual(main(['native','validate',str(self.source)]), 0)
            self.assertEqual(main(['native','decode',str(self.source),'--raw','--output',str(self.folder/'raw.json')]), 0)
            ref_path = self.folder/'reference.json'
            ref_path.write_text(n.export_text(self.payload, self.mapping), encoding='utf-8')
            self.assertEqual(main(['native','derive-map',str(self.source),'--reference',str(ref_path),'--output',str(self.folder/'candidate-map.json')]), 0)
            self.assertEqual(main(['native','encode']), 2)
            self.assertIn('disabled', errors.getvalue())
            self.assertEqual(main(['native','backup',str(self.source),'--output-dir',str(self.folder/'backup')]), 0)


if __name__ == '__main__':
    unittest.main()
