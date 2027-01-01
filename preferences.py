"""Persist and edit the wizard's folder and window preferences."""
import os
import ctypes
from ctypes import wintypes
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from replicator import ReplicationError, load_json, serialize_json
from base_preview import MODELS, REMEMBER_DISPLAY, DISPLAY_MODE, display_preferences, model_folder_valid
from companion_handoff import ALIGNER, companion_status


GAMESAVES = 'Gamesave files location'
NATIVE_GAMESAVES = 'Native NMS Gamesaves'
NATIVE_MAPPING = 'Default native gamesave key mapping file'
GAMESAVE_REPORTS = 'Gamesave Base Report output folder'
OWNERSHIP_REPORT_FOLDER = 'ownership_report_folder'
DUPE_REPAIR_FOLDER = 'Duplicate Base Repair output folder'
FOLDERS = ('Archived_Bases', 'Shelved_Bases', 'Placeholder_Bases', GAMESAVES,
           NATIVE_GAMESAVES, GAMESAVE_REPORTS, DUPE_REPAIR_FOLDER, MODELS, ALIGNER)
PATH_PREFERENCES = FOLDERS + (OWNERSHIP_REPORT_FOLDER, NATIVE_MAPPING)
REMEMBER_FOLDERS = 'remember_browsed_locations'
REMEMBER_WINDOW = 'remember_window_location'
PREFERENCES_POSITION = 'preferences_window_position'


def monitor_work_area(widget, rect, nearest=False):
    """Find the usable monitor containing a rectangle, including negative coordinates."""
    if sys.platform == 'win32':
        class MonitorInfo(ctypes.Structure):
            _fields_ = [('size', wintypes.DWORD), ('monitor', wintypes.RECT),
                        ('work', wintypes.RECT), ('flags', wintypes.DWORD)]

        user32 = ctypes.windll.user32
        monitor_from_rect = user32.MonitorFromRect
        monitor_from_rect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
        monitor_from_rect.restype = wintypes.HANDLE
        monitor = monitor_from_rect(ctypes.byref(wintypes.RECT(*rect)), 2 if nearest else 0)
        if not monitor:
            return None
        get_info = user32.GetMonitorInfoW
        get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
        get_info.restype = wintypes.BOOL
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if get_info(monitor, ctypes.byref(info)):
            return info.work.left, info.work.top, info.work.right, info.work.bottom
    # Tk virtual desktop fallback for other platforms.
    x, y = widget.winfo_vrootx(), widget.winfo_vrooty()
    area = x, y, x + widget.winfo_vrootwidth(), y + widget.winfo_vrootheight()
    if nearest or (rect[0] < area[2] and rect[2] > area[0]
                   and rect[1] < area[3] and rect[3] > area[1]):
        return area
    return None


def preferences_location(root, dialog, saved):
    """Restore a reachable title bar, otherwise center on the main window."""
    width, height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
    if (isinstance(saved, list) and len(saved) == 2
            and all(type(value) is int and -(2**31) <= value < 2**31 - width - height
                    for value in saved)):
        x, y = saved
        title = (x, y, x + width, y + 24)
        area = monitor_work_area(dialog, title)
        if (area and area[1] <= y and y + 24 <= area[3]
                and min(title[2], area[2]) - max(x, area[0]) >= 64):
            return x, y
    px, py = root.winfo_x(), root.winfo_y()
    pw, ph = root.winfo_width(), root.winfo_height()
    x, y = px + (pw - width) // 2, py + (ph - height) // 2
    area = monitor_work_area(root, (px, py, px + pw, py + ph), nearest=True)
    if area:
        left, top, right, bottom = area
        x = max(left, min(x, right - width))
        y = max(top, min(y, bottom - height))
    return x, y


def normalize_folder_path(value):
    """Return a nonempty folder path using the current platform's separators."""
    if value in (None, ''):
        return ''
    stripped = os.fspath(value).strip()
    return os.path.normpath(stripped) if stripped else ''


