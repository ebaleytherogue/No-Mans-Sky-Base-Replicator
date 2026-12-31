"""Wizard pages for inspecting, repairing, stripping, and cataloging base exports."""
from datetime import datetime
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from base_files import (BASE_TYPES, TYPE_WARNING, base_files_in, current_type, inspect_base,
                        repair_copy, strip_file, type_diagnostic)
from gamesave_base_report import generate_reports, prepare_report_rows, prepare_report_data
from ownership_report import generate_ownership_report
from preferences import GAMESAVES, GAMESAVE_REPORTS, OWNERSHIP_REPORT_FOLDER


def type_editor(parent, record):
    panel = ttk.Frame(parent)
    current = current_type(record)
    ttk.Label(panel, text=f'Current base type: {current or "Unavailable"}', wraplength=630).pack(anchor='w')
    enabled = tk.BooleanVar(value=False)
    value = tk.StringVar()
    picker = ttk.Combobox(panel, values=[kind for kind in BASE_TYPES if kind != current],
                          textvariable=value, state='readonly')
    warning = ttk.Label(panel, text=TYPE_WARNING, wraplength=630)

    def toggle():
        if enabled.get():
            picker.pack(fill='x', pady=4)
            warning.pack(anchor='w')
        else:
            picker.pack_forget()
            warning.pack_forget()

    ttk.Checkbutton(panel, text='Modify Base Type', variable=enabled, command=toggle).pack(anchor='w')
    return panel, lambda: value.get() if enabled.get() else None


def report(parent, messages, height=7):
    field = tk.Text(parent, height=height, wrap='word')
    field.insert('1.0', '\n'.join(messages))
    field.configure(state='disabled')
    field.pack(fill='both', expand=True)


def inspect_file(wizard, path=None):
    if path is None:
        path = filedialog.askopenfilename(parent=wizard.root, title='Choose a base export to inspect',
                                           filetypes=[('NMSE base export', '*.nmsbase')])
    if not path:
        return
    source = Path(path)
    if source.suffix.casefold() != '.nmsbase':
        messagebox.showerror('Choose a base export', 'Use a .nmsbase file.', parent=wizard.root)
        return
    try:
        record, issues, repairs = inspect_base(source.read_bytes())
    except OSError as exc:
        messagebox.showerror('Could not read base export', str(exc), parent=wizard.root)
        return
    wizard.page('Base file integrity', source.name)
    messages = issues + repairs
    type_issue = type_diagnostic(record) if record is not None else None
    if type_issue:
        messages.append(type_issue)
    report(wizard.body, messages or ['No structural issues found.'])
    if isinstance(record, dict) and isinstance(record.get('Objects'), list):
        ttk.Button(wizard.body, text='Preview Base', command=lambda: wizard.preview_base(record, source)).pack(anchor='w')
    if issues:
        wizard.navigation(wizard.show_workflow, 'Inspect another', lambda: inspect_file(wizard),
                          back_label='Return to Workflows')
        return
    panel, replacement = type_editor(wizard.body, record)
    panel.pack(fill='x', pady=(8, 0))

    def save():
        value = replacement()
        if value == '' or (value is None and not repairs):
            messagebox.showinfo('Choose a repair', 'Select a different base type to save a modified copy.',
                                parent=wizard.root)
            return
        output = filedialog.asksaveasfilename(
            parent=wizard.root, title='Save a new base export', initialdir=source.parent,
            initialfile=f'{source.stem}-repaired.nmsbase', defaultextension='.nmsbase',
            filetypes=[('NMSE base export', '*.nmsbase')], confirmoverwrite=False)
        if not output:
            return
        output = Path(output)
        try:
            repair_copy(source, output, value)
        except (OSError, ValueError) as exc:
            messagebox.showerror('Could not save base copy', str(exc), parent=wizard.root)
            return
        wizard.page('Base copy exported', str(output))
        wizard.folder_buttons([output.parent])
        wizard.navigation(wizard.show_workflow, 'Inspect another', lambda: inspect_file(wizard),
                          back_label='Return to Workflows')

    wizard.navigation(wizard.show_workflow, 'Save repaired copy', save)


