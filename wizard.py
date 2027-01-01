"""Windows wizard for NMS Base Replicator."""
from pathlib import Path
from datetime import datetime
from copy import deepcopy
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from archive_ui import ArchiveUI
from archive import archive_candidates
from base_file_ui import gamesave_base_report, inspect_file, ownership_report, strip_folder
from base_preview import (MODELS, PreviewEntry, REPLICATE, INSPECT, ARCHIVE, RESTORE, PLACEHOLDER,
                          file_entry, folder_entries, gamesave_entries, library_entries, native_entries)
from base_files import OwnershipOptions, replace_ownership
from companion_handoff import ALIGNER, companion_status, clean_stale_snapshots, incoming_entry, launch_aligner
from duplicate_base_ui import DuplicateBaseUI
from bulk_export import (ALL, OTHER, current_player_profile, default_folder, export_bases,
                         export_record, owner_fields, classify, save_player, validate_folder_name)
from preferences import GAMESAVES, NATIVE_GAMESAVES, REMEMBER_FOLDERS, Preferences
from native_gamesave_ui import show_tools, choose_mapping, choose_native, choose_gamesave_file, run_task
from gamesave_input import load_native_input, native_candidate, check_replication_source, read_replication_inputs
from native_base_edit import write_candidate_pair
from native_gamesave import export_text, slot_label, _check_unchanged
from replicator import (OutputExistsError, ReplicationError, find_bases, get_at, load_json,
                        parse_nmsbase, replicate, serialize_json, write_outputs)


WORKFLOWS = (
    "One gamesave (JSON or native Steam)",
    "Two gamesave files (JSON or native Steam)",
    "Source .nmsbase and destination gamesave (JSON or native Steam)",
)