class Preferences:
    def __init__(self, root, path=None):
        self.root = root
        self.path = path or (Path(os.environ.get('LOCALAPPDATA', Path.home()))
                             / 'NMS Base Replicator' / 'folders.json')
        app = Path(sys.executable) if getattr(sys, 'frozen', False) else Path(__file__)
        self.defaults = {
            'Archived_Bases': str(Path.home() / 'Documents' / 'Archived_Bases'),
            'Shelved_Bases': str(Path.home() / 'Documents' / 'Shelved_Bases'),
            'Placeholder_Bases': str(app.resolve().parent / 'Placeholder_Bases'),
            GAMESAVES: '',
            NATIVE_GAMESAVES: '',
            NATIVE_MAPPING: '',
            GAMESAVE_REPORTS: '',
            DUPE_REPAIR_FOLDER: '',
            MODELS: '',
            ALIGNER: '',
            OWNERSHIP_REPORT_FOLDER: '',
            REMEMBER_FOLDERS: True,
            REMEMBER_WINDOW: False,
            PREFERENCES_POSITION: [],
            REMEMBER_DISPLAY: False,
            DISPLAY_MODE: 'points',
        }
        try:
            values = load_json(self.path) if self.path.exists() else {}
        except ReplicationError:
            values = {}
        self.values = self.defaults.copy()
        if isinstance(values, dict):
            for key, default in self.defaults.items():
                if type(values.get(key)) is type(default):
                    self.values[key] = values[key]
            if isinstance(values.get('window_position'), str):
                self.values['window_position'] = values['window_position']
        for key in PATH_PREFERENCES:
            self.values[key] = normalize_folder_path(self.values.get(key, ''))
        self.values.update(display_preferences(self.values))

        # The previous report-folder default pointed into Documents. Treat that
        # automatically supplied value as unset so it cannot keep redirecting
        # reports there after upgrading.
        old_report_default = normalize_folder_path(
            Path.home() / 'Documents' / 'Gamesave_Base_Reports')
        if self.values[GAMESAVE_REPORTS].casefold() == old_report_default.casefold():
            self.values[GAMESAVE_REPORTS] = self.values[GAMESAVES]
        self.last_position = self.values.get('window_position')
        self.restore_position()
        root.bind('<Configure>', self.track_position, add='+')
        root.protocol('WM_DELETE_WINDOW', self.close)

    def folder(self, key):
        value = normalize_folder_path(self.values[key])
        if value:
            return value
        if key == GAMESAVE_REPORTS:
            return normalize_folder_path(self.values[GAMESAVES])
        return normalize_folder_path(self.defaults[key])

    def update(self, changes):
        values = {**self.values, **changes}
        for key in PATH_PREFERENCES:
            if key in values:
                values[key] = normalize_folder_path(values[key])
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(serialize_json(values))
            temporary.replace(self.path)
        except OSError as exc:
            messagebox.showerror('Preferences could not be saved', str(exc), parent=self.root)
            return False
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self.values = values
        return True

    def remember(self, key, path):
        normalized = normalize_folder_path(path)
        if self.values[REMEMBER_FOLDERS] and self.values[key] != normalized:
            self.update({key: normalized})

    def remember_gamesave(self, path):
        """Keep native input and readable JSON browse history independent."""
        path = Path(path)
        if path.suffix.casefold() == '.hg':
            self.remember(NATIVE_GAMESAVES, path.parent)
        elif path.suffix.casefold() == '.json':
            self.remember(GAMESAVES, path.parent)

    def restore_position(self):
        position = self.values.get('window_position', '')
        match = re.fullmatch(r'([+-]\d+)([+-]\d+)', position)
        if self.values[REMEMBER_WINDOW] and match:
            x, y = map(int, match.groups())
            if (abs(x) < self.root.winfo_vrootwidth()
                    and abs(y) < self.root.winfo_vrootheight()):
                self.root.geometry(position)

    def track_position(self, event=None):
        if (self.values[REMEMBER_WINDOW] and (event is None or event.widget == self.root)
                and self.root.state() == 'normal'):
            position = re.search(r'[+-]\d+[+-]\d+$', self.root.geometry())
            if position:
                self.last_position = position.group()

    def close(self):
        self.track_position()
        if self.values[REMEMBER_WINDOW] and self.last_position:
            self.update({'window_position': self.last_position})
        self.root.destroy()

    def show(self, on_save, on_cancel=None):
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title('Preferences')
        dialog.transient(self.root)
        panel = ttk.Frame(dialog, padding=16)
        panel.pack(fill='both', expand=True)
        folders = {}

        def browse(variable):
            path = filedialog.askdirectory(parent=dialog, initialdir=variable.get() or None)
            if path:
                variable.set(normalize_folder_path(path))

        for key in FOLDERS:
            variable = folders[key] = tk.StringVar(value=self.folder(key))
            ttk.Label(panel, text=key).pack(anchor='w')
            row = ttk.Frame(panel)
            row.pack(fill='x', pady=(0, 8))
            ttk.Entry(row, width=60, textvariable=variable).pack(side='left', fill='x', expand=True)
            ttk.Button(row, text='Browse…', command=lambda var=variable: browse(var)).pack(side='right', padx=8)
            if key == ALIGNER:
                ttk.Button(row, text='Clear', command=lambda var=variable: var.set('')).pack(side='right')
                status = ttk.Label(panel, wraplength=620)
                status.pack(anchor='w', pady=(0, 8))
                def aligner_status(*_, var=variable, label=status):
                    label.configure(text=companion_status(normalize_folder_path(var.get()))[1])
                variable.trace_add('write', aligner_status)
                aligner_status()
            if key == MODELS:
                status = ttk.Label(panel, wraplength=620)
                status.pack(anchor='w', pady=(0, 8))
                def model_status(*_, var=variable, label=status):
                    path = var.get().strip()
                    label.configure(text=('Optional: share the Aligner models folder (manifest.json).'
                                          if not path else 'Compatible manifest detected; individual meshes are checked when viewing.'
                                          if model_folder_valid(path) else 'No compatible manifest; previews will use Points.'))
                variable.trace_add('write', model_status)
                model_status()
        mapping = folders[NATIVE_MAPPING] = tk.StringVar(value=self.values[NATIVE_MAPPING])
        ttk.Label(panel, text=NATIVE_MAPPING).pack(anchor='w')
        row = ttk.Frame(panel)
        row.pack(fill='x', pady=(0, 4))
        ttk.Entry(row, width=60, textvariable=mapping).pack(side='left', fill='x', expand=True)

        def browse_mapping():
            current = mapping.get().strip()
            path = filedialog.askopenfilename(parent=dialog, title='Choose a private key mapping',
                                              initialdir=Path(current).parent if current else None,
                                              filetypes=[('JSON key mapping', '*.json')])
            if path:
                mapping.set(normalize_folder_path(path))

        ttk.Button(row, text='Browse.', command=browse_mapping).pack(side='right', padx=8)
        ttk.Button(row, text='Clear', command=lambda: mapping.set('')).pack(side='right')
        ttk.Label(panel, text='Optional: generated from a native save and its exact readable JSON export. '
                  'Each selected native save is checked; JSON-only workflows need no map.',
                  wraplength=620).pack(anchor='w', pady=(0, 8))
        remember_folders = tk.BooleanVar(value=self.values[REMEMBER_FOLDERS])
        remember_window = tk.BooleanVar(value=self.values[REMEMBER_WINDOW])
        ttk.Checkbutton(panel, text='Remember browsed locations', variable=remember_folders).pack(anchor='w')
        ttk.Checkbutton(panel, text='Remember window location', variable=remember_window).pack(anchor='w')

        def save():
            changes = {key: normalize_folder_path(variable.get()) for key, variable in folders.items()}
            changes.update({REMEMBER_FOLDERS: remember_folders.get(), REMEMBER_WINDOW: remember_window.get()})
            changes[PREFERENCES_POSITION] = ([dialog.winfo_x(), dialog.winfo_y()]
                                             if remember_window.get() else [])
            if self.update(changes):
                dialog.destroy()
                on_save()

        def cancel():
            if self.values[REMEMBER_WINDOW]:
                self.update({PREFERENCES_POSITION: [dialog.winfo_x(), dialog.winfo_y()]})
            dialog.destroy()
            if on_cancel is not None:
                on_cancel()

        ttk.Button(panel, text='Save', command=save).pack(side='right', pady=(12, 0))
        ttk.Button(panel, text='Cancel', command=cancel).pack(side='right', padx=8, pady=(12, 0))
        dialog.protocol('WM_DELETE_WINDOW', cancel)
        dialog.update_idletasks()
        saved = self.values[PREFERENCES_POSITION] if self.values[REMEMBER_WINDOW] else None
        x, y = preferences_location(self.root, dialog, saved)
        # A literal '+' prefix uses absolute desktop coordinates in Tk, even
        # when the following number is negative (a monitor left of or above primary).
        dialog.geometry(f'+{x}+{y}')
        dialog.deiconify()
        dialog.grab_set()