def strip_folder(wizard):
    wizard.page('Strip base ownership', 'Remove ownership information from .nmsbase files in a folder.')
    recursive = tk.BooleanVar(value=False)
    ttk.Checkbutton(wizard.body, text='Include sub-folders', variable=recursive).pack(anchor='w')

    def run():
        choice = filedialog.askdirectory(parent=wizard.root, title='Choose a base exports folder', mustexist=True)
        if not choice:
            return
        folder = Path(choice)
        try:
            files = base_files_in(folder, recursive.get())
        except (OSError, ValueError, RecursionError) as exc:
            messagebox.showerror('Could not scan folder', str(exc), parent=wizard.root)
            return
        if not files:
            messagebox.showinfo('No base exports found', str(folder), parent=wizard.root)
            return
        scope = 'including sub-folders' if recursive.get() else 'top-level files only'
        if not messagebox.askyesno('Are you sure?',
                                    f'Rewrite up to {len(files)} .nmsbase files in {folder} ({scope})?\n\n'
                                    'Ownership removal is permanent. Keep a copy if you may need it later.',
                                    parent=wizard.root):
            return
        changed = unchanged = 0
        errors = []
        for path in files:
            try:
                if strip_file(path):
                    changed += 1
                else:
                    unchanged += 1
            except (OSError, ValueError, RecursionError) as exc:
                errors.append(f'{path.relative_to(folder)} — {exc}')
        wizard.page('Ownership stripping finished',
                    f'Changed {changed}  |  Already stripped {unchanged}  |  Failed {len(errors)}')
        if errors:
            report(wizard.body, errors)
        wizard.folder_buttons([folder])
        wizard.navigation(wizard.show_workflow, 'Choose another folder', lambda: strip_folder(wizard),
                          back_label='Return to Workflows')

    wizard.navigation(wizard.show_workflow, 'Choose folder', run)


def ownership_report(wizard, initial_folder=None):
    initial = initial_folder or wizard.preferences.folder(OWNERSHIP_REPORT_FOLDER)
    choice = filedialog.askdirectory(
        parent=wizard.root, title='Choose a folder of base exports to catalog', mustexist=True,
        initialdir=str(initial) if initial and Path(initial).is_dir() else None)
    if not choice:
        return
    folder = Path(choice)
    wizard.preferences.remember(OWNERSHIP_REPORT_FOLDER, folder)
    recursive = tk.BooleanVar(master=wizard.root, value=False)

    def show_options():
        wizard.page('Base Ownership Report Generator', f'Selected source folder: {folder}')
        ttk.Checkbutton(wizard.body, text='Include sub-folders', variable=recursive).pack(anchor='w')
        ttk.Label(wizard.body, text='The CSV will be saved in the selected folder. '
                  'Existing base files will not be modified.', wraplength=630).pack(anchor='w', pady=(8, 0))
        ttk.Button(wizard.body, text='Change folder', command=lambda: ownership_report(wizard, folder)).pack(
            anchor='w', pady=(14, 0))
        wizard.navigation(wizard.show_workflow, 'Generate report', create_report, back_label='Cancel')

    def create_report():
        include_subfolders = recursive.get()
        wizard.page('Generating Base Ownership Report', str(folder))
        status = ttk.Label(wizard.body, text='Scanning selected folder...', wraplength=630)
        status.pack(anchor='w', pady=(0, 8))
        bar = ttk.Progressbar(wizard.body, mode='determinate', maximum=100)
        bar.pack(fill='x')

        def progress(message, completed, total):
            status.configure(text=message)
            bar.configure(maximum=max(1, total), value=completed)
            wizard.root.update_idletasks()

        try:
            wizard.root.configure(cursor='watch')
            wizard.root.update_idletasks()
            result = generate_ownership_report(folder, datetime.now(), recursive=include_subfolders,
                                               progress=progress)
        except (OSError, ValueError, RecursionError) as exc:
            messagebox.showerror('Could not create ownership report', str(exc), parent=wizard.root)
            show_options()
            return
        finally:
            wizard.root.configure(cursor='')

        def open_csv():
            try:
                os.startfile(str(result.output.resolve()))
            except (OSError, AttributeError) as exc:
                messagebox.showerror('Could not open CSV', str(exc), parent=wizard.root)

        title = 'Base ownership report created with skipped paths' if result.skipped else 'Base ownership report created'
        wizard.page(title, str(result.output))
        ttk.Label(wizard.body, text=f'Files cataloged: {result.count:,}  |  '
                  f'Folders containing exports: {result.folders:,}').pack(anchor='w')
        ttk.Label(wizard.body, text=f'Successfully parsed: {result.count - result.issues:,}  |  '
                  f'Rows with issues: {result.issues:,}').pack(anchor='w', pady=(4, 0))
        ttk.Label(wizard.body, text=f'Include sub-folders: {"Yes" if include_subfolders else "No"}').pack(
            anchor='w', pady=(4, 0))
        ttk.Button(wizard.body, text='Open CSV', command=open_csv).pack(anchor='w', pady=(8, 0))
        wizard.folder_buttons([result.output.parent])
        wizard.navigation(wizard.show_workflow, 'Choose another folder', lambda: ownership_report(wizard),
                          back_label='Return to Workflows')
        if result.skipped:
            ttk.Label(wizard.body, text=f'Incomplete scan: {len(result.skipped):,} inaccessible path(s) skipped.',
                      font=('Segoe UI', 10, 'bold'), wraplength=630).pack(anchor='w', pady=(8, 2))
            report(wizard.body, result.skipped, height=4)

    show_options()