class Wizard:
    def __init__(self, root):
        self.root = root
        root.title("NMS Base Replicator")
        root.minsize(750, 560)
        self.body = ttk.Frame(root, padding=24)
        self.body.pack(fill="both", expand=True)
        self.mode = tk.IntVar(value=0)
        self.source = tk.StringVar()
        self.destination = tk.StringVar()
        self.last_load_directory = None
        self.browsed_paths = {}
        self.exclude_ownership = tk.BooleanVar(value=False)
        self.keep_own = tk.BooleanVar(value=False)
        self.remove_others = tk.BooleanVar(value=False)
        self.replace_other_ownership = tk.BooleanVar(value=False)
        self.preferences = Preferences(root)
        self.preview_windows = None
        self.incoming_source = None
        self.native_source = self.native_destination = None
        self.source_bytes = None
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.archive = ArchiveUI(self)
        self.duplicate_base_ui = DuplicateBaseUI(self)
        menu = tk.Menu(root)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="Preferences", command=lambda: self.preferences.show(self.archive.refresh_folders))
        menu.add_cascade(label="File", menu=file_menu)
        root.configure(menu=menu)
        self.show_workflow()

    def page(self, title, description):
        for child in self.body.winfo_children():
            child.destroy()
        ttk.Label(self.body, text=title, font=("Segoe UI", 17, "bold")).pack(anchor="w")
        ttk.Label(self.body, text=description, wraplength=630).pack(anchor="w", pady=(8, 20))

    def navigation(self, back, label=None, command=None, *, back_label="Back"):
        bar = ttk.Frame(self.body)
        bar.pack(side="bottom", fill="x", pady=(20, 0))
        if back:
            ttk.Button(bar, text=back_label, command=back).pack(side="left")
        if label:
            ttk.Button(bar, text=label, command=command).pack(side="right")

    def show_workflow(self):
        self.page("Choose a Workflow", "Select the base management operation you wish to perform.")
        workflows = (
            ("Browse and Preview Bases", self.show_explorer),
            ("Replicate a Base", self.show_replication_method),
            ("Archive, Shelve, and Restore", self.archive.open),
            ("Bulk Base Export", self.show_bulk_export),
            ("Inspect or Repair Base File", lambda: inspect_file(self)),
            ("Strip Ownership from Base Exports", lambda: strip_folder(self)),
            ("Base Ownership Report Generator", lambda: ownership_report(self)),
            ("Gamesave Base Report Generator", lambda: gamesave_base_report(self)),
            ("Duplicate Base Detection and Repair", self.duplicate_base_ui.open),
            ("Gamesave Tools", lambda: show_tools(self)),
        )
        for label, command in workflows:
            ttk.Button(self.body, text=label, command=command).pack(fill="x", ipady=5, pady=(0, 6))

    def close(self):
        if self.preview_windows is not None:
            self.preview_windows.close()
        self.preferences.close()

    def open_previews(self, entries, *, explorer=False, title='3D Base Viewer'):
        if not entries:
            messagebox.showinfo('No bases', 'No recognized bases are available to preview.', parent=self.root)
            return
        try:
            if self.preview_windows is None:
                from preview_session import PreviewWindows
                self.preview_windows = PreviewWindows(self.root, self.preferences)
            self.preview_windows.open(entries, self.preferences.folder(MODELS),
                                      self.queue_handoff if explorer else None, title,
                                      companion=self.queue_companion if all(e.kind != 'native' or e.native_input is not None for e in entries) and companion_status(
                                          self.preferences.folder(ALIGNER))[0] else None)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror('3D viewer unavailable', f'{exc}\n\nInstall the viewer dependencies or use the current portable build.',
                                 parent=self.root)

    def preview_base(self, record, source=None, title='3D Base Viewer', *, path=(), stored=None):
        if record is None:
            messagebox.showinfo('Choose a base', 'Highlight a base first.', parent=self.root)
            return
        kind = 'native' if path and source and Path(source).suffix.casefold() == '.hg' else 'gamesave' if path else 'stored' if stored is not None else 'file'
        native_input = None
        if kind == 'native':
            # Prefer the context owning the actual record, rather than an older
            # workflow that happened to load a base with equal readable fields.
            for loaded in (self.native_source, self.native_destination, self.archive.native_input,
                           self.duplicate_base_ui.native_input):
                if loaded is not None and loaded.document.source == Path(source).resolve():
                    try:
                        current = get_at(loaded.data, path)
                        if current is record:
                            native_input = loaded
                            break
                        if current == record and native_input is None:
                            native_input = loaded
                    except (KeyError, IndexError, TypeError):
                        continue
        self.open_previews([PreviewEntry(record, Path(source or 'Selected base'), kind, path, stored,
                                         archive_eligible=bool(native_input and any(b.path == path for b in archive_candidates(native_input.data))),
                                         native_input=native_input)], title=title)

    def preview_picker(self, picker, bases, save, path, title='3D Base Viewer'):
        index = picker.current()
        self.preview_base(get_at(save, bases[index].path) if index >= 0 else None, path, title,
                          path=bases[index].path if index >= 0 else ())

    def show_explorer(self):
        self.page('Browse and Preview Bases', 'Choose a source to explore. Previewing does not modify any files.')
        for text, kind in (('Single base file (.nmsbase)', 'file'), ('Folder of base files', 'folder'),
                           ('Gamesave JSON file', 'gamesave'), ('Native Steam gamesave (experimental, read-only)', 'native'),
                           ('Configured Archived Bases', 'Archived_Bases'),
                           ('Configured Shelved Bases', 'Shelved_Bases'), ('Configured Placeholder Bases', 'Placeholder_Bases')):
            ttk.Button(self.body, text=text, command=lambda k=kind: self.choose_explorer_source(k)).pack(
                fill='x', ipady=5, pady=(0, 6))
        self.navigation(self.show_workflow, back_label='Return to Workflows')

    def choose_explorer_source(self, kind):
        try:
            errors = []
            if kind == 'gamesave':
                path = filedialog.askopenfilename(parent=self.root, title='Choose a gamesave to browse',
                                                  initialdir=self.initial_gamesave_folder(),
                                                  filetypes=[('Gamesave JSON', '*.json')])
                if not path:
                    return
                entries = gamesave_entries(path)
                self.preferences.remember_gamesave(path)
            elif kind == 'native':
                path = choose_native(self)
                if not path:
                    return
                mapping = choose_mapping(self, path)
                if not mapping:
                    return
                from native_gamesave import slot_label
                self.preferences.remember_gamesave(path)

                def load_entries():
                    entries = native_entries(load_native_input(Path(path), Path(mapping)))
                    if not entries:
                        raise ValueError('No recognized bases found in the mapped native save.')
                    return entries

                def available(entries):
                    self.show_explorer()
                    self.open_previews(entries, explorer=True,
                                       title='Native Gamesave Preview - ' + slot_label(Path(path)))

                run_task(self, 'Reading native gamesave', load_entries, available, self.show_explorer)
                return
            elif kind == 'file':
                path = filedialog.askopenfilename(parent=self.root, title='Choose a base to preview',
                                                  initialdir=self.last_load_directory,
                                                  filetypes=[('Base export', '*.nmsbase')])
                if not path:
                    return
                entries = [file_entry(path)]
                self.last_load_directory = Path(path).parent
            elif kind == 'folder':
                path = filedialog.askdirectory(parent=self.root, initialdir=self.last_load_directory)
                if not path:
                    return
                entries, errors = folder_entries(path)
                self.last_load_directory = Path(path)
            else:
                entries, errors = library_entries(self.preferences.folder(kind), kind)
            if errors:
                messagebox.showwarning('Some bases could not be read', '\n'.join(errors[:10]) +
                                       (f'\n…and {len(errors)-10} more.' if len(errors) > 10 else ''), parent=self.root)
            self.open_previews(entries, explorer=True, title='Browse and Preview Bases')
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror('Could not browse bases', str(exc), parent=self.root)

    def foreground(self):
        from preview_session import activate_foreground
        if self.root.state() in ('iconic', 'withdrawn'):
            self.root.deiconify()
        self.root.lift()
        target = self.root.grab_current() or self.root
        if target is not self.root:
            target.lift()
        activate_foreground(target.winfo_id())
        target.focus_set()
        return target

    def queue_companion(self, entry, window):
        def send():
            if window.closed:
                return
            parent = self.foreground()
            try:
                folder = self.preferences.folder(ALIGNER)
                executable, status = companion_status(folder)
                if executable is None:
                    raise ReplicationError(status)
                if not messagebox.askyesno('Send Base to NMS 3D Base Aligner',
                                           f'Send "{entry.name}" to a new Aligner window?\n\n'
                                           'A temporary copy will be created. Your original and current workflow will remain unchanged.',
                                           parent=parent):
                    window.raise_()
                    return
                launch_aligner(entry, folder)
                # Starting a process is not confirmation that it loaded the base.
            except (OSError, ValueError, TypeError, RecursionError) as exc:
                messagebox.showerror('Could not send base to Aligner', str(exc), parent=parent)
                window.raise_()
        self.root.after_idle(send)

    def receive_companion(self, path):
        self.foreground()
        try:
            entry = incoming_entry(path)
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            messagebox.showerror('Invalid incoming base', str(exc), parent=self.root)
            self.show_workflow()
            return
        self.incoming_source = entry.source
        self.page('Base received from NMS 3D Base Aligner',
                  f'{entry.name}\n{entry.source}\nChoose a compatible workflow. Nothing has been imported or modified.')
        def choose(action):
            if not self.send_to_workflow(entry, action):
                messagebox.showinfo('Workflow not started', 'No workflow was started. Choose a workflow or return to Workflows.',
                                    parent=self.root)
        for action in entry.actions:
            ttk.Button(self.body, text=action, command=lambda a=action: choose(a)).pack(fill='x', ipady=5, pady=4)
        ttk.Button(self.body, text='Preview Base', command=lambda: self.open_previews([entry])).pack(fill='x', ipady=5, pady=4)
        self.navigation(self.show_workflow, back_label='Cancel / Return to Workflows')

    def queue_handoff(self, entry, action, window):
        def send():
            # Restore and activate the main app before any owned file or confirmation dialog opens.
            self.foreground()
            if not self.send_to_workflow(entry, action):
                try:
                    window.raise_()
                except RuntimeError:
                    pass  # The explorer may have closed during the destination dialog.
        self.root.after_idle(send)

    def send_to_workflow(self, entry, action):
        if action not in entry.actions:
            return
        modal = self.root.grab_current()
        if modal is not None:
            messagebox.showinfo('Finish current dialog', 'Close the current workflow dialog before sending a base.',
                                parent=modal)
            return
        self.root.lift()
        if self.body.winfo_children()[0].cget('text') not in ('Choose a Workflow', 'Browse and Preview Bases',
                                                               'Base received from NMS 3D Base Aligner'):
            if not messagebox.askyesno('Change workflow?', 'Leave the current workflow and use this base instead?',
                                        parent=self.root):
                return
        try:
            if action == INSPECT:
                entry.recheck()
                inspect_file(self, entry.source)
                return True
            if action == ARCHIVE:
                native = entry.recheck_native() if entry.kind == 'native' else None
                source_data = native.data if native else entry.recheck()
                bases = archive_candidates(source_data)
                index = next((i for i,b in enumerate(bases) if b.path == entry.path), None)
                if index is None:
                    raise ReplicationError('This base is not eligible for archive or shelving.')
                self.archive.start_loaded(entry.source, source_data, bases, {index}, native_input=native)
                return True
            gamesave_source = entry.kind in ('gamesave', 'native')
            same_choice = False
            if action == REPLICATE and gamesave_source:
                same_choice = messagebox.askyesnocancel('Choose destination gamesave',
                    f'Use the same gamesave as the destination?\n\n{entry.source}\n\n'
                    'Yes: use this gamesave.\nNo: browse for a different gamesave.\nCancel: return to the viewer.', parent=self.root)
                if same_choice is None:
                    return
            chosen = str(entry.source) if same_choice else choose_gamesave_file(
                self, 'Choose destination gamesave' if action == REPLICATE else 'Choose destination gamesave JSON',
                native=None if action == REPLICATE else False)
            if not chosen:
                return
            destination = Path(chosen).resolve()
            if action == REPLICATE:
                if destination.suffix.casefold() not in ('.json', '.hg'):
                    raise ReplicationError('Choose a gamesave JSON or native Steam copy.')
                same = gamesave_source and destination.samefile(entry.source)
                mode = 0 if same else 1 if gamesave_source else 2
                src_map = entry.native_input.mapping_path if entry.kind == 'native' else None
                dest_map = None
                if src_map or destination.suffix.casefold() == '.hg':
                    if not self.confirm_native_copies():
                        return
                    if destination.suffix.casefold() == '.hg':
                        dest_map = src_map if same else choose_mapping(self, destination)
                        if not dest_map:
                            return
                try:
                    self.root.configure(cursor='watch')
                    self.root.update_idletasks()
                    loaded = read_replication_inputs(mode, destination, entry.source, dest_map, src_map)
                    native_dest, native_src, dest_data, source_data, raw = loaded
                    entry.validate_loaded(source_data, native_src)
                except (OSError, ValueError, TypeError) as exc:
                    if entry.kind == 'native':
                        raise ReplicationError(f'{exc}\n\nReopen the native explorer and validate a compatible key mapping before retrying.') from exc
                    raise
                finally:
                    self.root.configure(cursor='')
                source_bases = find_bases(source_data) if gamesave_source else []
                dest_bases = find_bases(dest_data)
                source_index = next((i for i,b in enumerate(source_bases) if b.path == entry.path), None)
                if not dest_bases or (gamesave_source and source_index is None) or (same and len(dest_bases) < 2):
                    raise ReplicationError('The selected source or a distinct destination base is not available.')
                self.native_destination, self.native_source, self.source_bytes = native_dest, native_src, raw
                self.mode.set(mode)
                self.source_path, self.destination_path = entry.source, destination
                self.source.set(str(entry.source))
                self.destination.set(str(destination))
                self.source_data, self.destination_save = source_data, dest_data
                self.source_bases, self.destination_bases = source_bases, dest_bases
                self.source_record = entry.record
                self.remember_loaded_path(self.destination, destination)
                self.show_bases()
                if source_index is not None:
                    self.source_picker.current(source_index)
                    self.source_picker.event_generate('<<ComboboxSelected>>')
            else:
                entry.recheck()
                if destination.suffix.casefold() != '.json':
                    raise ReplicationError('Choose a gamesave .json export.')
                dest_data = load_json(destination)
                if action == RESTORE:
                    self.archive.start_loaded(destination, dest_data, archive_candidates(dest_data), restore=entry.stored)
                elif action == PLACEHOLDER:
                    candidates = archive_candidates(dest_data)
                    if not candidates:
                        raise ReplicationError('No eligible planetary bases are available to shelve in that gamesave.')
                    self.archive.start_loaded(destination, dest_data, candidates, placeholder=entry)
            return True
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror('Could not send base to workflow', str(exc), parent=self.root)

    def show_replication_method(self):
        self.page("1 of 4  |  Choose replication method",
                  "Copy the construction from one base into an existing destination base.")
        for index, label in enumerate(WORKFLOWS):
            ttk.Radiobutton(self.body, text=label, variable=self.mode, value=index).pack(
                anchor="w", pady=5)
        self.navigation(self.show_workflow, "Next", self.show_files)

    def ownership_controls(self, *, show_replacement=False):
        panel = ttk.Frame(self.body)
        panel.pack(fill="x", pady=(8, 0))
        keep = ttk.Checkbutton(panel, text="Keep my ownership information in my exported bases",
                               variable=self.keep_own)
        others = ttk.Checkbutton(panel, text="Remove other players’ ownership information",
                                 variable=self.remove_others)

        def update():
            replacing = show_replacement and self.replace_other_ownership.get()
            state = "!disabled" if self.exclude_ownership.get() and not replacing else "disabled"
            keep.state([state])
            others.state([state])

        exclude = ttk.Checkbutton(panel, text="Exclude Bases Ownership Information from Export",
                                  variable=self.exclude_ownership, command=update)
        exclude.pack(anchor="w")
        for button in (keep, others):
            button.pack(anchor="w", padx=(20, 0))
        if show_replacement:
            self.replace_ownership_button = ttk.Checkbutton(
                panel, text="Replace other players’ ownership information with my ownership information",
                variable=self.replace_other_ownership, command=update)
            self.replace_ownership_button.pack(anchor="w", pady=(3, 0))
            original_update = update

            def update_with_exclusion_state():
                original_update()
                if self.replace_other_ownership.get():
                    exclude.state(["disabled"])
                else:
                    exclude.state(["!disabled"])

            def choose_replacement():
                if self.replace_other_ownership.get():
                    self.exclude_ownership.set(False)
                update_with_exclusion_state()

            def choose_exclusion():
                if self.exclude_ownership.get():
                    self.replace_other_ownership.set(False)
                update_with_exclusion_state()

            self.replace_ownership_button.configure(command=choose_replacement)
            exclude.configure(command=choose_exclusion)
            update_with_exclusion_state()
        else:
            update()

    def ownership_options(self):
        return OwnershipOptions(self.exclude_ownership.get(), self.keep_own.get(), self.remove_others.get())

    @staticmethod
    def owner_display(record):
        owner = record.get("Owner") if isinstance(record, dict) else None
        if not isinstance(owner, dict):
            return "No Owner block is present."
        return "\n".join(f"{key}: {value}" for key, value in owner.items()) or "Owner block is empty."

    @staticmethod
    def ownership_metadata_display(profile):
        if not profile:
            return "The current player could not be identified reliably from local base records."
        lines = []
        owner = profile.get("Owner", {})
        lines.append("Owner:")
        lines.extend(f"  {key}: {value}" for key, value in owner.items())
        for key in ("LastEditedById", "LastEditedByUsername", "PlatformToken"):
            if key in profile:
                lines.append(f"{key}: {profile[key]}")
        return "\n".join(lines)

    @staticmethod
    def _set_text(widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def folder_buttons(self, paths):
        folders = tuple(dict.fromkeys(paths))
        for folder in folders:
            label = "Open destination folder in File Explorer"
            if len(folders) > 1:
                label += f" ({folder.name})"
            ttk.Button(self.body, text=label, command=lambda path=folder: self.open_folder(path)).pack(
                anchor="w", pady=(5, 0))

    def open_folder(self, folder):
        try:
            os.startfile(str(folder.resolve()))
        except (OSError, AttributeError) as exc:
            messagebox.showerror("Could not open destination folder", str(exc), parent=self.root)

    def initial_gamesave_folder(self, *, native=False):
        folder = self.preferences.folder(NATIVE_GAMESAVES if native else GAMESAVES)
        return folder if folder and Path(folder).is_dir() else None

    def file_row(self, label, variable, extension, *, gamesave=False):
        ttk.Label(self.body, text=label).pack(anchor="w", pady=(8, 3))
        row = ttk.Frame(self.body)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True)

        def browse(native=False):
            if gamesave:
                path = choose_gamesave_file(self, f'Choose {label.lower()}', native=native)
            else:
                initial = self.initial_gamesave_folder() if extension == ".json" else self.last_load_directory
                path = filedialog.askopenfilename(parent=self.root, filetypes=[(label, f"*{extension}")],
                                                   initialdir=initial)
            if path:
                variable.set(path)
                self.last_load_directory = Path(path).parent
                self.browsed_paths[str(variable)] = Path(path).resolve()
                if extension == ".json" and not gamesave:
                    self.preferences.remember_gamesave(path)

        if gamesave:
            ttk.Button(row, text='Browse Native…', command=lambda: browse(True)).pack(side='right', padx=(8, 0))
            ttk.Button(row, text='Browse JSON…', command=browse).pack(side='right', padx=(8, 0))
        else:
            ttk.Button(row, text="Browse…", command=browse).pack(side="right", padx=(8, 0))

    def remember_loaded_path(self, variable, path):
        if path == self.incoming_source:
            return
        if self.browsed_paths.get(str(variable)) != path:
            self.last_load_directory = path.parent
            self.browsed_paths[str(variable)] = path
            self.preferences.remember_gamesave(path)

    def show_bulk_export(self):
        self.page("Bulk Base Export", "Choose a readable JSON export or native Steam gamesave copy.")
        self.file_row("Gamesave", self.destination, ".json", gamesave=True)
        self.bulk_export_buttons(self.load_bulk_export)
        ttk.Button(self.body, text="Back", command=self.show_workflow).pack(side="bottom", anchor="w")

    def bulk_export_buttons(self, command):
        self.ownership_controls()
        row = ttk.Frame(self.body)
        row.pack(fill="x", pady=(12, 0))
        for mode, label in ((ALL, "Export All Bases as .nmsbase"),
                            (OTHER, "Export Other Players' Bases as .nmsbase")):
            ttk.Button(row, text=label, command=lambda mode=mode: command(mode)).pack(side="left", padx=(0, 8))

    def load_bulk_export(self, mode):
        try:
            source = Path(self.destination.get().strip()).resolve()
            if source.suffix.casefold() == '.hg':
                mapping = choose_mapping(self, source)
                if not mapping:
                    return
                self.remember_loaded_path(self.destination, source)
                run_task(self, 'Reading native gamesave', lambda: load_native_input(source, Path(mapping)),
                         lambda loaded: self.run_bulk_export(loaded.data, source, mode, self.show_bulk_export),
                         self.show_bulk_export)
                return
            if source.suffix.casefold() != ".json":
                raise ReplicationError("Choose a gamesave .json export or native Steam copy.")
            save = load_json(source)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not load gamesave", str(exc), parent=self.root)
            return
        self.remember_loaded_path(self.destination, source)
        self.run_bulk_export(save, source, mode, self.show_bulk_export)

    def run_bulk_export(self, save, source, mode, back):
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        remembered = self.preferences.values[REMEMBER_FOLDERS]
        preset = self.initial_gamesave_folder()
        initial = next(path for path in (self.last_load_directory if remembered else None,
                                        Path(preset) if preset else None, source.parent,
                                        Path.home() / "Documents", Path.home(), Path.cwd())
                       if path is not None and path.is_dir())
        parent = filedialog.askdirectory(parent=self.root, initialdir=str(initial), mustexist=True,
                                         title="Choose a parent folder for the base exports")
        if not parent:
            return
        name = None
        if mode == ALL:
            name = default_folder(ALL, timestamp)
            while True:
                name = simpledialog.askstring("Export folder name", f"Create a folder under {parent}",
                                              initialvalue=name, parent=self.root)
                if name is None:
                    return
                try:
                    validate_folder_name(name)
                except ReplicationError as exc:
                    messagebox.showerror("Invalid folder name", str(exc), parent=self.root)
                else:
                    break
        self.page("Exporting bases", "Preparing the base list…")
        progress = ttk.Label(self.body)
        progress.pack(anchor="w")

        def update(index, total):
            progress.configure(text=f"Processing base {index} of {total}")
            self.root.update_idletasks()

        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            result = export_bases(save, source, Path(parent), mode, timestamp, name, update,
                                  self.ownership_options())
        finally:
            self.root.configure(cursor="")
        counts = result.counts
        self.page("Bulk export finished", f"Considered {len(result.rows)}  |  Exported {counts['Exported']}  |  "
                  f"Skipped {counts['Skipped']}  |  Failed {counts['Failed']}")
        lines = [str(folder) for folder in result.folders.values()]
        lines.extend(f"Manifest: {path}" for path in result.manifests)
        lines.extend(f"Manifest could not be written: {error}" for error in result.manifest_errors)
        lines.extend(dict.fromkeys(row.detail for row in result.rows
                                   if row.status == "Failed" and row.category not in result.folders))
        if not result.folders:
            lines.append("No export folders were created.")
        ttk.Label(self.body, text="\n".join(lines), wraplength=630, justify="left").pack(anchor="w")
        self.folder_buttons(list(result.folders.values()) or [Path(parent)])
        self.navigation(back, "Return to Workflows", self.restart)

    def show_files(self):
        self.page("2 of 4  |  Choose input files", WORKFLOWS[self.mode.get()])
        mode = self.mode.get()
        if mode:
            label = "Source base export" if mode == 2 else "Source gamesave"
            self.file_row(label, self.source, ".nmsbase" if mode == 2 else ".json", gamesave=mode != 2)
        self.file_row("Destination gamesave" if mode else "Gamesave",
                      self.destination, ".json", gamesave=True)
        self.navigation(self.show_replication_method, "Load bases", self.load_inputs)

    def load_inputs(self):
        try:
            mode = self.mode.get()
            self.destination_path = Path(self.destination.get().strip()).resolve()
            self.source_path = Path(self.source.get().strip()).resolve() if mode else self.destination_path
            expected = ('.nmsbase',) if mode == 2 else ('.json', '.hg')
            if self.destination_path.suffix.lower() not in ('.json', '.hg') or self.source_path.suffix.lower() not in expected:
                raise ReplicationError('Choose a JSON or native Steam gamesave and a compatible source file.')
            if mode == 1 and self.source_path.samefile(self.destination_path):
                raise ReplicationError('Choose two separate files or use the one-gamesave workflow.')
            self.native_source = self.native_destination = None
            self.source_bytes = None
            dest_native = self.destination_path.suffix.casefold() == '.hg'
            src_native = self.source_path.suffix.casefold() == '.hg'
            if not (dest_native or src_native):
                self.destination_save = load_json(self.destination_path)
                self.source_data = load_json(self.source_path) if mode else self.destination_save
                self.finish_loaded_inputs(mode)
                return
            if not self.confirm_native_copies():
                return
            dest_map = choose_mapping(self, self.destination_path) if dest_native else None
            if dest_native and not dest_map:
                return
            src_map = choose_mapping(self, self.source_path) if src_native and mode else dest_map if src_native else None
            if src_native and not src_map:
                return
            destination_path, source_path = self.destination_path, self.source_path

            def read():
                return read_replication_inputs(mode, destination_path, source_path, dest_map, src_map)

            def complete(result):
                self.native_destination, self.native_source, self.destination_save, self.source_data, self.source_bytes = result
                self.finish_loaded_inputs(mode)

            run_task(self, 'Reading selected gamesaves', read, complete, self.show_files)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Could not load inputs', str(exc), parent=self.root)

    def confirm_native_copies(self):
        return messagebox.askyesno('Use disposable native copies?',
            'Use only disposable Steam save copies, never live saves. Native output requires a matching metadata pair and will be created only in a new folder. Continue?', parent=self.root)

    def finish_loaded_inputs(self, mode):
        self.destination_bases = find_bases(self.destination_save)
        self.source_bases = [] if mode == 2 else (find_bases(self.source_data) if mode else self.destination_bases)
        if not self.destination_bases or (mode != 2 and not self.source_bases):
            raise ReplicationError('No recognized bases were found in one of the gamesaves.')
        if not mode and len(self.destination_bases) < 2:
            raise ReplicationError('The gamesave must contain two distinct bases.')
        if mode == 2:
            self.source_record = parse_nmsbase(self.source_data)
        if mode:
            self.remember_loaded_path(self.source, self.source_path)
        self.remember_loaded_path(self.destination, self.destination_path)
        self.show_bases()

    def base_picker(self, label, bases, preview=None):
        ttk.Label(self.body, text=label).pack(anchor="w", pady=(8, 3))
        choices = [f"{index}. {base.name}  |  {base.count} objects  |  {base.address}"
                   for index, base in enumerate(bases, 1)]
        row = ttk.Frame(self.body)
        row.pack(fill="x")
        picker = ttk.Combobox(row, values=choices, state="readonly")
        picker.pack(side='left', fill="x", expand=True)
        if preview:
            button = ttk.Button(row, text='Preview Base', command=lambda: preview(picker))
            button.pack(side='right', padx=(8,0))
            button.state(['disabled'])
            picker.bind('<<ComboboxSelected>>', lambda _: button.state(['!disabled']), add='+')
        return picker

    def base_info_box(self, parent, title):
        frame = ttk.LabelFrame(parent, text=title, padding=6)
        text = tk.Text(frame, height=5, wrap="word", state="disabled", font=("Segoe UI", 9))
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        return frame, text

    def show_bases(self):
        self.page("3 of 4  |  Choose bases", "Select the construction to copy and the base to replace.")
        if self.mode.get() == 2:
            name = self.source_record.get("Name") or self.source_path.stem
            ttk.Label(self.body, text=f"Source  •  {name}").pack(anchor="w")
            ttk.Button(self.body, text='Preview Base', command=lambda: self.preview_base(
                self.source_record, self.source_path, 'Source Base Preview')).pack(anchor='w')
        else:
            self.source_picker = self.base_picker("Source base", self.source_bases, lambda picker:
                self.preview_picker(picker, self.source_bases, self.source_data, self.source_path, 'Source Base Preview'))
        self.target_picker = self.base_picker("Destination base", self.destination_bases, lambda picker:
            self.preview_picker(picker, self.destination_bases, self.destination_save, self.destination_path, 'Destination Base Preview'))

        info = ttk.Frame(self.body)
        info.pack(fill="x", pady=(9, 0))
        info.columnconfigure(0, weight=1)
        info.columnconfigure(1, weight=1)
        source_frame, self.source_owner_text = self.base_info_box(info, "Source Base Info")
        target_frame, self.target_owner_text = self.base_info_box(info, "Destination Base Info")
        source_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        target_frame.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        def update_source_info(*_):
            if self.mode.get() == 2:
                record = self.source_record
            else:
                index = self.source_picker.current()
                record = get_at(self.source_data, self.source_bases[index].path) if index >= 0 else None
            value = self.owner_display(record) if record else "Choose a source base to view its Owner block."
            self._set_text(self.source_owner_text, value)

        def update_target_info(*_):
            index = self.target_picker.current()
            record = get_at(self.destination_save, self.destination_bases[index].path) if index >= 0 else None
            value = self.owner_display(record) if record else "Choose a destination base to view its Owner block."
            self._set_text(self.target_owner_text, value)

        if self.mode.get() != 2:
            self.source_picker.bind("<<ComboboxSelected>>", update_source_info, add='+')
        self.target_picker.bind("<<ComboboxSelected>>", update_target_info, add='+')
        update_source_info()
        update_target_info()
        self.bulk_export_buttons(lambda mode: self.run_bulk_export(
            self.destination_save, self.destination_path, mode, self.show_bases))
        self.navigation(self.show_files, "Review", self.review)

    def review(self):
        destination_index = self.target_picker.current()
        if destination_index < 0:
            messagebox.showerror("Select a base", "Choose a destination base.", parent=self.root)
            return
        self.target = self.destination_bases[destination_index]
        if self.mode.get() != 2:
            source_index = self.source_picker.current()
            if source_index < 0 or (self.mode.get() == 0 and source_index == destination_index):
                messagebox.showerror("Select a base", "Choose a distinct source base.", parent=self.root)
                return
            source_info = self.source_bases[source_index]
            self.source_record = get_at(self.source_data, source_info.path)
        source_record_path = source_info.path if self.mode.get() != 2 else ()
        self.source_record_path = source_record_path
        source_name = self.source_record.get("Name") or self.source_path.stem
        count = len(self.source_record["Objects"])
        self.page("4 of 4  |  Review and export",
                  "The full gamesave preserves the destination location and metadata. Ownership options affect "
                  "the companion .nmsbase only. Original files stay intact.")
        summary = (f"Source: {source_name} ({count} objects)\n"
                   f"Destination: {self.target.name} ({self.target.count} objects to replace)\n"
                   f"Destination address: {self.target.address}\n\n" +
                   ("Choose readable JSON or a new native pair folder, plus a replacement base export." if getattr(self, "native_destination", None) else "Two new files will be created: a full gamesave and a replacement base export."))
        ttk.Label(self.body, text=summary, wraplength=630, justify="left").pack(anchor="w")
        previews = ttk.Frame(self.body)
        previews.pack(fill='x')
        ttk.Button(previews, text='Preview Source Base', command=lambda: self.preview_base(
            self.source_record, self.source_path, 'Source Base Preview',
            path=source_record_path)).pack(side='left')
        ttk.Button(previews, text='Preview Destination Base', command=lambda: self.preview_base(
            self.target_record(), self.destination_path, 'Destination Base Preview', path=self.target.path)).pack(side='left', padx=8)
        self.player_profile = current_player_profile(self.destination_save)
        self.player_ids = save_player(self.destination_save)
        if not self.player_profile:
            self.replace_other_ownership.set(False)
        player_frame, self.player_owner_text = self.base_info_box(self.body, "Current Player Info")
        player_frame.pack(fill="x", pady=(8, 0))
        self._set_text(self.player_owner_text, self.ownership_metadata_display(self.player_profile))

        self.ownership_controls(show_replacement=True)
        if not self.player_profile:
            self.replace_ownership_button.state(["disabled"])
            self.replace_ownership_button.configure(
                text="Replace other players’ ownership information with my ownership information "
                     "(unavailable: current player could not be identified)")
        self.navigation(self.show_bases, "Choose output and export", self.export)

    def target_record(self):
        return get_at(self.destination_save, self.target.path)

    def export(self):
        if getattr(self, "native_destination", None):
            self.export_native_destination()
            return
        previous = None
        while True:
            previous = self.try_export(previous)
            if previous is None:
                return

    def try_export(self, previous):
        start = {'initialdir': str(previous.parent) if previous else self.initial_gamesave_folder()}
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Name the new gamesave and base export",
            defaultextension=".json", filetypes=[("Gamesave JSON", "*.json")],
            initialfile=previous.name if previous else "replicated-base.json",
            confirmoverwrite=False, **start)
        if not path:
            return
        json_path = Path(path)
        if json_path.suffix.lower() != ".json":
            messagebox.showerror("Choose a JSON filename", "Use a .json extension.", parent=self.root)
            return
        base_path = json_path.with_suffix(".nmsbase")
        try:
            self.root.configure(cursor="watch")
            self.root.update_idletasks()
            if getattr(self, "native_source", None):
                self.native_source.recheck()
            save, base, _ = replicate(self.destination_save, self.target.path, self.source_record)
            options = self.ownership_options()
            player_ids = getattr(self, "player_ids", save_player(self.destination_save))
            player_profile = getattr(self, "player_profile", current_player_profile(self.destination_save))
            base_ownership, _ = classify(base, owner_fields(base), player_ids)
            if options.enabled:
                base = export_record(base, player_ids, options)
            replacement = getattr(self, "replace_other_ownership", None)
            if replacement is not None and replacement.get() and base_ownership == OTHER:
                base = replace_ownership(base, player_profile)
            write_outputs({json_path: serialize_json(save), base_path: serialize_json(base)})
        except OutputExistsError as exc:
            self.root.configure(cursor="")
            kind = "companion base export" if exc.path == base_path else "gamesave JSON"
            retry = messagebox.askretrycancel(
                "Export name already in use",
                f"The {kind} already exists at:\n{exc.path}\n\n"
                "Each export creates both a .json and a matching .nmsbase file. "
                "Choose another name, or move the existing file and retry the same name.",
                parent=self.root)
            return json_path if retry else None
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror("Export failed", str(exc), parent=self.root)
            return
        finally:
            self.root.configure(cursor="")
        self.page("Export complete", "Your replicated gamesave and replacement base are ready.")
        self.preferences.remember(GAMESAVES, json_path.parent)
        ttk.Label(self.body, text=f"{json_path}\n{base_path}", wraplength=630).pack(anchor="w")
        self.folder_buttons([json_path.parent])
        self.navigation(None, "Return to Workflows", self.restart)

    def companion_base_bytes(self):
        base = deepcopy(self.target_record())
        base['Objects'] = deepcopy(self.source_record['Objects'])
        options = self.ownership_options()
        player_ids = self.player_ids
        profile = self.player_profile
        base_ownership, _ = classify(base, owner_fields(base), player_ids)
        if options.enabled:
            base = export_record(base, player_ids, options)
        if self.replace_other_ownership.get() and base_ownership == OTHER:
            base = replace_ownership(base, profile)
        return serialize_json(base)

    def export_native_destination(self):
        choice = messagebox.askyesnocancel('Choose output format',
                                           'Yes: create a new native save pair and companion base export in a new folder.\nNo: create readable JSON and companion base export.\nCancel: return to choose bases.', parent=self.root)
        if choice is None:
            return
        destination, source = self.native_destination, self.native_source
        source_path, source_record_path, source_bytes = self.source_path, self.source_record_path, self.source_bytes
        target_path = self.target.path
        if choice:
            parent = filedialog.askdirectory(parent=self.root, title='Choose parent folder for new native pair',
                                             initialdir=str(self.destination_path.parent), mustexist=True)
            if not parent:
                return
            name = simpledialog.askstring('New native pair folder', 'New folder name (must not exist):',
                                          initialvalue=f'{self.destination_path.stem}-replicated', parent=self.root)
            if not name:
                return
            try:
                validate_folder_name(name)
            except ValueError as exc:
                messagebox.showerror('Invalid folder name', str(exc), parent=self.root)
                return
            output = Path(parent)/name
            if output.exists() or output.is_symlink():
                messagebox.showerror('Folder already exists', 'Choose a new folder; native files will never be overwritten.', parent=self.root)
                return
            if not messagebox.askyesno('Create native pair?', f'{slot_label(self.destination_path)}\n{self.target.name}\n\nCreate a new pair in:\n{output}\n\nNever replace an active save with unverified output.', parent=self.root):
                return
        else:
            chosen = filedialog.asksaveasfilename(parent=self.root, title='Name new readable JSON and base export',
                                                   initialdir=str(self.destination_path.parent), initialfile='replicated-base.json',
                                                   defaultextension='.json', filetypes=[('Gamesave JSON', '*.json')], confirmoverwrite=False)
            if not chosen:
                return
            output = Path(chosen)
            if output.suffix.casefold() != '.json':
                messagebox.showerror('Choose a JSON filename', 'Use a .json extension.', parent=self.root)
                return
        companion = self.companion_base_bytes()

        def check_source():
            check_replication_source(source_path, source, source_bytes)

        def write():
            candidate = native_candidate(destination, target_path, source_path, source_record_path,
                                         native_source=source, source_bytes=source_bytes)
            if choice:
                write_candidate_pair(destination.document, candidate, output, base_export=companion, check_source=check_source)
            else:
                check_source()
                _check_unchanged(destination.document)
                write_outputs({output: export_text(candidate.payload, destination.mapping).encode('utf-8'),
                               output.with_suffix('.nmsbase'): companion})
            return output

        def complete(path):
            self.page('Export complete', 'Verified construction replication. All original files remain unchanged.')
            ttk.Label(self.body, text=str(path), wraplength=630).pack(anchor='w')
            self.folder_buttons([path if choice else path.parent])
            self.navigation(None, 'Return to Workflows', self.restart)

        run_task(self, 'Replicating and validating gamesave', write, complete, self.show_bases, cancellable=False)

    def restart(self):
        self.source_data = self.destination_save = self.source_record = None
        self.native_source = self.native_destination = self.source_bytes = None
        self.show_workflow()


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == '--preview-child':
        from preview_window import main as preview_main
        sys.exit(preview_main(*sys.argv[2:]))
    import argparse
    parser = argparse.ArgumentParser(description='NMS Base Replicator desktop GUI')
    parser.add_argument('--source-base', help='Absolute path to an adjusted .nmsbase file')
    args = parser.parse_args()
    clean_stale_snapshots()
    root = tk.Tk()
    wizard = Wizard(root)
    if args.source_base is not None:
        root.after(100, lambda: wizard.receive_companion(args.source_base))
    root.mainloop()
