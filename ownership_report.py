"""Create an offline CSV catalog from raw NMSE base exports."""
import csv
from dataclasses import dataclass
from datetime import datetime
from io import StringIO
import json
import os
from pathlib import Path

from base_files import PLANETARY_TYPES, base_files_in, current_type, decode_base, is_vector
from bulk_export import INVALID_FILENAME, candidates, fields, galaxy_index, packed_galactic_address
from galaxy_names import GALAXY_NAMES
from replicator import OutputExistsError, ReplicationError, write_outputs


OWNER_COLUMNS = {
    'USN': 'Owner username (Owner.USN)',
    'UID': 'Owner user ID (Owner.UID)',
    'LID': 'Owner local ID (Owner.LID)',
    'PTK': 'Owner platform (Owner.PTK)',
    'TS': 'Owner timestamp (Owner.TS)',
}
BASE_COLUMNS = {
    'LastEditedById': 'Last editor ID (LastEditedById)',
    'LastEditedByUsername': 'Last editor username (LastEditedByUsername)',
    'PlatformToken': 'Base platform token (PlatformToken)',
    'RID': 'Base record ID (RID)',
    'LastUpdateTimestamp': 'Base update timestamp (LastUpdateTimestamp)',
}
ADDRESS_FIELDS = (
    ('VoxelX', 'Galactic voxel X', 0, 12, True),
    ('VoxelY', 'Galactic voxel Y', 24, 8, True),
    ('VoxelZ', 'Galactic voxel Z', 12, 12, True),
    ('SolarSystemIndex', 'Solar system index', 40, 12, False),
    ('PlanetIndex', 'Planet index', 52, 4, False),
)
VECTORS = ('Position', 'Forward')
NAME = 'Base name (Name)'
FILENAME = 'Source filename'
FOLDERNAME = 'Source foldername'
MODIFIED = 'Source file last modified'
PART_COUNT = 'Base part count'
STATUS = 'Parsing status'
ERROR = 'Error description'
COMPLETENESS = 'Ownership completeness'
HEADINGS = [
    NAME, 'Base type (BaseType.PersistentBaseTypes)', PART_COUNT, FILENAME, FOLDERNAME, MODIFIED,
    ERROR, COMPLETENESS,
    *OWNER_COLUMNS.values(), *BASE_COLUMNS.values(), 'Raw owner (Owner)',
    'Raw galactic address (GalacticAddress)', 'Raw galaxy index (RealityIndex)',
    'Galaxy index (RealityIndex)', 'Galaxy name', 'Portal address (hex glyphs)',
    'Signal booster coordinates', *(f'{label} ({key})' for key, label, *_ in ADDRESS_FIELDS),
    *(f'{key} {axis}' for key in VECTORS for axis in 'XYZ'),
    STATUS,
]


@dataclass(frozen=True)
class OwnershipReportResult:
    output: Path
    count: int
    issues: int
    folders: int
    skipped: tuple[str, ...]


def csv_text(value, force_text=False):
    if not value:
        return value
    # Quoting CSV columns alone does not stop spreadsheet formula evaluation.
    if force_text or value[0] in '\t\r\n' or value.lstrip().startswith(
            ('=', '+', '-', '@', '＝', '＋', '－', '＠', "'")):
        return "'" + value
    return value


def raw_value(record, key):
    if key not in record:
        return ''
    value = record[key]
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=True, allow_nan=False)


