"""Offline v1 companion protocol and conservative snapshot ownership."""
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
import uuid

from base_files import decode_base
from base_preview import file_entry
from preview_session import allow_foreground
from replicator import ReplicationError, serialize_json, write_outputs

ALIGNER = 'Location of NMS 3D Base Aligner'
ALIGNER_EXE = 'NMS-Base-Aligner.exe'
MARKER = 'nms-base-handoff-v1.txt'
PROTOCOL = 'NMS_BASE_HANDOFF_V1:aligner'
SNAPSHOT_MARKER = '.replicator-snapshot-v1'
SNAPSHOT_AGE = 7 * 24 * 60 * 60


def companion_status(folder):
    """Return the validated executable and a user-facing capability status."""
    if not folder or not str(folder).strip():
        return None, 'Not configured (optional).'
    try:
        directory = Path(folder)
        if not directory.is_absolute():
            return None, 'Choose an absolute installation folder.'
        executable = directory / ALIGNER_EXE
        if not executable.is_file():
            return None, f'Missing executable: {ALIGNER_EXE}'
        marker = directory / MARKER
        if marker.read_text(encoding='utf-8').strip() != PROTOCOL:
            return None, 'Incompatible protocol marker.'
        return executable, 'Compatible Aligner hand-off protocol detected.'
    except (OSError, ValueError):
        return None, 'Incompatible protocol: marker missing, unreadable or invalid.'


def snapshot_root():
    return Path(tempfile.gettempdir()) / 'NMSBaseReplicator' / 'hand-off'


def _plain(path, directory=False):
    """Reject links, junctions and other reparse points without following them."""
    try:
        info = path.lstat()
    except OSError:
        return False
    return (not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)))


def _safe_root(root, create=False):
    # Check every ancestor, including the app-owned directories, before operating.
    for path in reversed((root, *root.parents)):
        if create and not path.exists() and not path.is_symlink():
            path.mkdir(exist_ok=True)
        if not _plain(path, directory=True):
            return False
    return True


def _remove_snapshot(directory, *, stale_before=None):
    """Only remove the exact layout we create, never recursively."""
    if not re.fullmatch(r'[0-9a-f]{32}', directory.name) or not _plain(directory, True):
        return
    children = list(directory.iterdir())
    marker = directory / SNAPSHOT_MARKER
    if len(children) != 2 or marker not in children or not _plain(marker):
        return
    snapshot = next(p for p in children if p != marker)
    if not (snapshot.name.startswith('base-') and snapshot.suffix == '.nmsbase'
            and _plain(snapshot) and marker.read_text(encoding='ascii') == directory.name):
        return
    if stale_before is not None and any(p.lstat().st_mtime >= stale_before for p in
                                        (directory, marker, snapshot)):
        return
    snapshot.unlink()
    marker.unlink()
    directory.rmdir()


def clean_stale_snapshots(root=None, now=None):
    root = Path(root) if root is not None else snapshot_root()
    try:
        if not _safe_root(root):
            return
        for directory in root.iterdir():
            try:
                _remove_snapshot(directory, stale_before=(time.time() if now is None else now) - SNAPSHOT_AGE)
            except (OSError, ValueError):
                continue
    except OSError:
        pass  # cleanup must never prevent startup


def launch_aligner(entry, folder, root=None):
    """Recheck the exact record, write a fresh snapshot, then launch the GUI."""
    executable, status = companion_status(folder)
    if executable is None:
        raise ReplicationError(status)
    entry.recheck()
    data = serialize_json(entry.record)
    decode_base(data)  # verify raw standalone record, not display data or save wrapper
    root = Path(root) if root is not None else snapshot_root()
    if not _safe_root(root, create=True):
        raise ReplicationError('The hand-off snapshot folder is not a safe ordinary directory.')
    directory = root / uuid.uuid4().hex
    directory.mkdir()
    name = re.sub(r'[^\w .-]', '_', entry.name).strip(' .')[:70] or 'unnamed'
    snapshot = directory / f'base-{name}.nmsbase'
    marker = directory / SNAPSHOT_MARKER
    try:
        write_outputs({snapshot: data, marker: directory.name.encode('ascii')})
        process = subprocess.Popen([str(executable), '--open-base', str(snapshot.absolute())],
                                   cwd=str(executable.parent), shell=False)
    except BaseException:
        # write_outputs cleans its own partial writes; otherwise remove only our pair.
        try:
            if _safe_root(root):
                _remove_snapshot(directory)
                if _plain(directory, True) and not any(directory.iterdir()):
                    directory.rmdir()
        except (OSError, ValueError):
            pass
        raise
    allow_foreground(process.pid)
    return snapshot


def incoming_entry(path):
    path = Path(path)
    if not path.is_absolute():
        raise ReplicationError('The incoming .nmsbase path must be absolute.')
    if path.resolve().is_relative_to(snapshot_root().resolve()):
        raise ReplicationError('Save the adjusted base to a new permanent file outside the temporary hand-off folder.')
    entry = file_entry(path)
    serialize_json(entry.record)  # reject non-finite or otherwise non-serializable values
    return entry
