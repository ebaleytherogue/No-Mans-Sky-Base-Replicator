"""Shared explicit native gamesave input adapter; legacy JSON callers stay independent."""
from dataclasses import dataclass
from pathlib import Path

from native_gamesave import NativeDocument, load_mapping, open_native, readable_data
from native_base_edit import (_source_unchanged, prepare_json_replication_candidate,
                              prepare_replication_candidate, write_candidate_pair)

GAMESAVE_TYPES = [('Gamesave JSON', '*.json'), ('Native Steam player save (copy)', 'save*.hg')]


@dataclass(frozen=True)
class NativeInput:
    document: NativeDocument
    mapping: dict
    data: dict

    def recheck(self):
        _source_unchanged(self.document)


def load_native_input(path: Path, mapping_path: Path, *, destination=False):
    doc = open_native(path, require_metadata=destination)
    mapping = load_mapping(mapping_path)
    return NativeInput(doc, mapping, readable_data(doc.payload, mapping))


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
