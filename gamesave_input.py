"""Shared explicit native gamesave input adapter; legacy JSON callers stay independent."""
from dataclasses import dataclass
from pathlib import Path
import json

from native_gamesave import NativeDocument, load_mapping, open_native, readable_data
from native_base_edit import (_source_unchanged, prepare_json_replication_candidate,
                              prepare_replication_candidate, write_candidate_pair)
from replicator import load_json
from base_files import decode_base


@dataclass(frozen=True)
class NativeInput:
    document: NativeDocument
    mapping: dict
    data: dict
    mapping_path: Path

    def recheck(self):
        _source_unchanged(self.document)


def load_native_input(path: Path, mapping_path: Path, *, destination=False):
    doc = open_native(Path(path).resolve(), require_metadata=destination)
    mapping_path = Path(mapping_path).resolve()
    mapping = load_mapping(mapping_path)
    return NativeInput(doc, mapping, readable_data(doc.payload, mapping), mapping_path)


def read_replication_inputs(mode, destination_path, source_path, dest_map=None, src_map=None):
    """Shared input loading for the replication wizard and viewer hand-offs."""
    dest_native = destination_path.suffix.casefold() == '.hg'
    src_native = source_path.suffix.casefold() == '.hg'
    destination = load_native_input(destination_path, Path(dest_map), destination=True) if dest_native else None
    dest_data = destination.data if destination else load_json(destination_path)
    source = (load_native_input(source_path, Path(src_map)) if mode else destination) if src_native else None
    raw = source_path.read_bytes() if mode and dest_native and not src_native else None
    if not mode:
        src_data = dest_data
    elif source:
        src_data = source.data
    elif mode == 2:
        src_data = decode_base(raw if raw is not None else source_path.read_bytes())
    else:
        src_data = json.loads(raw.decode('utf-8-sig')) if raw is not None else load_json(source_path)
    return destination, source, dest_data, src_data, raw


def native_candidate(destination, target_path, source_path, source_record_path, *, native_source=None, source_bytes=None):
    if native_source is not None:
        return prepare_replication_candidate(destination.document, destination.mapping, target_path,
                                             native_source.document, native_source.mapping, source_record_path)
    return prepare_json_replication_candidate(destination.document, destination.mapping, target_path,
                                              Path(source_path), source_record_path, source_bytes=source_bytes)


def check_replication_source(source_path, native_source, source_bytes):
    if native_source is not None:
        native_source.recheck()
    elif source_bytes is not None and Path(source_path).read_bytes() != source_bytes:
        from native_gamesave import NativeSaveError
        raise NativeSaveError('The JSON source changed since selection.')
