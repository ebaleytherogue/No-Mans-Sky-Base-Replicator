"""Read-only preview data and exact-record workflow handoff helpers."""
from dataclasses import dataclass
import json
import math
from pathlib import Path

from archive import archive_candidates, discover_templates, read_entry, scan_catalog
from gamesave_base_report import decode_packed_galactic_address, galaxy_name_from_save_index
from base_files import decode_base
from preview_models import load_models, read_model_json
from replicator import ReplicationError, find_bases, get_at, load_json, parse_nmsbase


MODELS = '3D object models location'
REMEMBER_DISPLAY = 'remember_viewer_display'
DISPLAY_MODE = 'viewer_display_mode'
REPLICATE = 'Replicate a Base'
INSPECT = 'Inspect or Repair Base File'
ARCHIVE = 'Archive or Shelve this Base'
RESTORE = 'Restore this Stored Base'
PLACEHOLDER = 'Use as Shelving Placeholder'
CONNECTIONS = {'U_POWERLINE', 'U_PORTALLINE', 'U_PIPELINE'}


def display_preferences(values):
    """Normalize the app-wide preference; an unchecked Remember always defaults to Points."""
    remember = values.get(REMEMBER_DISPLAY) is True
    return {REMEMBER_DISPLAY: remember,
            DISPLAY_MODE: 'shapes' if remember and values.get(DISPLAY_MODE) == 'shapes' else 'points'}


@dataclass(frozen=True)
class PreviewEntry:
    record: dict
    source: Path
    kind: str = 'file'
    path: tuple = ()
    stored: object = None
    archive_eligible: bool = False
    native_input: object = None

    @property
    def name(self):
        return str(self.record.get('Name') or self.source.stem or '(unnamed)')

    @property
    def label(self):
        count = self.record.get('Objects', [])
        identity = (f'{self.path[0]} / base #{self.path[-1] + 1}' if len(self.path) > 1
                    else f'base #{self.path[-1] + 1}' if self.path else self.source.name)
        return f'{self.name} | {len(count) if isinstance(count, list) else 0} objects | {identity}'

    @property
    def actions(self):
        if self.kind == 'native' and self.native_input is None:
            return ()  # No validated source context to transfer.
        if self.kind in ('gamesave', 'native'):
            return (REPLICATE, ARCHIVE) if self.archive_eligible else (REPLICATE,)
        if self.kind == 'stored':
            return (REPLICATE, INSPECT, RESTORE) if not self.stored.experimental_type else (REPLICATE, INSPECT)
        if self.kind == 'placeholder':
            return REPLICATE, INSPECT, PLACEHOLDER
        return (REPLICATE, INSPECT) if 'GalacticAddress' in self.record else (INSPECT,)

    def recheck(self):
        """Re-read by path, never by name. Reject any changed record before handoff."""
        if self.kind == 'native':
            return self.recheck_native().data
        if self.kind == 'gamesave':
            data = load_json(self.source)
            try:
                current = get_at(data, self.path)
            except (KeyError, IndexError, TypeError) as exc:
                raise ReplicationError('The selected base no longer exists. Reopen the explorer.') from exc
        else:
            data = current = decode_base(self.source.read_bytes())
        if current != self.record or (self.stored is not None and read_entry(self.source) != self.stored):
            raise ReplicationError('The selected base changed on disk. Reopen the explorer before sending it.')
        return data

    def validate_loaded(self, data, native_input=None):
        """Validate the exact record against newly loaded workflow inputs."""
        if self.kind == 'native':
            if self.native_input is None or native_input is None:
                raise ReplicationError('No validated native source is available. Reopen the explorer.')
            original = self.native_input
            if (native_input.document.data != original.document.data or
                    native_input.mapping != original.mapping):
                raise ReplicationError('The native save or key mapping changed. Reopen the explorer and validate the mapping again.')
            native_input.recheck()
        try:
            current = get_at(data, self.path) if self.path else data
        except (KeyError, IndexError, TypeError) as exc:
            raise ReplicationError('The selected base no longer exists. Reopen the explorer.') from exc
        if current != self.record or (self.stored is not None and read_entry(self.source) != self.stored):
            raise ReplicationError('The selected base changed on disk. Reopen the explorer before sending it.')

    def recheck_native(self):
        if self.native_input is None:
            raise ReplicationError('No validated native source is available. Reopen the explorer.')
        from gamesave_input import load_native_input
        try:
            loaded = load_native_input(self.source, self.native_input.mapping_path)
            self.validate_loaded(loaded.data, loaded)
        except (OSError, ValueError, TypeError) as exc:
            raise ReplicationError(f'{exc}\nReopen the native preview and select or create a compatible key mapping before retrying.') from exc
        return loaded


def file_entry(path):
    path = Path(path).resolve()
    if path.suffix.casefold() != '.nmsbase':
        raise ReplicationError('Choose a .nmsbase file.')
    return PreviewEntry(decode_base(path.read_bytes()), path)


def gamesave_entries(path):
    path = Path(path).resolve()
    save = load_json(path)
    archive_paths = {base.path for base in archive_candidates(save)}
    return [PreviewEntry(get_at(save, b.path), path, 'gamesave', b.path,
                         archive_eligible=b.path in archive_paths) for b in find_bases(save)]


