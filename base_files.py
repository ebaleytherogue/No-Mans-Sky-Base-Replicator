"""Ownership and conservative integrity operations for raw NMSE base exports."""
from dataclasses import dataclass
from copy import deepcopy
import json
from math import isfinite
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISDIR, S_ISREG
from tempfile import NamedTemporaryFile

from replicator import ReplicationError, serialize_json, write_outputs


BASE_TYPES = (
    'HomePlanetBase', 'FreighterBase', 'ExternalPlanetBase', 'CivilianFreighterBase',
    'FriendsPlanetBase', 'FriendsFreighterBase', 'SpaceBase', 'PlayerSpaceBase',
    'PlayerShipBase', 'UITempShipBase',
)
TYPE_WARNING = 'Experimental Usage Only. Know what you are doing prior to changing the Base Type.'
OWNERSHIP_KEYS = {'Owner', 'LastEditedById', 'LastEditedByUsername', 'PlatformToken'}
PLANETARY_TYPES = {'HomePlanetBase', 'ExternalPlanetBase', 'FriendsPlanetBase'}


@dataclass(frozen=True)
class OwnershipOptions:
    enabled: bool = False
    keep_own: bool = False
    remove_others: bool = False

    def apply(self, record, ownership):
        if not self.enabled:
            return record
        if self.keep_own:
            strip = ownership != 'OWNED'
        elif self.remove_others:
            strip = ownership == 'OTHER_PLAYERS'
        else:
            strip = True
        return strip_ownership(record) if strip else record


def strip_ownership(record):
    # Preserve the raw base shape and every unrelated game field.
    return {key: value for key, value in record.items() if key not in OWNERSHIP_KEYS}


def replace_ownership(record, player_profile):
    """Return a copy carrying the current player's complete available owner metadata."""
    if not isinstance(player_profile, dict) or not isinstance(player_profile.get('Owner'), dict):
        raise ReplicationError('Current player ownership information is unavailable.')
    replaced = {key: value for key, value in record.items() if key not in OWNERSHIP_KEYS}
    replaced.update({key: deepcopy(value) for key, value in player_profile.items()
                     if key in OWNERSHIP_KEYS})
    return replaced


def current_type(record):
    value = record.get('BaseType')
    if isinstance(value, dict):
        value = value.get('PersistentBaseTypes')
    return value if isinstance(value, str) and value else None


def with_base_type(record, value):
    if value not in BASE_TYPES or value == current_type(record):
        raise ReplicationError('Choose a supported base type different from the current type.')
    existing = record.get('BaseType')
    fields = existing if isinstance(existing, dict) else {}
    return {**record, 'BaseType': {**fields, 'PersistentBaseTypes': value}}


def type_diagnostic(record):
    value = current_type(record)
    if 'BaseType' not in record:
        return 'BaseType is missing.'
    if value not in BASE_TYPES:
        return 'BaseType.PersistentBaseTypes is missing or unrecognized.'
    return None


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReplicationError(f'Duplicate JSON key {key!r}. Resolve the conflicting data manually.')
        result[key] = value
    return result


def decode_base(data, *, parse_constant=None):
    record = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_unique_keys,
                        parse_constant=parse_constant)
    if not isinstance(record, dict) or not isinstance(record.get('Objects'), list):
        raise ReplicationError('Expected a raw JSON base record with an Objects array.')
    if {'PlayerStateData', 'PersistentPlayerBases', 'BaseContext', 'ExpeditionContext'} & record.keys():
        raise ReplicationError('This contains gamesave data. Choose a raw .nmsbase export.')
    if ('GalacticAddress' not in record and current_type(record) not in BASE_TYPES
            and not {'BaseVersion', 'Position', 'Forward'} <= record.keys()):
        raise ReplicationError('No GalacticAddress or recognizable base metadata was found.')
    return record


def is_vector(value):
    return (isinstance(value, list) and len(value) == 3
            and all((type(number) is float and isfinite(number))
                    or (type(number) is int and abs(number) <= 10**308) for number in value))