def gamesave_base_report(wizard):
    initial = wizard.preferences.folder(GAMESAVES)
    choice = filedialog.askopenfilename(
        parent=wizard.root, title='Choose a gamesave JSON export or native Steam copy',
        filetypes=[('Gamesave JSON', '*.json'), ('Native Steam gamesave (experimental)', 'save*.hg')],
        initialdir=initial if initial and Path(initial).is_dir() else None)
    if not choice:
        return
    source = Path(choice)
    native = source.suffix.casefold() == '.hg'
    if source.suffix.casefold() != '.json' and not native:
        messagebox.showerror('Choose a gamesave', 'Use a .json export or native Steam player .hg copy.', parent=wizard.root)
        return
    if native:
        from native_gamesave_ui import choose_mapping, mapped_document, run_task
        mapping = choose_mapping(wizard, source)
        if not mapping:
            return
        wizard.preferences.remember(GAMESAVES, source.parent)
        run_task(wizard, 'Reading native gamesave for report',
                 lambda: prepare_report_data(mapped_document(source, mapping)),
                 lambda prepared: show_gamesave_report(wizard, source, prepared), wizard.show_workflow)
        return
    wizard.preferences.remember(GAMESAVES, source.parent)
    wizard.page('Reading selected gamesave', 'Calculating the saved base-part count for the report preview.')
    progress = ttk.Label(wizard.body, text='Reading gamesave JSON.')
    progress.pack(anchor='w')

    def status(message):
        progress.configure(text=message)
        wizard.root.configure(cursor='watch')
        wizard.root.update_idletasks()

    try:
        wizard.root.configure(cursor='watch')
        prepared = prepare_report_rows(source, status)
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
        messagebox.showerror('Could not read gamesave', str(exc), parent=wizard.root)
        wizard.show_workflow()
        return
    finally:
        wizard.root.configure(cursor='')

    show_gamesave_report(wizard, source, prepared)


def show_gamesave_report(wizard, source, prepared):
    part_count = sum(int(row.get('Base Parts', 0)) for row in prepared[0])
    wizard.page('Gamesave Base Report Generator', f'Selected gamesave: {source.name}')
    count_panel = ttk.LabelFrame(wizard.body, text='TOTAL SAVED BASE PARTS', padding=14)
    count_panel.pack(fill='x', pady=(0, 12))
    ttk.Label(count_panel, text=f'{part_count:,}', font=('Segoe UI', 24, 'bold')).pack(anchor='center')
    ttk.Label(count_panel,
              text='Counted from saved Objects entries in the bases included in this report.',
              wraplength=590).pack(anchor='center', pady=(4, 0))
    ttk.Label(wizard.body,
              text="This is an object-entry count. It may differ from the game's construction-limit "
                   'accounting and is not a capacity meter.',
              wraplength=630).pack(anchor='w')
    progress = ttk.Label(wizard.body, text='')
    progress.pack(anchor='w', pady=(12, 0))

    def open_file(path, label):
        try:
            os.startfile(str(path.resolve()))
        except (OSError, AttributeError) as exc:
            messagebox.showerror(f'Could not open {label}', str(exc), parent=wizard.root)

    def create_report():
        progress.configure(text='Preparing reports.')
        wizard.root.configure(cursor='watch')
        wizard.root.update_idletasks()
        try:
            output_folder = wizard.preferences.folder(GAMESAVE_REPORTS) or source.parent
            csv_path, summary_path, row_count, filtered_count, repeated_groups = generate_reports(
                source, status, output_dir=output_folder, prepared=prepared)
        except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
            messagebox.showerror('Could not create gamesave base report', str(exc), parent=wizard.root)
            return
        finally:
            wizard.root.configure(cursor='')

        wizard.page('Gamesave base report created',
                    f'Report rows: {row_count}  |  Filtered records: {filtered_count}  |  '
                    f'Repeated base-name groups: {repeated_groups}')
        ttk.Label(wizard.body, text=f'{csv_path}\n{summary_path}', wraplength=630).pack(anchor='w')
        ttk.Button(wizard.body, text='Open CSV', command=lambda: open_file(csv_path, 'CSV')).pack(
            anchor='w', pady=(8, 0))
        ttk.Button(wizard.body, text='Open summary', command=lambda: open_file(summary_path, 'summary')).pack(
            anchor='w', pady=(5, 0))
        wizard.folder_buttons([csv_path.parent])
        wizard.navigation(wizard.show_workflow, 'Generate another report', lambda: gamesave_base_report(wizard),
                          back_label='Return to Workflows')

    ttk.Button(wizard.body, text='Choose Different Gamesave', command=lambda: gamesave_base_report(wizard)).pack(
        anchor='w', pady=(14, 0))
    wizard.navigation(wizard.show_workflow, 'Generate Reports', create_report)