def native_entries(loaded):
    save = loaded.data
    archive_paths = {base.path for base in archive_candidates(save)}
    return [PreviewEntry(get_at(save, b.path), loaded.document.source, 'native', b.path,
                         archive_eligible=b.path in archive_paths, native_input=loaded)
            for b in find_bases(save)]


def folder_entries(folder):
    entries, errors = [], []
    for path in sorted(Path(folder).iterdir(), key=lambda p: p.name.casefold()):
        if path.is_file() and path.suffix.casefold() == '.nmsbase':
            try:
                entries.append(file_entry(path))
            except (OSError, ValueError, TypeError) as exc:
                errors.append(f'{path.name}: {exc}')
    return entries, errors


def library_entries(folder, kind):
    if kind == 'Placeholder_Bases':
        errors = []
        templates = discover_templates(Path(folder), errors)
        return [PreviewEntry(t.record, t.path.resolve(), 'placeholder') for t in templates], errors
    entries, errors = scan_catalog(Path(folder).resolve())
    return [PreviewEntry(e.record, e.path.resolve(), 'stored', stored=e) for e in entries], errors


def model_folder_valid(folder):
    try:
        manifest = read_model_json(Path(folder) / 'manifest.json') if folder else None
        return (isinstance(manifest, dict) and type(manifest.get('schema')) is int
                and manifest['schema'] == 1 and isinstance(manifest.get('parts'), dict))
    except (OSError, ValueError, RecursionError):
        return False


def _vector(v):
    return (isinstance(v, list) and len(v) == 3
            and all(type(x) in (int, float) and -1e12 <= x <= 1e12 for x in v))


def preview_payload(record, label, model_folder=''):
    """Only copy placement fields, not the original record or owner identifiers."""
    objects = record.get('Objects')
    if not isinstance(objects, list):
        raise ReplicationError('This record has no usable Objects array.')
    visible = []
    for index, obj in enumerate(objects):
        if not isinstance(obj, dict) or not isinstance(obj.get('ObjectID'), str) or not _vector(obj.get('Position')):
            continue
        up, at = obj.get('Up'), obj.get('At')
        oriented = _vector(up) and _vector(at) and math.hypot(*up) > 1e-9 and math.hypot(*at) > 1e-9
        if oriented:
            cross = [up[1]*at[2]-up[2]*at[1], up[2]*at[0]-up[0]*at[2], up[0]*at[1]-up[1]*at[0]]
            oriented = math.hypot(*cross) > 1e-9
        visible.append({'index': index, 'ObjectID': obj['ObjectID'], 'Position': list(obj['Position']),
                        'Up': list(up) if oriented else None, 'At': list(at) if oriented else None})
    candidates = [o for o in visible if o['Up'] is not None and o['ObjectID'].removeprefix('^') not in CONNECTIONS]
    models = load_models(Path(model_folder), candidates) if model_folder_valid(model_folder) else {}
    coverage = sum(o['ObjectID'].removeprefix('^') in models for o in candidates)
    return {'label': str(label), 'objects': visible, 'models': models, 'total': len(objects),
            'coverage': coverage, 'skipped': len(objects)-len(visible)}


def render_preview(record, label, model_folder=''):
    payload = preview_payload(record, label, model_folder)
    encoded = json.dumps(payload, allow_nan=False).replace('<', '\\u003c').replace('&', '\\u0026')
    template = Path(__file__).with_name('base_preview.html').read_text(encoding='utf-8')
    gpu_source = Path(__file__).with_name('preview_gpu.js').read_text(encoding='utf-8')
    return template.replace('/*PREVIEW_GPU*/', gpu_source).replace('/*PREVIEW_DATA*/null', encoded), payload


def metadata(entry):
    record = entry.record
    owner = record.get('Owner')
    base_type = record.get('BaseType', {})
    if isinstance(base_type, dict):
        base_type = base_type.get('PersistentBaseTypes', '(unknown)')
    reality = record.get('RealityIndex')
    try:
        if reality is None:
            packed = decode_packed_galactic_address(record.get('GalacticAddress'))
            reality = packed.get('Unknown') if packed else None
        galaxy = (galaxy_name_from_save_index(int(reality)) or '(unknown)') if reality is not None else '(unknown)'
    except (ValueError, TypeError, IndexError):
        galaxy = '(unknown)'
    lines = [entry.name, f'Base type: {base_type}', f'Address: {record.get("GalacticAddress", "(unknown)")}',
             f'Galaxy: {galaxy}', f'Source: {entry.source}', f'Record path: {entry.path}' if entry.path else '',
             'Owner:']
    lines.extend(f'  {k}: {v}' for k, v in owner.items()) if isinstance(owner, dict) else lines.append('  (unavailable)')
    if entry.kind == 'native':
        lines.append('\nNative source: read-only. Replication creates separate output files; archive/shelve changes use readable JSON only.')
        if entry.native_input is None:
            lines.append('No validated native source context is available for hand-off. Reopen the save in Browse and Preview Bases.')
        elif not entry.archive_eligible:
            lines.append('Archive/shelve hand-off is available only for eligible planetary bases.')
    return '\n'.join(line for line in lines if line)
