"""Experimental, read-only NMS Steam player-save access (no Qt or network).

Format facts: jeffrose/nms-save-editor docs/format/{save-file,metadata}.md.
See NATIVE-GAMESAVE.md for provenance, scope, and release gates.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, DecimalException
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct


class NativeSaveError(ValueError):
    """Invalid, unknown, or unsafe native save data."""


MAGIC = 0xFEEDA1E5
BLOCK_SIZE = 0x80000
MAX_PAYLOAD = 256 * 1024 * 1024
MAX_FILE = MAX_PAYLOAD + MAX_PAYLOAD // 255 + 1024 * 1024
MAX_MAP = 16 * 1024 * 1024
HEADER = struct.Struct('<4I')
MASK = 0xFFFFFFFF
DELTA = 0x9E3779B9
NATIVE_FILTER = ('Steam player save', 'save*.hg')
WRITE_GATE = ('Unrestricted JSON-to-native encoding is disabled. Use Replicate a Base for validated construction-only native output, or export JSON instead.')


def _read(path: Path, limit: int) -> bytes:
    with Path(path).open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise NativeSaveError(f'{path.name}: exceeds supported size limit.')
    return data


def slot_number(path: Path) -> int:
    """Storage index, not the displayed game slot; account/settings excluded."""
    match = re.fullmatch(r'save(?:(?:[2-9]|[12][0-9]|30))?\.hg', Path(path).name, re.I)
    if not match:
        raise NativeSaveError('Choose a Steam player file named save.hg or save2.hg through save30.hg.')
    return int(Path(path).stem[4:] or '1') + 1


def metadata_path(path: Path) -> Path:
    slot_number(path)
    return Path(path).with_name('mf_' + Path(path).name)


def slot_label(path: Path) -> str:
    number = slot_number(path) - 1
    return f'Game slot {(number + 1) // 2} / {"Autosave" if number % 2 else "Restore Point"}'


def _decode_block(data: bytes, expected: int) -> bytes:
    """Decode one raw LZ4 block using bounded literal and overlapping match copies."""
    if not 0 < expected <= BLOCK_SIZE or not data:
        raise NativeSaveError('Invalid LZ4 block length.')
    out = bytearray()
    cursor = 0
    used_match = False

    def extended(length):
        nonlocal cursor
        if length == 15:
            while True:
                if cursor >= len(data):
                    raise NativeSaveError('Truncated LZ4 length.')
                increment = data[cursor]
                cursor += 1
                length += increment
                if length > expected:
                    raise NativeSaveError('LZ4 length exceeds declared output.')
                if increment != 255:
                    break
        return length

    while cursor < len(data):
        token = data[cursor]
        cursor += 1
        literals = extended(token >> 4)
        if cursor + literals > len(data) or len(out) + literals > expected:
            raise NativeSaveError('Invalid LZ4 literal length.')
        out.extend(data[cursor:cursor + literals])
        cursor += literals
        if cursor == len(data):
            if len(out) != expected:
                raise NativeSaveError('LZ4 output does not match declared size.')
            if used_match and literals < 5:
                raise NativeSaveError('LZ4 final literal sequence is too short.')
            return bytes(out)
        if cursor + 2 > len(data):
            raise NativeSaveError('Truncated LZ4 match offset.')
        offset = int.from_bytes(data[cursor:cursor + 2], 'little')
        cursor += 2
        if not offset or offset > len(out):
            raise NativeSaveError('Invalid LZ4 match offset.')
        length = extended(token & 15) + 4
        if expected - len(out) < 12:
            raise NativeSaveError('LZ4 match starts too near the end of the block.')
        used_match = True
        if len(out) + length > expected:
            raise NativeSaveError('LZ4 match exceeds declared output.')
        # Repeating the already-produced prefix handles overlapping matches.
        chunk = bytes(out[-offset:])
        repeats, remainder = divmod(length, offset)
        out.extend(chunk * repeats + chunk[:remainder])
    raise NativeSaveError('LZ4 block lacks a final literal sequence.')


def _length_extension(length: int) -> bytes:
    quotient, remainder = divmod(length, 255)
    return b'\xff' * quotient + bytes([remainder])


def _encode_block(data: bytes) -> bytes:
    """Independent greedy raw LZ4 encoder for disposable round-trip candidates.

    Use a 64 KiB backward match window and preserve LZ4's final literal rules.
    No game-specific compression implementation or external runtime is required.
    """
    if not 0 < len(data) <= BLOCK_SIZE:
        raise NativeSaveError('Invalid source block size.')
    out = bytearray()
    last_seen = {}
    anchor = cursor = 0
    end = len(data)

    def sequence(literals, offset=None, length=0):
        literal_count = len(literals)
        match_code = length - 4 if offset is not None else 0
        out.append((min(literal_count, 15) << 4) | min(match_code, 15))
        if literal_count >= 15:
            out.extend(_length_extension(literal_count - 15))
        out.extend(literals)
        if offset is not None:
            out.extend(offset.to_bytes(2, 'little'))
            if match_code >= 15:
                out.extend(_length_extension(match_code - 15))

    while cursor <= end - 12:
        key = data[cursor:cursor + 4]
        previous = last_seen.get(key)
        last_seen[key] = cursor
        if previous is None or cursor - previous > 65535:
            cursor += 1
            continue
        length = 4
        # At least five final literals must remain. Source is immutable, so
        # overlapping repeated patterns are naturally matched against it.
        while cursor + length < end - 5 and data[previous + length] == data[cursor + length]:
            length += 1
        sequence(data[anchor:cursor], cursor - previous, length)
        cursor += length
        anchor = cursor
        for pos in range(max(0, cursor - 3), cursor):
            last_seen[data[pos:pos + 4]] = pos
    sequence(data[anchor:])
    return bytes(out)


def pack_blocks(payload: bytes) -> bytes:
    """Encode a valid payload; callers must validate the resulting pair."""
    if not payload or len(payload) > MAX_PAYLOAD:
        raise NativeSaveError('Empty or oversized payload.')
    export_text(payload)
    out = bytearray()
    for start in range(0, len(payload), BLOCK_SIZE):
        block = payload[start:start + BLOCK_SIZE]
        encoded = _encode_block(block)
        out.extend(HEADER.pack(MAGIC, len(encoded), len(block), 0))
        out.extend(encoded)
    result = bytes(out)
    if unpack_blocks(result) != payload:
        raise NativeSaveError('Compressed payload verification failed.')
    return result


def unpack_blocks(data: bytes, *, limit: int = MAX_PAYLOAD) -> bytes:
    """Require known framing, bounded sizes, complete blocks and a terminal NUL."""
    if not data or len(data) > MAX_FILE:
        raise NativeSaveError('Empty or oversized native data file.')
    cursor = 0
    out = bytearray()
    while cursor < len(data):
        if len(data) - cursor < HEADER.size:
            raise NativeSaveError('Truncated native block header.')
        magic, compressed, expanded, reserved = HEADER.unpack_from(data, cursor)
        cursor += HEADER.size
        if magic != MAGIC or reserved != 0:
            raise NativeSaveError('Unsupported native block magic or reserved field.')
        if not 0 < expanded <= BLOCK_SIZE or not 0 < compressed <= expanded + expanded // 255 + 16:
            raise NativeSaveError('Unsupported native block sizes.')
        if len(out) + expanded > limit or cursor + compressed > len(data):
            raise NativeSaveError('Truncated or oversized native payload.')
        out.extend(_decode_block(data[cursor:cursor + compressed], expanded))
        cursor += compressed
        if cursor < len(data) and expanded != BLOCK_SIZE:
            raise NativeSaveError('Unexpected short non-final native block.')
    if not out or out[-1] != 0 or 0 in out[:-1]:
        raise NativeSaveError('Expected exactly one terminating NUL and no embedded raw NUL bytes.')
    return bytes(out)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise NativeSaveError(f'Duplicate or colliding JSON key: {key!r}.')
        result[key] = value
    return result


def _constant(value):
    raise NativeSaveError(f'Unsupported JSON constant: {value}.')


def _parse(text: str, *, lexical_numbers=False, precise_numbers=False):
    def finite_number(token):
        value = float(token)
        if not math.isfinite(value):
            raise NativeSaveError('Numeric value is outside the supported read-only analysis range.')
        return value

    if lexical_numbers:
        options = {'parse_int': str, 'parse_float': str}
    elif precise_numbers:
        options = {'parse_int': Decimal, 'parse_float': Decimal}
    else:
        options = {'parse_float': finite_number}
    try:
        result = json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_constant, **options)
    except (json.JSONDecodeError, RecursionError, UnicodeError, DecimalException) as exc:
        raise NativeSaveError('Unsupported or malformed native JSON payload.') from exc
    if not isinstance(result, dict):
        raise NativeSaveError('Native player payload must be a JSON object.')
    return result


# Consume entire quoted strings, including escaped quotes; only change key tokens.
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.DOTALL)


def load_mapping(path: Path) -> dict[str, str]:
    try:
        mapping = _parse(_read(Path(path), MAX_MAP).decode('utf-8-sig'))
    except UnicodeError as exc:
        raise NativeSaveError('Mapping must be a UTF-8 JSON object.') from exc
    if not mapping or any(not isinstance(v, str) or not k or not v for k, v in mapping.items()):
        raise NativeSaveError('Mapping must contain nonempty source-key to readable-key string pairs.')
    return mapping


def export_text(payload: bytes, mapping: dict[str, str] | None = None) -> str:
    """Preserve numeric lexemes, ordering, whitespace and Latin-1 byte values.

    No mapping means intentionally obfuscated JSON. Mapped output requires a
    complete explicit map for the actual payload, not an inferred partial map.
    """
    if not payload.endswith(b'\0') or b'\0' in payload[:-1]:
        raise NativeSaveError('Missing or invalid native JSON terminator.')
    text = payload[:-1].decode('latin-1')
    _parse(text, lexical_numbers=True)
    if mapping is None:
        return text
    if not mapping or any(not isinstance(k, str) or not isinstance(v, str) or not k or not v
                          for k, v in mapping.items()):
        raise NativeSaveError('Invalid key mapping.')

    def map_key(match):
        end = match.end()
        while end < len(text) and text[end] in ' \t\r\n':
            end += 1
        if end == len(text) or text[end] != ':':
            return match.group()
        source = json.loads(match.group())
        if source not in mapping:
            raise NativeSaveError(f'Mapping is incomplete: missing key {source!r}.')
        return json.dumps(mapping[source], ensure_ascii=True)

    mapped = _STRING.sub(map_key, text)
    _parse(mapped, lexical_numbers=True)  # Reject sibling collisions after mapping.
    return mapped


def derive_mapping(payload: bytes, reference: Path) -> dict[str, str]:
    """Infer a private candidate map from the user's EXACT matching JSON export.

    Assumes matching object-key order and verifies all array shapes and scalar
    values at exact decimal precision. Rejects both forward and reverse ambiguity.
    Equal-valued siblings cannot independently prove their key identities; this
    is intentionally an opt-in local candidate, never a bundled universal map.
    """
    try:
        original = _parse(export_text(payload), precise_numbers=True)
        readable = _parse(_read(Path(reference), MAX_PAYLOAD).decode('utf-8-sig'), precise_numbers=True)
    except UnicodeError as exc:
        raise NativeSaveError('Reference must be a UTF-8 JSON export.') from exc
    mapping, reverse = {}, {}
    stack = [(original, readable)]
    while stack:
        native, mapped = stack.pop()
        if type(native) is not type(mapped):
            raise NativeSaveError('Reference data type differs from the native save. Use the exact same save point.')
        if isinstance(native, dict):
            if len(native) != len(mapped):
                raise NativeSaveError('Reference object structure differs from the native save.')
            for (source, value), (target, expected) in zip(native.items(), mapped.items()):
                if mapping.setdefault(source, target) != target or reverse.setdefault(target, source) != source:
                    raise NativeSaveError('Reference has ambiguous mapping or different key order.')
                stack.append((value, expected))
        elif isinstance(native, list):
            if len(native) != len(mapped):
                raise NativeSaveError('Reference array structure differs from the native save.')
            stack.extend(zip(native, mapped))
        elif native != mapped:
            raise NativeSaveError('Reference scalar values differ from the native save. Use the exact same save point.')
    if not mapping or _parse(export_text(payload, mapping), precise_numbers=True) != readable:
        raise NativeSaveError('Mapped payload does not match the reference JSON.')
    return mapping


def save_mapping(mapping: dict[str, str], output: Path) -> Path:
    from replicator import write_outputs
    output = Path(output)
    if output.suffix.casefold() != '.json':
        raise NativeSaveError('Choose a new .json mapping filename.')
    write_outputs({output: (json.dumps(mapping, ensure_ascii=True, indent=2) + '\n').encode('utf-8')})
    return output


def readable_data(payload: bytes, mapping: dict[str, str]) -> dict:
    return _parse(export_text(payload, mapping))


def _key(slot: int) -> tuple[int, ...]:
    rotated = slot ^ 0x1422CB8C
    rotated = ((rotated << 13) | (rotated >> 19)) & MASK
    return ((rotated * 5 + 0xE6546B64) & MASK, 0x44415645, 0x5259414E, 0x47524E54)


def _mix(z, y, total, key, index, e):
    return (((z >> 5 ^ y << 2) + (y >> 3 ^ z << 4)) ^
            ((total ^ y) + (key[(index & 3) ^ e] ^ z))) & MASK


def _crypt_metadata(raw: bytes, slot: int, *, decrypt: bool) -> bytes:
    """Fixed six-round XXTEA variant for modern 432-byte metadata only."""
    if len(raw) != 432 or not 2 <= slot <= 31:
        raise NativeSaveError('Only modern 432-byte Steam player metadata is supported.')
    words = list(struct.unpack('<108I', raw))
    key = _key(slot)
    if decrypt:
        total, y = (6 * DELTA) & MASK, words[0]
        for _ in range(6):
            e = (total >> 2) & 3
            for i in range(len(words) - 1, -1, -1):
                z = words[i - 1]
                words[i] = y = (words[i] - _mix(z, y, total, key, i, e)) & MASK
            total = (total - DELTA) & MASK
    else:
        total, z = 0, words[-1]
        for _ in range(6):
            total = (total + DELTA) & MASK
            e = (total >> 2) & 3
            for i in range(len(words)):
                y = words[(i + 1) % len(words)]
                words[i] = z = (words[i] + _mix(z, y, total, key, i, e)) & MASK
    return struct.pack('<108I', *words)


@dataclass(frozen=True)
class NativeDocument:
    source: Path
    data: bytes
    payload: bytes
    metadata: bytes | None = None
    metadata_words: tuple[int, ...] | None = None

    def summary(self) -> dict:
        result = {'file': self.source.name, 'slot': slot_label(self.source),
                  'storage_index': slot_number(self.source), 'compressed_bytes': len(self.data),
                  'payload_bytes': len(self.payload), 'sha256': hashlib.sha256(self.data).hexdigest(),
                  'metadata_checked': self.metadata_words is not None}
        if self.metadata_words is not None:
            result.update(metadata_format=hex(self.metadata_words[1]),
                          save_version=self.metadata_words[17] + 512,
                          timestamp_unix=self.metadata_words[89],
                          metadata_sha256=hashlib.sha256(self.metadata).hexdigest())
        return result


def _validate_metadata(meta: bytes, slot: int, data_len: int, payload_len: int):
    plain = _crypt_metadata(meta, slot, decrypt=True)
    words = struct.unpack('<108I', plain)
    if words[0] != 0xEEEEEEBE or words[1] != 0x7D4:
        raise NativeSaveError('Metadata slot, signature, or format does not match supported layout.')
    if words[14] != payload_len or words[21] != payload_len or words[15] != data_len:
        raise NativeSaveError('Metadata sizes do not match the selected native data file.')
    if _crypt_metadata(plain, slot, decrypt=False) != meta:
        raise NativeSaveError('Metadata cipher round-trip failed.')
    return words

def open_native(path: Path, *, require_metadata=False) -> NativeDocument:
    """Read only explicitly selected copies; never discover live save directories."""
    path = Path(path)
    slot = slot_number(path)
    data = _read(path, MAX_FILE)
    payload = unpack_blocks(data)
    export_text(payload)  # Validate JSON without converting numeric tokens.
    if not require_metadata:
        return NativeDocument(path, data, payload)
    companion = metadata_path(path)
    meta = _read(companion, 432)
    words = _validate_metadata(meta, slot, len(data), len(payload))
    # Check both files again to catch ordinary concurrent changes during reading.
    if _read(path, MAX_FILE) != data or _read(companion, 432) != meta:
        raise NativeSaveError('Selected save pair changed during reading. Close the game and use a stable copy.')
    return NativeDocument(path, data, payload, meta, words)


def export_json(document: NativeDocument, output: Path, mapping=None) -> Path:
    """Only create new .json files, never replace the original or an existing export."""
    from replicator import write_outputs
    output = Path(output)
    if output.suffix.lower() != '.json':
        raise NativeSaveError('Choose a new .json output filename.')
    write_outputs({output: export_text(document.payload, mapping).encode('utf-8')})
    return output


def _check_unchanged(document: NativeDocument):
    if document.metadata is None or document.metadata_words is None:
        raise NativeSaveError('A verified matching metadata pair is required.')
    if (_read(document.source, MAX_FILE) != document.data or
            _read(metadata_path(document.source), 432) != document.metadata):
        raise NativeSaveError('Source pair changed after validation. Select it again.')


def _write_new_pair(document, folder, data, metadata, *, verify=None, extra=None):
    from replicator import write_outputs
    _check_unchanged(document)
    folder = Path(folder)
    folder.mkdir()  # Existing destination or missing parent is an error.
    data_out, meta_out = folder / document.source.name, folder / metadata_path(document.source).name
    outputs = {data_out: data, meta_out: metadata}
    if extra:
        if any(Path(name).name != name or Path(name).suffix.casefold() != '.nmsbase' for name in extra):
            folder.rmdir()
            raise NativeSaveError('Invalid native pair sidecar filename.')
        outputs.update({folder/name: content for name,content in extra.items()})
    created = False
    try:
        write_outputs(outputs)
        created = True
        if _read(data_out, MAX_FILE) != data or _read(meta_out, 432) != metadata:
            raise NativeSaveError('Pair copy verification failed.')
        if verify is not None:
            verify(data_out, meta_out)
    except Exception:
        if created:
            for output in outputs:
                output.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass
        raise
    return folder


def backup_pair(document: NativeDocument, folder: Path) -> Path:
    """Copy verified bytes to a newly created directory with no overwrite or renaming."""
    return _write_new_pair(document, folder, document.data, document.metadata)


def _prepare_payload_pair(document: NativeDocument, payload: bytes) -> tuple[bytes, bytes]:
    """Internal candidate encoder; not an unrestricted public native writer."""
    _check_unchanged(document)
    compressed = pack_blocks(payload)
    words = list(document.metadata_words)
    words[14] = words[21] = len(payload)
    words[15] = len(compressed)
    slot = slot_number(document.source)
    encrypted = _crypt_metadata(struct.pack('<108I', *words), slot, decrypt=False)
    if _validate_metadata(encrypted, slot, len(compressed), len(payload)) != tuple(words):
        raise NativeSaveError('Re-encoded metadata verification failed.')
    return compressed, encrypted


def _write_payload_test_pair(document: NativeDocument, payload: bytes, folder: Path, *, before_write=None, extra=None) -> Path:
    """Private, separate-folder acceptance-test writer preserving all non-size metadata."""
    compressed, encrypted = _prepare_payload_pair(document, payload)
    if before_write is not None:
        before_write()

    def verify(data_path, meta_path):
        candidate = open_native(data_path, require_metadata=True)
        expected = list(document.metadata_words)
        expected[14] = expected[21] = len(payload)
        expected[15] = len(compressed)
        if candidate.payload != payload or candidate.metadata_words != tuple(expected):
            raise NativeSaveError('Re-encoded test pair did not preserve the intended payload and metadata.')
        # Preserve the original save timestamp for isolated verification only.
        timestamp = document.metadata_words[89]
        if timestamp:
            os.utime(data_path, (timestamp, timestamp))
            os.utime(meta_path, (timestamp, timestamp))

    return _write_new_pair(document, folder, compressed, encrypted, verify=verify, extra=extra)


def prepare_reencoded_pair(document: NativeDocument) -> tuple[bytes, bytes]:
    """No-change encoder for explicitly authorized disposable validation."""
    return _prepare_payload_pair(document, document.payload)


def write_reencoded_test_pair(document: NativeDocument, folder: Path) -> Path:
    """Developer-only no-change test pair, in a new folder; not exposed in app or CLI."""
    return _write_payload_test_pair(document, document.payload, folder)
