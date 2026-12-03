"""Wizard pages for inspecting, repairing, and stripping base exports."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from base_files import (BASE_TYPES, TYPE_WARNING, base_files_in, current_type, inspect_base,
                        repair_copy, strip_file, type_diagnostic)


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


def inspect_file(wizard):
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
    if issues:
        wizard.navigation(wizard.show_workflow, 'Inspect another', lambda: inspect_file(wizard))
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
        wizard.navigation(wizard.show_workflow, 'Inspect another', lambda: inspect_file(wizard))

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
        wizard.navigation(wizard.show_workflow, 'Choose another folder', lambda: strip_folder(wizard))

    wizard.navigation(wizard.show_workflow, 'Choose folder', run)