def decode_location(record):
    address = record.get('GalacticAddress')
    packed = packed_galactic_address(address)
    coordinates = {}
    for key, _, shift, bits, signed in ADDRESS_FIELDS:
        modulus = 1 << bits
        lower = -(modulus // 2) if signed else 0
        if packed is not None:
            value = (packed >> shift) & (modulus - 1)
            if signed and value >= modulus // 2:
                value -= modulus
        else:
            value = fields(address).get(key)
        if type(value) is int and lower <= value < lower + modulus:
            coordinates[key] = value

    index = galaxy_index(record)
    location = {
        'Raw galactic address (GalacticAddress)': csv_text(raw_value(record, 'GalacticAddress'), True),
        'Raw galaxy index (RealityIndex)': csv_text(raw_value(record, 'RealityIndex'), True),
        'Galaxy index (RealityIndex)': index,
        'Galaxy name': GALAXY_NAMES[index] if index is not None else '',
    }
    for key, label, *_ in ADDRESS_FIELDS:
        location[f'{label} ({key})'] = coordinates.get(key)
    if {'VoxelX', 'VoxelY', 'VoxelZ', 'SolarSystemIndex'} <= coordinates.keys():
        x, y, z, system = (coordinates[key] for key in
                           ('VoxelX', 'VoxelY', 'VoxelZ', 'SolarSystemIndex'))
        location['Signal booster coordinates'] = (
            f'{(x + 2047) & 0xfff:04X}:{(y + 127) & 0xff:04X}:'
            f'{(z + 2047) & 0xfff:04X}:{system:04X}'
        )
        if 'PlanetIndex' in coordinates:
            planet = coordinates['PlanetIndex']
            location['Portal address (hex glyphs)'] = csv_text(
                f'{planet:X}{system:03X}{y & 0xff:02X}{z & 0xfff:03X}{x & 0xfff:03X}', True)
    return location, bool(coordinates)


def has_value(value):
    if isinstance(value, str):
        return value.strip() not in {'', '0', '-1'}
    return type(value) is int and value not in {0, -1}


def ownership_status(record):
    owner = fields(record.get('Owner'))
    if all(has_value(owner.get(key)) for key in OWNER_COLUMNS):
        return 'Complete owner record'
    if any(has_value(value) for value in owner.values()) or any(
        has_value(record.get(key)) for key in ('LastEditedById', 'LastEditedByUsername', 'PlatformToken')
    ):
        return 'Partial ownership metadata'
    return 'No populated ownership metadata'


def invalid_constant(value):
    raise ReplicationError(f'{value} is not valid JSON.')


def report_row(path):
    row = {FILENAME: csv_text(path.name), FOLDERNAME: csv_text(os.path.abspath(path.parent)),
           STATUS: 'Invalid', COMPLETENESS: 'Unknown'}
    issues = []
    try:
        row[MODIFIED] = datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')
    except (OSError, ValueError, OverflowError) as exc:
        issues.append(f'Source file last modified unavailable: {exc}')
    try:
        record = decode_base(path.read_bytes(), parse_constant=invalid_constant)
        row[PART_COUNT] = len(record['Objects'])
        name = record.get('Name')
        base_type = current_type(record)
        location, has_coordinates = decode_location(record)
        owner = fields(record.get('Owner'))
        metadata = {
            **location,
            NAME: csv_text(name) if isinstance(name, str) else '',
            'Base type (BaseType.PersistentBaseTypes)': csv_text(base_type or ''),
            'Raw owner (Owner)': csv_text(raw_value(record, 'Owner')),
            **{label: csv_text(raw_value(owner, key), key in {'UID', 'LID', 'PTK', 'TS'})
               for key, label in OWNER_COLUMNS.items()},
            **{label: csv_text(raw_value(record, key), key != 'LastEditedByUsername')
               for key, label in BASE_COLUMNS.items()},
        }
        if 'Name' in record and not isinstance(name, str):
            issues.append('Name must be text when present.')
        if not has_coordinates and ('GalacticAddress' in record or base_type in PLANETARY_TYPES):
            issues.append('GalacticAddress does not contain usable coordinates.')
        packed = packed_galactic_address(record.get('GalacticAddress'))
        if packed is not None and location['Galaxy index (RealityIndex)'] != (packed >> 32) & 0xff:
            issues.append('RealityIndex conflicts with the galaxy encoded in GalacticAddress.')
        if 'Owner' in record and not isinstance(record['Owner'], dict):
            issues.append('Owner must be a JSON object when present.')
        for key in VECTORS:
            vector = record.get(key)
            if is_vector(vector):
                metadata.update({f'{key} {axis}': value for axis, value in zip('XYZ', vector)})
            elif key in record or base_type in PLANETARY_TYPES:
                issues.append(f'{key} must contain three finite numbers.')
        # Reject unpaired Unicode surrogates before they can prevent the whole CSV from saving.
        for value in metadata.values():
            if isinstance(value, str):
                value.encode('utf-8')
        row.update(metadata)
        row[STATUS] = 'Metadata issues' if issues else 'Parsed'
        row[ERROR] = csv_text(' '.join(issues))
        row[COMPLETENESS] = ownership_status(record)
        sort_name = name.strip().casefold() if isinstance(name, str) else ''
    except (OSError, ValueError, RecursionError) as exc:
        row[ERROR] = csv_text(' '.join([*issues, str(exc)]))
        sort_name = ''
    return (not sort_name, sort_name, path.name.casefold(), path.name,
            str(path.parent).casefold(), str(path.parent)), row


def generate_ownership_report(folder, now, *, recursive=False, progress=None):
    folder = Path(os.path.abspath(folder))
    skipped = []

    def notify(message, completed=0, total=0):
        if progress is not None:
            progress(message, completed, total)

    paths = base_files_in(folder, recursive,
                          on_error=lambda path, exc: skipped.append(f'{path}: {exc}'),
                          on_folder=lambda path: notify(f'Scanning folder: {path}'))
    if not paths:
        message = 'No .nmsbase files were found in the selected folder'
        message += ' or its accessible sub-folders.' if recursive else '.'
        if skipped:
            message += '\n\nSkipped inaccessible paths:\n' + '\n'.join(skipped)
        raise ReplicationError(message)
    entries = []
    total = len(paths)
    notify(f'Processing 0 of {total:,} files', 0, total)
    for completed, path in enumerate(paths, 1):
        entries.append(report_row(path))
        notify(f'Processed {completed:,} of {total:,} files', completed, total)
    entries.sort(key=lambda entry: entry[0])
    notify('Writing CSV report...', total, total)
    buffer = StringIO(newline='')
    writer = csv.DictWriter(buffer, HEADINGS, quoting=csv.QUOTE_ALL)
    writer.writeheader()
    writer.writerows(row for _, row in entries)
    data = buffer.getvalue().encode('utf-8-sig')
    # Leave room for the report prefix, timestamp, and collision suffix.
    folder_name = INVALID_FILENAME.sub('_', folder.name or 'Root')
    folder_name = folder_name.encode('utf-16-le')[:400].decode('utf-16-le', errors='ignore')
    stem = f"Base Ownership_{folder_name}_{now:%Y-%m-%d_%H%M}"
    for name in candidates(stem, '.csv'):
        path = folder / name
        try:
            write_outputs({path: data})
        except OutputExistsError:
            continue
        return OwnershipReportResult(path, total, sum(row[STATUS] != 'Parsed' for _, row in entries),
                                     len({source.parent for source in paths}), tuple(skipped))
