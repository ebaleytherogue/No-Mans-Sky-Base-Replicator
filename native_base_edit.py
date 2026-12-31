"""Exact-span native base construction replication for separate-output workflows.

No live writes or arbitrary save modifications are supported.
All inputs are explicitly selected disposable copies; outputs are new pairs only.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import re

from native_gamesave import (MAX_FILE, MAX_PAYLOAD, NativeDocument, NativeSaveError,
                             _check_unchanged, _parse, _read, _write_payload_test_pair,
                             export_text)
from replicator import find_bases, get_at, parse_nmsbase


# Called only on JSON already validated by the strict native parser. A quoted
# string is consumed as one token, so braces and escapes in strings never affect
# structural depth. Latin-1 string offsets correspond exactly to payload bytes.
_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[\[\]{}]', re.DOTALL)
_SCALAR = re.compile(r'[^,\]} \t\r\n]+')
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.DOTALL)
_WS = re.compile(r'[ \t\r\n]*')


def _space(text, pos):
    return _WS.match(text, pos).end()


def _end(text, pos):
    char = text[pos]
    if char == '"':
        return _STRING.match(text, pos).end()
    if char not in '{[':
        return _SCALAR.match(text, pos).end()
    depth = 0
    for token in _TOKEN.finditer(text, pos):
        value = token.group()
        if value in ('{', '['):
            depth += 1
        elif value in ('}', ']'):
            depth -= 1
            if depth == 0:
                return token.end()
    raise NativeSaveError('Cannot locate complete native JSON value.')


def _value_span(text, path):
    """Locate exactly the selected value, not an equal name elsewhere in the tree."""
    pos = _space(text, 0)
    for field in path:
        char = text[pos]
        if (type(field) is str and char != '{') or (type(field) is int and (field < 0 or char != '[')) or type(field) not in (str, int):
            raise NativeSaveError('Selected path does not match native JSON structure.')
        cursor = _space(text, pos + 1)
        index = 0
        while text[cursor] not in '}]':
            if type(field) is str:
                match = _STRING.match(text, cursor)
                key = json.loads(match.group())
                cursor = _space(text, _space(text, match.end()) + 1)
                found = key == field
            else:
                found = index == field
            if found:
                pos = cursor
                break
            cursor = _space(text, _end(text, cursor))
            if text[cursor] != ',':
                raise NativeSaveError('Selected native JSON path does not exist.')
            cursor = _space(text, cursor + 1)
            index += 1
        else:
            raise NativeSaveError('Selected native JSON path does not exist.')
    return pos, _end(text, pos)


def _reverse(mapping):
    if not mapping or any(type(k) is not str or type(v) is not str or not k or not v for k, v in mapping.items()):
        raise NativeSaveError('Invalid native key mapping.')
    reverse = {v:k for k,v in mapping.items()}
    if len(reverse) != len(mapping):
        raise NativeSaveError('Native editing requires an unambiguous one-to-one mapping.')
    return reverse


def _mapped_path(path, reverse):
    try:
        return tuple(reverse[k] if isinstance(k, str) else k for k in path)
    except KeyError as exc:
        raise NativeSaveError('The selected base field is missing from the key mapping.') from exc


def _equal_exact(first, second):
    """Type-strict exact-decimal JSON equality (booleans are not numbers)."""
    stack = [(first, second)]
    while stack:
        a, b = stack.pop()
        if type(a) is not type(b):
            return False
        if isinstance(a, dict):
            if a.keys() != b.keys():
                return False
            stack.extend((value, b[key]) for key, value in a.items())
        elif isinstance(a, list):
            if len(a) != len(b):
                return False
            stack.extend(zip(a, b))
        elif a != b:
            return False
    return True


def _precise(document, mapping):
    _reverse(mapping)
    return _parse(export_text(document.payload, mapping), precise_numbers=True)


def _base(data, path):
    # The same conventional planetary-base selection contract as the existing engine.
    if path not in {base.path for base in find_bases(data)}:
        raise NativeSaveError('Select an existing recognized planetary base by its exact record path.')
    return parse_nmsbase(get_at(data, path))


def _source_unchanged(document):
    if _read(document.source, MAX_FILE) != document.data:
        raise NativeSaveError('The source native data changed since selection.')
    if document.metadata is not None:
        _check_unchanged(document)


def _remap_fragment(text, source_map, dest_reverse):
    """Convert only object-key tokens in a copied Objects array, not value tokens."""
    def convert(match):
        pos = _space(text, match.end())
        if pos == len(text) or text[pos] != ':':
            return match.group()
        raw_key = json.loads(match.group())
        try:
            key = dest_reverse[source_map[raw_key]]
        except KeyError as exc:
            raise NativeSaveError('A source construction key has no verified destination mapping.') from exc
        return match.group() if key == raw_key else json.dumps(key, ensure_ascii=True)
    return _STRING.sub(convert, text)


@dataclass(frozen=True)
class ReplicationCandidate:
    payload: bytes
    original_start: int
    original_end: int
    inserted_length: int
    source_objects: int
    replaced_objects: int


def prepare_replication_candidate(destination: NativeDocument, destination_mapping: dict,
                                  destination_path: tuple, source: NativeDocument,
                                  source_mapping: dict, source_path: tuple) -> ReplicationCandidate:
    """Copy just one Objects array; verify all unrelated payload bytes and values.

    Source and destination may be a common save or separately selected native
    copies with compatible versions and complete bijective mappings. No writes.
    """
    _check_unchanged(destination)
    _source_unchanged(source)
    same = source.source.resolve() == destination.source.resolve()
    if same and (source_path == destination_path or source.data != destination.data or source_mapping != destination_mapping):
        raise NativeSaveError('Same-save replication requires distinct records and the same source snapshot and mapping.')
    destination_reverse = _reverse(destination_mapping)
    source_reverse = _reverse(source_mapping)
    dest_data = _precise(destination, destination_mapping)
    source_data = dest_data if same else _precise(source, source_mapping)
    version = dest_data.get('Version')
    if type(version) is bool or version != destination.metadata_words[17] + 512 or source_data.get('Version') != version:
        raise NativeSaveError('Native source and destination must have the same verified save version.')
    if source.metadata_words is not None and source.metadata_words[17] + 512 != version:
        raise NativeSaveError('Native source metadata version differs from its readable payload.')
    source_text = destination.payload[:-1].decode('latin-1') if same else source.payload[:-1].decode('latin-1')
    return _splice(destination, destination_mapping, destination_path, dest_data, destination_reverse,
                   source_text, source_mapping, source_reverse, source_path, _base(source_data, source_path))


def _splice(destination, destination_mapping, destination_path, dest_data, destination_reverse,
            source_text, source_mapping, source_reverse, source_path, src_base):
    dest_base = _base(dest_data, destination_path)
    dest_text = destination.payload[:-1].decode('latin-1')
    orig_start, orig_end = _value_span(dest_text, _mapped_path(destination_path + ('Objects',), destination_reverse))
    src_start, src_end = _value_span(source_text, _mapped_path(source_path + ('Objects',), source_reverse))
    if dest_text[orig_start] != '[' or source_text[src_start] != '[':
        raise NativeSaveError('Selected construction values must be arrays.')
    fragment = source_text[src_start:src_end]
    try:
        fragment = _remap_fragment(fragment, source_mapping, destination_reverse).encode('latin-1')
    except UnicodeEncodeError as exc:
        raise NativeSaveError('Source construction contains literal characters outside the verified native encoding.') from exc
    original = destination.payload
    if original[orig_start:orig_end] == fragment:
        raise NativeSaveError('Selected construction is already byte-identical; no edited candidate is needed.')
    expected_size = len(original) - (orig_end - orig_start) + len(fragment)
    if expected_size > MAX_PAYLOAD:
        raise NativeSaveError('Edited native payload exceeds its supported size limit.')
    payload = original[:orig_start] + fragment + original[orig_end:]
    # Verify original prefix and suffix exactly, plus independent logical parity.
    inserted_end = orig_start + len(fragment)
    if payload[:orig_start] != original[:orig_start] or payload[inserted_end:] != original[orig_end:]:
        raise NativeSaveError('Unrelated native payload bytes changed.')
    changed = _parse(export_text(payload, destination_mapping), precise_numbers=True)
    target = get_at(changed, destination_path)
    if not _equal_exact(target['Objects'], src_base['Objects']):
        raise NativeSaveError('Replicated native construction differs from selected source.')
    target['Objects'] = dest_base['Objects']
    if not _equal_exact(changed, dest_data):
        raise NativeSaveError('Native edit changed values outside the selected construction array.')
    return ReplicationCandidate(payload, orig_start, orig_end, len(fragment),
                                len(src_base['Objects']), len(dest_base['Objects']))


def write_replication_test_pair(destination: NativeDocument, destination_mapping: dict,
                                destination_path: tuple, source: NativeDocument,
                                source_mapping: dict, source_path: tuple, folder: Path):
    """Developer-only edited-pair acceptance test; never overwrite existing files."""
    candidate = prepare_replication_candidate(destination, destination_mapping, destination_path,
                                              source, source_mapping, source_path)
    path = _write_payload_test_pair(destination, candidate.payload, folder,
                                    before_write=lambda: _source_unchanged(source))
    return path, candidate


def prepare_json_replication_candidate(destination: NativeDocument, destination_mapping: dict,
                                       destination_path: tuple, source_path: Path,
                                       source_record_path: tuple, *, source_bytes: bytes | None = None):
    """Preserve original readable JSON construction tokens when copying to native.

    A full gamesave source must have a matching Version. A standalone .nmsbase
    has no version field: its construction keys and values must be representable
    using the destination's complete local mapping and native string encoding.
    """
    _check_unchanged(destination)
    reverse = _reverse(destination_mapping)
    data = _precise(destination, destination_mapping)
    version = data.get('Version')
    if type(version) is bool or version != destination.metadata_words[17] + 512:
        raise NativeSaveError('Destination metadata version differs from its readable payload.')
    raw = _read(source_path, MAX_PAYLOAD)
    if source_bytes is not None and raw != source_bytes:
        raise NativeSaveError('The JSON source changed since selection.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError as exc:
        raise NativeSaveError('Source must be a readable UTF-8 JSON export.') from exc
    source_data = _parse(text, precise_numbers=True)
    if source_path.suffix.casefold() == '.nmsbase' and not source_record_path:
        source_base = parse_nmsbase(source_data)
    elif source_path.suffix.casefold() == '.json' and source_data.get('Version') == version:
        source_base = _base(source_data, source_record_path)
    else:
        raise NativeSaveError('Select a version-matched JSON gamesave or a raw .nmsbase export.')
    identity = {key:key for key in reverse}
    return _splice(destination, destination_mapping, destination_path, data, reverse,
                   text, identity, identity, source_record_path, source_base)


def write_candidate_pair(destination, candidate, folder, *, base_export=None, check_source=None):
    """Write a validated construction candidate, optional sidecar, into a new folder."""
    # Callers obtain the candidate from the exact-span replication helpers above.
    return _write_payload_test_pair(destination, candidate.payload, folder,
                                    before_write=check_source,
                                    extra={'replicated-base.nmsbase': base_export} if base_export is not None else None)


def prepare_template_encoding(destination: NativeDocument, mapping: dict, edited_json: Path,
                              *, source_bytes: bytes | None = None):
    """Encode an exact readable template export with at most one Objects change.

    All other logical values must equal the template at exact decimal precision.
    Key/order/whitespace differences are not rewritten: the native template is
    used as the byte source for everything outside the permitted construction.
    """
    _check_unchanged(destination)
    original = _precise(destination, mapping)
    raw = _read(edited_json, MAX_PAYLOAD)
    if source_bytes is not None and raw != source_bytes:
        raise NativeSaveError('The edited JSON changed after selection.')
    try:
        modified = _parse(raw.decode('utf-8-sig'), precise_numbers=True)
    except UnicodeError as exc:
        raise NativeSaveError('Edited JSON must be UTF-8.') from exc
    if _equal_exact(modified, original):
        return ReplicationCandidate(destination.payload, 0, 0, 0, 0, 0)
    original_paths = {b.path for b in find_bases(original)}
    if {b.path for b in find_bases(modified)} != original_paths:
        raise NativeSaveError('JSON changes base record identity or structure; only one construction array may change.')
    changes = [path for path in original_paths if not _equal_exact(get_at(original, path)['Objects'], get_at(modified, path)['Objects'])]
    if len(changes) != 1:
        raise NativeSaveError('JSON must match the native template except for at most one construction array.')
    path = changes[0]
    target = get_at(modified, path)
    target['Objects'] = get_at(original, path)['Objects']
    if not _equal_exact(modified, original):
        raise NativeSaveError('JSON changes unrelated fields or numerical precision; only one Objects array may change.')
    return prepare_json_replication_candidate(destination, mapping, path, edited_json, path, source_bytes=raw)