def inspect_base(data):
    """Return the decoded record, blocking issues, and lossless repairs."""
    try:
        record = decode_base(data)
        serialize_json(record)
    except (ValueError, RecursionError) as exc:
        return None, [str(exc)], []
    issues = []
    repairs = []
    address = record.get('GalacticAddress')
    base_kind = current_type(record)
    requires_address = base_kind is None or base_kind in PLANETARY_TYPES
    if (requires_address or 'GalacticAddress' in record) and (
            type(address) not in (int, str) or (isinstance(address, str) and not address.strip())):
        issues.append('GalacticAddress does not contain a usable address.')
    for key in ('Position', 'Forward'):
        if not is_vector(record.get(key)):
            issues.append(f'{key} must contain three finite numbers.')
    for index, obj in enumerate(record['Objects'], 1):
        if not isinstance(obj, dict):
            issues.append(f'Object {index} is not a JSON object.')
            continue
        object_id = obj.get('ObjectID')
        if not isinstance(object_id, str) or not object_id.strip():
            issues.append(f'Object {index} has no usable ObjectID.')
        for key in ('Position', 'Up', 'At'):
            if not is_vector(obj.get(key)):
                issues.append(f'Object {index} has an invalid {key} vector.')
    if 'Owner' in record and not isinstance(record['Owner'], dict):
        issues.append('Owner must be a JSON object when present.')
    if isinstance(record.get('BaseType'), str) and base_kind in BASE_TYPES:
        repairs.append('Normalize the existing base type into the NMSE object format.')
    if data.startswith(b'\xef\xbb\xbf'):
        repairs.append('Remove the UTF-8 byte order mark.')
    return record, issues, repairs


def repair_copy(source, output, replacement_type=None):
    if source.suffix.casefold() != '.nmsbase' or output.suffix.casefold() != '.nmsbase':
        raise ReplicationError('Use .nmsbase files for both input and output.')
    record, issues, repairs = inspect_base(source.read_bytes())
    if issues:
        raise ReplicationError('\n'.join(issues))
    if replacement_type is not None:
        record = with_base_type(record, replacement_type)
    elif not repairs:
        raise ReplicationError('There is no automatic repair for this file.')
    elif isinstance(record.get('BaseType'), str) and current_type(record) in BASE_TYPES:
        record = {**record, 'BaseType': {'PersistentBaseTypes': current_type(record)}}
    data = serialize_json(record)
    _, issues, _ = inspect_base(data)
    if issues:
        raise ReplicationError('\n'.join(issues))
    write_outputs({output: data})


def is_link(path):
    info = path.lstat()
    return path.is_symlink() or bool(getattr(info, 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def base_files_in(folder, recursive=False, *, on_error=None, on_folder=None):
    """Find regular exports, optionally reporting skipped entries during a read-only scan.

    Callers that modify files retain the strict, fail-on-error default.
    The selected root must always be accessible.
    """
    if not folder.is_dir() or is_link(folder):
        raise ReplicationError('Choose an existing base exports folder without links.')
    files = []

    def skipped(path, exc):
        if on_error is None:
            raise exc
        on_error(path, exc)

    def visit(directory):
        if on_folder is not None:
            on_folder(directory)
        try:
            entries = sorted(directory.iterdir())
        except OSError as exc:
            if directory == folder:
                raise
            skipped(directory, exc)
            return
        for path in entries:
            try:
                if is_link(path):
                    continue
                # Use stat rather than is_file/is_dir, which can hide access failures.
                mode = path.stat().st_mode
                if S_ISREG(mode) and path.suffix.casefold() == '.nmsbase':
                    files.append(path)
                elif recursive and S_ISDIR(mode):
                    visit(path)
            except OSError as exc:
                skipped(path, exc)

    visit(folder)
    return files


def strip_file(path):
    if path.suffix.casefold() != '.nmsbase' or not path.is_file() or is_link(path):
        raise ReplicationError('Choose a regular .nmsbase file.')
    original = path.read_bytes()
    record = decode_base(original)
    stripped = strip_ownership(record)
    if stripped == record:
        return False
    data = serialize_json(stripped)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        if is_link(path) or path.read_bytes() != original:
            raise ReplicationError('The file changed after it was read.')
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True
