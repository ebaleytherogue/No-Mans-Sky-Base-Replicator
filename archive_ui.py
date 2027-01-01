"""Archive, Shelve, and Restore workflow for the Windows wizard."""
from fnmatch import fnmatchcase
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from archive import (EXPORTED_BASES, RestoreResult, archive_candidates, discover_templates,
                     template_from_base,
                     original_destination, restore_base, scan_catalog, store_bases, timestamped_json)
from base_file_ui import type_editor
from preferences import GAMESAVES
from replicator import ReplicationError, get_at, load_json


class ArchiveUI:
    def __init__(self, wizard):
        self.wizard = wizard
        self.root = wizard.root
        self.body = wizard.body
        self.folders = {name: tk.StringVar() for name in
                        ('Archived_Bases', 'Shelved_Bases', 'Placeholder_Bases')}
        self.handoff_placeholder = None
        self.native_input = None
        self.refresh_folders()

    def refresh_folders(self):
        for name, variable in self.folders.items():
            variable.set(self.wizard.preferences.folder(name))

    def open(self):
        self.wizard.page('Archive, Shelve, and Restore', 'Choose a JSON export or native Steam copy. Modified saves are exported as readable JSON.')
        self.wizard.file_row('Gamesave', self.wizard.destination, '.json', gamesave=True)
        for name, variable in self.folders.items():
            ttk.Label(self.body, text=name.replace('_', ' ')).pack(anchor='w', pady=(8, 3))
            row = ttk.Frame(self.body)
            row.pack(fill='x')
            ttk.Entry(row, textvariable=variable, state='readonly').pack(side='left', expand=True, fill='x')
            ttk.Button(row, text='Change…', command=lambda name=name: self.choose_folder(name)).pack(
                side='right', padx=(8, 0))
        bar = ttk.Frame(self.body)
        bar.pack(side='bottom', fill='x', pady=(20, 0))
        ttk.Button(bar, text='Back', command=self.wizard.show_workflow).pack(side='left')
        ttk.Button(bar, text='Restore', command=lambda: self.load(True)).pack(side='right')
        ttk.Button(bar, text='Archive or Shelve', command=lambda: self.load(False)).pack(side='right', padx=8)

    def choose_folder(self, name):
        title = f'Choose a folder for {name}' if name == 'Placeholder_Bases' else f'Choose a parent folder for {name}'
        path = filedialog.askdirectory(parent=self.root, title=title, initialdir=self.folder(name))
        if not path:
            return
        folder = Path(path)
        if name != 'Placeholder_Bases' and folder.name.casefold() != name.casefold():
            folder /= name
        self.folders[name].set(str(folder))
        self.wizard.preferences.remember(name, folder)

    def load(self, restoring):
        try:
            path = Path(self.wizard.destination.get().strip()).resolve()
            self.native_input = None
            if path.suffix.casefold() == '.hg':
                from native_gamesave_ui import choose_mapping, run_task
                from gamesave_input import load_native_input
                mapping = choose_mapping(self.wizard, path)
                if not mapping:
                    return
                def complete(loaded):
                    self.native_input = loaded
                    self.finish_load(path, loaded.data, restoring)
                run_task(self.wizard, 'Reading native gamesave for archive/restore',
                         lambda: load_native_input(path, Path(mapping)), complete, self.open)
                return
            if path.suffix.casefold() != '.json':
                raise ReplicationError('Choose a gamesave .json export or native Steam copy.')
            self.finish_load(path, load_json(path), restoring)
        except (OSError, ValueError) as exc:
            self.error(exc)

    def finish_load(self, path, save, restoring):
        self.save = save
        self.wizard.remember_loaded_path(self.wizard.destination, path)
        self.source = path
        self.bases = archive_candidates(self.save)
        self.selected = set()
        self.handoff_placeholder = None
        if restoring:
            self.catalog()
        else:
            self.select_bases()

    def start_loaded(self, path, save, bases, selected=None, restore=None, placeholder=None, native_input=None):
        """Use the already-revalidated explorer selection, without a second file picker."""
        self.wizard.destination.set(str(path))
        self.wizard.remember_loaded_path(self.wizard.destination, path)
        self.native_input = native_input
        self.source, self.save, self.bases = path, save, bases
        self.selected = set(selected or ())
        self.handoff_placeholder = placeholder
        if restore is not None:
            self.restore_options(restore)
        else:
            self.select_bases()

    def table(self, columns):
        row = ttk.Frame(self.body)
        row.pack(fill='both', expand=True)
        tree = ttk.Treeview(row, columns=[label for label, _ in columns],
                            show='headings', selectmode='browse', height=9)
        for label, width in columns:
            tree.heading(label, text=label)
            tree.column(label, width=width, minwidth=width, stretch=label == 'Base')
        scroll = ttk.Scrollbar(row, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        tree.pack(side='left', expand=True, fill='both')
        return tree

    def filter_row(self, pattern):
        row = ttk.Frame(self.body)
        row.pack(fill='x', pady=(0, 8))
        ttk.Label(row, text='Filter (* and ?)').pack(side='left')
        ttk.Entry(row, textvariable=pattern).pack(side='left', fill='x', expand=True, padx=8)
        ttk.Button(row, text='Clear Filter', command=lambda: pattern.set('')).pack(side='right')

    @staticmethod
    def matches(pattern, value):
        return fnmatchcase(value.casefold(), pattern.strip().casefold() or '*')

    def select_bases(self):
        self.wizard.page('Choose bases to archive or shelve', 'Check bases individually or select the filtered matches.' +
                         (' Native input is read-only; modified saves are exported as new readable JSON.' if self.native_input else ''))
        pattern = tk.StringVar()
        self.filter_row(pattern)
        tree = self.table([('Select', 60), ('Base', 230), ('Objects', 65), ('Address', 130)])
        summary = ttk.Label(self.body)
        summary.pack(anchor='w', pady=(8, 0))

        def visible():
            return [index for index, base in enumerate(self.bases) if self.matches(pattern.get(), base.name)]

        def update(*_):
            rows = visible()
            focus = tree.focus()
            tree.delete(*tree.get_children())
            for index in rows:
                base = self.bases[index]
                mark = '☑' if index in self.selected else '☐'
                tree.insert('', 'end', iid=str(index), values=(mark, base.name, base.count, base.address))
            if focus and tree.exists(focus):
                tree.focus(focus)
                tree.selection_set(focus)
            shown = len(self.selected.intersection(rows))
            summary.configure(text=f'{len(self.selected)} selected ({shown} visible, '
                                   f'{len(self.selected) - shown} hidden by filter)')

        def toggle(item):
            if item:
                tree.focus(item)
                self.selected.symmetric_difference_update({int(item)})
                update()
            return 'break'

        def click(event):
            if tree.identify_column(event.x) == '#1':
                item = tree.identify_row(event.y)
                if item:
                    tree.focus_set()
                    return toggle(item)
            return None

        def select_matches():
            self.selected.update(visible())
            update()

        def clear():
            self.selected.clear()
            update()

        tree.bind('<Button-1>', click)
        tree.bind('<space>', lambda _: toggle(tree.focus()))
        buttons = ttk.Frame(self.body)
        buttons.pack(fill='x', pady=(8, 0))
        ttk.Button(buttons, text='Select Matches', command=select_matches).pack(side='left')
        ttk.Button(buttons, text='Clear Current Selections', command=clear).pack(side='left', padx=8)
        def preview():
            row = tree.selection()
            if row:
                self.wizard.preview_base(get_at(self.save, self.bases[int(row[0])].path), self.source,
                                         path=self.bases[int(row[0])].path)
            else:
                self.wizard.preview_base(None)
        ttk.Button(buttons, text='Preview Highlighted Base', command=preview).pack(side='left')
        pattern.trace_add('write', update)
        update()
        self.wizard.bulk_export_buttons(lambda mode: self.wizard.run_bulk_export(
            self.save, self.source, mode, self.select_bases))
        self.wizard.navigation(self.open, 'Choose action', lambda: self.choose_action(
            initial_action='shelve' if self.handoff_placeholder else 'export'))

    def choose_action(self, initial_action='export', prompt_missing=True):
        if not self.selected:
            self.error('Select at least one base.')
            return
        self.wizard.page('Choose an archive or shelving action', f'{len(self.selected)} bases selected.')
        action = tk.StringVar(value=initial_action)
        choices = (('export', 'Archive a copy and leave bases in the gamesave'),
                   ('archive', 'Archive and remove bases from the exported gamesave'),
                   ('shelve', 'Shelve bases and replace construction with a placeholder'))
        for value, label in choices:
            ttk.Radiobutton(self.body, text=label, variable=action, value=value).pack(anchor='w', pady=3)
        template_errors = []
        try:
            templates = discover_templates(self.folder('Placeholder_Bases'), template_errors)
            warning = ''
        except (OSError, ValueError, OverflowError) as exc:
            templates = []
            warning = str(exc)
        shelf_options = ttk.Frame(self.body)
        source_kind = tk.StringVar(value='folder' if templates else 'gamesave')
        ttk.Label(shelf_options, text='Use placeholder construction from:').pack(anchor='w')
        folder_source_button = ttk.Radiobutton(shelf_options, text='Configured Placeholder_Bases folder',
                                               variable=source_kind, value='folder')
        folder_source_button.pack(anchor='w')
        ttk.Radiobutton(shelf_options, text='An existing base in this gamesave',
                        variable=source_kind, value='gamesave').pack(anchor='w')
        folder_panel = ttk.Frame(shelf_options)
        picker = ttk.Combobox(folder_panel, values=[template.label for template in templates], state='readonly')
        picker.pack(fill='x')
        if templates:
            picker.current(0)
            if self.handoff_placeholder:
                matched = next((i for i,t in enumerate(templates)
                                if t.path.resolve() == self.handoff_placeholder.source
                                and t.record == self.handoff_placeholder.record), None)
                if matched is not None:
                    picker.current(matched)
                else:
                    picker.set('')
                    ttk.Label(folder_panel, text='The sent placeholder changed or is no longer in the configured folder. Choose again.',
                              wraplength=630).pack(anchor='w')
            ttk.Button(folder_panel, text='Preview Placeholder', command=lambda: self.wizard.preview_base(
                templates[picker.current()].record if picker.current() >= 0 else None,
                templates[picker.current()].path if picker.current() >= 0 else None)).pack(anchor='w')
        else:
            picker.configure(state='disabled')
            ttk.Label(folder_panel,
                      text='No valid placeholder bases are available in the configured folder. Choose a folder with at least one valid .nmsbase file in Preferences.',
                      wraplength=630).pack(anchor='w', pady=8)
            ttk.Button(folder_panel, text='Set Placeholder_Bases in Preferences',
                       command=lambda: self._open_placeholder_preferences(source_kind)).pack(
                           anchor='w')
        if template_errors:
            ttk.Label(folder_panel,
                      text='Skipped invalid placeholder files: ' + '; '.join(template_errors[:5]),
                      wraplength=630).pack(anchor='w', pady=(5, 0))
        folder_panel.pack(fill='x', pady=(4, 0))
        gamesave_panel = ttk.Frame(shelf_options)
        base_choices = [f'{base.name}  |  {base.count} objects  |  {base.address}' for base in self.bases]
        base_picker = ttk.Combobox(gamesave_panel, values=base_choices, state='readonly')
        base_picker.pack(fill='x')
        ttk.Button(gamesave_panel, text='Preview Placeholder', command=lambda: self.wizard.preview_picker(
            base_picker, self.bases, self.save, self.source)).pack(anchor='w')
        ttk.Label(gamesave_panel,
                  text='The chosen base supplies construction only; its own name, owner, and location are not copied.',
                  wraplength=630).pack(anchor='w', pady=(5, 0))

        def update_placeholder_source(*_):
            folder_panel.pack_forget()
            gamesave_panel.pack_forget()
            if source_kind.get() == 'folder':
                folder_panel.pack(fill='x', pady=(4, 0))
            else:
                gamesave_panel.pack(fill='x', pady=(4, 0))

        missing_folder_prompted = False

        def open_missing_folder_preferences():
            nonlocal missing_folder_prompted
            if missing_folder_prompted or action.get() != 'shelve':
                return
            missing_folder_prompted = True
            messagebox.showinfo(
                'No placeholder bases available',
                'No valid placeholder bases were found in the configured Placeholder_Bases location. '
                'Preferences will open so you can choose a folder containing at least one valid '
                '.nmsbase file.', parent=self.root)
            self._open_placeholder_preferences(source_kind)

        def request_folder_source():
            source_kind.set('folder')
            if not templates:
                open_missing_folder_preferences()

        source_kind.trace_add('write', update_placeholder_source)
        folder_source_button.configure(command=request_folder_source)
        update_placeholder_source()

        self.wizard.ownership_controls()
        selected = [self.bases[index] for index in sorted(self.selected)]
        type_panel = None
        if len(selected) == 1:
            type_panel, replacement = type_editor(self.body, get_at(self.save, selected[0].path))

        def update_options(*_):
            shelf_options.pack_forget()
            if type_panel is not None:
                type_panel.pack_forget()
                if action.get() == 'export':
                    type_panel.pack(fill='x', pady=(8, 0))
            if action.get() == 'shelve':
                shelf_options.pack(fill='x', pady=(8, 0))
                update_placeholder_source()
                if prompt_missing and not templates and not missing_folder_prompted:
                    self.root.after_idle(open_missing_folder_preferences)

        action.trace_add('write', update_options)
        update_options()

        def run():
            mode = action.get()
            new_type = replacement() if mode == 'export' and type_panel is not None else None
            if new_type == '':
                self.error('Choose a different base type.')
                return
            template = None
            if mode == 'shelve':
                if source_kind.get() == 'folder':
                    index = picker.current()
                    if index < 0:
                        self.error(warning or 'Choose a placeholder folder and template, or select a base from the gamesave.')
                        return
                    try:
                        current = discover_templates(self.folder('Placeholder_Bases'))
                        if current != templates:
                            self.choose_action()
                            raise ReplicationError('The placeholders changed. Review the refreshed choices.')
                        template = current[index]
                    except (OSError, ValueError, OverflowError) as exc:
                        self.error(exc)
                        return
                else:
                    index = base_picker.current()
                    if index < 0:
                        self.error('Choose an existing base in the gamesave, or cancel shelving.')
                        return
                    source_base = self.bases[index]
                    if index in self.selected:
                        self.error('Choose a base that is not selected for shelving.')
                        return
                    try:
                        source_record = get_at(self.save, source_base.path)
                        template = template_from_base(source_record, source_base.name)
                    except (ValueError, TypeError) as exc:
                        self.error(exc)
                        return
            output = self.output_path() if mode != 'export' else None
            if mode != 'export' and output is None:
                return
            folder = self.folder('Shelved_Bases' if mode == 'shelve' else 'Archived_Bases')
            label = dict(choices)[mode]
            detail = f'{label}?\n\nBases: {len(self.selected)}\nBackups: {folder}'
            options = self.wizard.ownership_options()
            if options.enabled:
                detail += '\nOwnership exclusion applies to backup files. A stripped copy requires an existing base for restore.'
            if new_type:
                detail += f'\nExport base type: {new_type}'
            if template:
                detail += f'\nPlaceholder: {template.label} ' + (
                    '(existing gamesave base)' if template.path is None else '(configured folder)')
            if output:
                detail += f'\nGamesave: {output}'
            if not messagebox.askokcancel('Confirm archive or shelving', detail, parent=self.root):
                return
            self.finish(lambda: store_bases(self.save, self.source, selected, mode, folder, output, template,
                                            ownership_options=options, replacement_type=new_type),
                        output)

        self.wizard.navigation(self.select_bases, 'Continue', run)

    def _open_placeholder_preferences(self, source_kind):
        self.wizard.preferences.show(
            lambda: self._placeholder_preferences_saved(),
            lambda: self._placeholder_preferences_cancelled(source_kind))

    def _placeholder_preferences_saved(self):
        self.refresh_folders()
        self.choose_action(initial_action='shelve', prompt_missing=False)

    def _placeholder_preferences_cancelled(self, source_kind):
        source_kind.set('gamesave')
        messagebox.showinfo(
            'Placeholder bases required for folder option',
            'At least one valid placeholder base is required if you want to use folder-based placeholders. '
            'You can choose an existing base from the loaded gamesave instead, or cancel shelving.',
            parent=self.root)

    def catalog(self):
        self.wizard.page('Find a stored base', 'Choose an archived or shelved version to restore.')
        entries, errors = scan_catalog(self.folder('Archived_Bases'), self.folder('Shelved_Bases'))
        pattern = tk.StringVar()
        self.filter_row(pattern)
        tree = self.table([('Base', 150), ('Action', 72), ('Saved', 143), ('Address', 124), ('Objects', 55)])
        if errors:
            ttk.Button(self.body, text=f'View {len(errors)} unreadable entries',
                       command=lambda: self.error('\n'.join(errors[:10]))).pack(anchor='w')
        if not entries:
            ttk.Label(self.body, text='No stored bases found in the selected folders.').pack(anchor='w')

        def update(*_):
            tree.delete(*tree.get_children())
            for index, entry in enumerate(entries):
                record = entry.record
                name = record.get('Name') or '(unnamed)'
                address = str(record['GalacticAddress'])
                if any(self.matches(pattern.get(), str(value)) for value in
                       (name, address, entry.action, entry.saved_at, entry.source_save)):
                    action = 'Experimental' if entry.experimental_type else entry.action.capitalize()
                    tree.insert('', 'end', iid=str(index), values=(
                        name, action, entry.saved_at[:19].replace('T', ' '),
                        address, len(record['Objects'])))

        def pick():
            rows = tree.selection()
            if rows:
                entry = entries[int(rows[0])]
                if entry.experimental_type:
                    self.error('This is an experimental base type export. Choose a regular backup to restore.')
                    return
                self.restore_options(entry)
            else:
                self.error('Select a stored base.')

        pattern.trace_add('write', update)
        update()
        ttk.Button(self.body, text='Preview Highlighted Base', command=lambda: self.wizard.preview_base(
            entries[int(tree.selection()[0])].record if tree.selection() else None,
            entries[int(tree.selection()[0])].path if tree.selection() else None,
            stored=entries[int(tree.selection()[0])] if tree.selection() else None)).pack(anchor='w', pady=4)
        self.wizard.navigation(self.open, 'Choose destination', pick)

    def restore_options(self, entry):
        self.wizard.page('Choose a restore destination',
                         f'{entry.record.get("Name") or "(unnamed)"}  |  {entry.saved_at[:19].replace("T", " ")}'
                         f'  |  {entry.source_save}')
        another = tk.BooleanVar(value=False)
        ttk.Radiobutton(self.body, text='Restore to original location', variable=another, value=False).pack(anchor='w')
        ttk.Radiobutton(self.body, text='Restore to another location', variable=another, value=True).pack(anchor='w')
        ttk.Button(self.body, text='Preview Stored Base', command=lambda: self.wizard.preview_base(
            entry.record, entry.path, stored=entry)).pack(anchor='w')
        picker = self.wizard.base_picker('Destination for restore to another location', self.bases,
                                        lambda p: self.wizard.preview_picker(p, self.bases, self.save, self.source))
        def preview_original():
            try:
                existing = original_destination(self.save, entry)
                if existing is None:
                    messagebox.showinfo('Original location', 'No existing base at the original location.', parent=self.root)
                else:
                    self.wizard.preview_base(get_at(self.save, existing.path), self.source, path=existing.path)
            except (OSError, ValueError) as exc:
                self.error(exc)
        ttk.Button(self.body, text='Preview Original Destination', command=preview_original).pack(anchor='w')

        def run():
            target = None
            try:
                if another.get():
                    if picker.current() < 0:
                        raise ReplicationError('Choose a destination base.')
                    target = self.bases[picker.current()]
                    existing = target
                else:
                    existing = original_destination(self.save, entry)
            except (OSError, ValueError) as exc:
                self.error(exc)
                return
            output = self.output_path()
            if output is None:
                return
            shelf = self.folder('Shelved_Bases')
            returns_from_shelf = (not another.get() and entry.action in {'shelve', 'displaced', 'restore'}
                                  and entry.path.parent.resolve() == shelf.resolve())
            detail = (f'Shelve {existing.name} at {existing.address}, then replace its construction?'
                      if existing else f'Reinsert the complete base at {entry.record["GalacticAddress"]}?')
            detail += f'\n\nGamesave: {output}'
            if existing:
                detail += f'\nBackup folder: {shelf.parent / EXPORTED_BASES if returns_from_shelf else shelf}'
            if returns_from_shelf:
                detail += f'\nMove restored shelf entry to: {shelf.parent / EXPORTED_BASES}'
            if messagebox.askokcancel('Confirm restore', detail, parent=self.root):
                self.finish(lambda: restore_base(self.save, self.source, entry, output, shelf, target), output)

        self.wizard.navigation(self.catalog, 'Continue', run)

    def folder(self, name):
        return Path(self.folders[name].get())

    def output_path(self):
        folder = filedialog.askdirectory(parent=self.root, title='Choose a folder for the new gamesave JSON',
                                        initialdir=self.wizard.initial_gamesave_folder() or self.source.parent)
        return timestamped_json(Path(folder)) if folder else None

    def finish(self, operation, output):
        try:
            if self.native_input is not None:
                self.native_input.recheck()
            self.root.configure(cursor='watch')
            self.root.update_idletasks()
            result = operation()
        except (OSError, ValueError, TypeError) as exc:
            self.error(exc)
            return
        finally:
            self.root.configure(cursor='')
        backups = result.backups if isinstance(result, RestoreResult) else result
        self.wizard.page('Export complete', f'{len(backups)} base backups written.')
        if backups:
            ttk.Label(self.body, text=str(backups[0].parent), wraplength=630).pack(anchor='w')
        if output:
            self.wizard.preferences.remember(GAMESAVES, output.parent)
            ttk.Label(self.body, text=str(output), wraplength=630).pack(anchor='w', pady=(8, 0))
        if isinstance(result, RestoreResult):
            if result.moved_to:
                ttk.Label(self.body, text=f'Restored shelf entry moved to {result.moved_to}',
                          wraplength=630).pack(anchor='w', pady=(8, 0))
            if result.move_warning:
                ttk.Label(self.body, text=result.move_warning, wraplength=630).pack(anchor='w', pady=(8, 0))
        folders = [path.parent for path in backups]
        if output:
            folders.append(output.parent)
        if isinstance(result, RestoreResult) and result.moved_to:
            folders.append(result.moved_to.parent)
        self.wizard.folder_buttons(folders)
        self.wizard.navigation(None, 'Return to Workflows', self.wizard.restart)

    def error(self, error):
        messagebox.showerror('Archive, Shelve, and Restore', str(error), parent=self.root)
