"""Tk adapters for native-save tools and explicitly separate-output workflows."""
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import json
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from native_gamesave import (NATIVE_FILTER, WRITE_GATE, backup_pair, derive_mapping, export_json, export_text,
                             load_mapping, open_native, readable_data, save_mapping, slot_label)
from preferences import NATIVE_MAPPING


def mapping_candidates(source, default=''):
    """Offer only the conventional sibling filename and explicit preference."""
    source = Path(source)
    candidates = [source.with_suffix('.private-key-map.json')]
    if default:
        candidates.append(Path(default))
    return list(dict.fromkeys(path for path in candidates if path.is_file()))


def validate_mapping_for_save(source, mapping_path):
    mapping = load_mapping(Path(mapping_path))
    export_text(open_native(Path(source)).payload, mapping)
    return len(mapping)


def choose_mapping(wizard, source, *, create_only=False):
    """Keep the calling workflow intact while selecting or deriving a private map."""
    source = Path(source)
    default = wizard.preferences.values.get(NATIVE_MAPPING, '')
    candidates = mapping_candidates(source, default)
    dialog = tk.Toplevel(wizard.root)
    dialog.title('Native gamesave key mapping')
    dialog.transient(wizard.root)
    panel = ttk.Frame(dialog, padding=16)
    panel.pack(fill='both', expand=True)
    ttk.Label(panel, text=f'Selected native save: {source}', wraplength=620).pack(anchor='w')
    ttk.Label(panel, text='A key mapping is a separate JSON field-mapping file for native .hg gamesaves, translating '
              'internal field names into readable names. Once created, reuse it for compatible saves until the game '
              'developers change the field mapping or the save contains fields not covered by your map.',
              wraplength=620).pack(anchor='w', pady=(10, 6))
    ttk.Label(panel, text='The Replicator checks mapping compatibility at every use. If the check fails, the workflow '
              'stops here and explains the problem. An incompatible map must be replaced: browse for another trusted '
              'map or create a new one below. Cancel returns to your workflow without processing the save.',
              wraplength=620).pack(anchor='w', pady=(0, 6))
    ttk.Label(panel, text='To create a mapping: '
              'In NMSE (or another trusted editor), open this same disposable native save and export its readable '
              'JSON without edits or resaving. Use the exact same save point and original field order. '
              'The Replicator compares both files and saves a private candidate mapping. Keep it private. '
              'No mapping is bundled or downloaded. Validation checks coverage and collisions, not every key’s meaning.',
              wraplength=620).pack(anchor='w', pady=(0, 10))
    selection = tk.StringVar(value=str(candidates[0]) if candidates and not create_only else '')
    remember = tk.BooleanVar(value=False)
    status = tk.StringVar(value=('Matching filename or configured default found. Confirm your trusted mapping below.'
                                if candidates and not create_only else 'Create a new private mapping from a matching readable export.'
                                if create_only else 'No matching local mapping found. Browse for one or create one.'))
    result = ''
    pending = None
    buttons = []

    def finish(path, count):
        nonlocal result
        if remember.get():
            wizard.preferences.update({NATIVE_MAPPING: str(Path(path).resolve())})
        result = str(path)
        dialog.destroy()

    def work(operation, complete):
        nonlocal pending
        for button in buttons:
            button.configure(state='disabled')
        status.set('Checking selected files. Please wait…')
        results = Queue()

        def worker():
            try:
                results.put((True, operation()))
            except Exception as exc:
                results.put((False, str(exc)))

        def poll():
            nonlocal pending
            pending = None
            if not dialog.winfo_exists():
                return
            try:
                ok, value = results.get_nowait()
            except Empty:
                pending = dialog.after(75, poll)
                return
            for button in buttons:
                button.configure(state='normal')
            if ok:
                try:
                    complete(value)
                except (OSError, ValueError, TypeError) as exc:
                    status.set('Could not complete mapping: ' + str(exc))
            else:
                status.set('Mapping check failed: ' + value + '\nThe workflow cannot continue. If the map is incompatible, '
                           'browse for a compatible mapping or use Create New Private Mapping with the exact matching '
                           'readable JSON export. If the save itself is invalid, select a valid disposable copy.')

        Thread(target=worker, daemon=True).start()
        pending = dialog.after(75, poll)

    def cancel():
        if pending is not None:
            dialog.after_cancel(pending)
        dialog.destroy()

    def use():
        path = selection.get().strip()
        if not path:
            status.set('Choose a mapping file first, or create one.')
            return
        work(lambda: validate_mapping_for_save(source, path), lambda count: finish(path, count))

    def browse():
        selected = filedialog.askopenfilename(parent=dialog, title='Choose a trusted private key mapping (not a gamesave export)',
                                              initialdir=source.parent, filetypes=[('JSON key mapping', '*.json')])
        if selected:
            selection.set(selected)
            status.set('Select Validate and Continue to check this mapping against the native save.')

    def create():
        reference = filedialog.askopenfilename(parent=dialog, title='Choose the exact matching readable JSON export',
                                               initialdir=source.parent, filetypes=[('Gamesave JSON', '*.json')])
        if not reference:
            return
        if not messagebox.askyesno('Derive a private candidate mapping?',
                                   'The native save and readable export must have matching field order, structure and exact values. '
                                   'Equal-valued sibling keys cannot independently establish their identity. '
                                   'Create a private candidate for compatible saves only?', parent=dialog):
            return

        def derived(mapping):
            path = filedialog.asksaveasfilename(parent=dialog, title='Save a new private key mapping',
                                                initialdir=source.parent, initialfile=source.stem + '.private-key-map.json',
                                                defaultextension='.json', filetypes=[('JSON key mapping', '*.json')])
            if not path:
                status.set('Mapping not saved. You can retry or cancel.')
                return
            saved = save_mapping(mapping, Path(path))
            selection.set(str(saved))
            messagebox.showinfo('Private mapping created', f'{len(mapping):,} keys matched.\n\n{saved}\n\n'
                                'Keep this file private. You can reuse it with compatible native saves.', parent=dialog)
            finish(saved, len(mapping))

        work(lambda: derive_mapping(open_native(source).payload, Path(reference)), derived)

    if not create_only:
        ttk.Label(panel, text='Trusted mapping file (suggested or browsed)').pack(anchor='w')
        row = ttk.Frame(panel)
        row.pack(fill='x', pady=(0, 6))
        ttk.Combobox(row, textvariable=selection, values=[str(p) for p in candidates], width=66,
                     state='readonly').pack(side='left', fill='x', expand=True)
        button = ttk.Button(row, text='Browse…', command=browse)
        button.pack(side='right', padx=(6, 0))
        buttons.append(button)
    ttk.Checkbutton(panel, text='Use this mapping as my default in Preferences', variable=remember).pack(anchor='w')
    ttk.Label(panel, textvariable=status, wraplength=620).pack(anchor='w', pady=10)
    row = ttk.Frame(panel)
    row.pack(fill='x')
    if not create_only:
        button = ttk.Button(row, text='Validate and Continue', command=use)
        button.pack(side='left', padx=(0, 6))
        buttons.append(button)
    button = ttk.Button(row, text='Create New Private Mapping…', command=create)
    button.pack(side='left')
    buttons.append(button)
    ttk.Button(row, text='Cancel', command=cancel).pack(side='right')
    dialog.protocol('WM_DELETE_WINDOW', cancel)
    dialog.grab_set()
    wizard.root.wait_window(dialog)
    return result


def choose_gamesave_file(wizard, title='Choose a gamesave', *, native=None):
    """Select the input format before opening the corresponding folder picker."""
    if native is None:
        json_selected = messagebox.askyesnocancel('Choose gamesave format',
            'Which type of gamesave would you like to open?\n\n'
            'Yes: readable gamesave JSON (.json)\nNo: native Steam gamesave copy (.hg)\nCancel: return without selecting.',
            parent=wizard.root)
        if json_selected is None:
            return ''
        native = not json_selected
    path = filedialog.askopenfilename(parent=wizard.root, title=title,
        initialdir=wizard.initial_gamesave_folder(native=native),
        filetypes=[NATIVE_FILTER] if native else [('Gamesave JSON', '*.json')])
    if path:
        expected = '.hg' if native else '.json'
        if Path(path).suffix.casefold() != expected:
            messagebox.showerror('Choose a compatible gamesave', f'Choose a {expected} file for the selected format.', parent=wizard.root)
            return ''
        wizard.preferences.remember_gamesave(path)
    return path


def choose_native(wizard):
    return choose_gamesave_file(wizard, 'Choose a disposable Steam player save copy', native=True)


def run_task(wizard, title, operation, complete, back, *, cancellable=True):
    """Keep Tk responsive; cancellation discards the result of read-only work."""
    wizard.page(title, 'Working with the explicitly selected file(s). Please wait.')
    progress = ttk.Progressbar(wizard.body, mode='indeterminate')
    progress.pack(fill='x')
    progress.start(20)
    results = Queue()
    cancelled = False

    def cancel():
        nonlocal cancelled
        cancelled = True
        progress.stop()
        back()

    if cancellable:
        wizard.navigation(cancel, back_label='Cancel')

    def work():
        try:
            results.put((True, operation()))
        except Exception as exc:
            results.put((False, str(exc)))

    def poll():
        if cancelled or not progress.winfo_exists():
            return
        try:
            ok, result = results.get_nowait()
        except Empty:
            wizard.root.after(75, poll)
            return
        progress.stop()
        if ok:
            try:
                complete(result)
            except (OSError, ValueError, TypeError) as exc:
                messagebox.showerror('Gamesave tools', str(exc), parent=wizard.root)
                back()
        else:
            messagebox.showerror('Gamesave tools', result, parent=wizard.root)
            back()

    Thread(target=work, daemon=cancellable).start()
    wizard.root.after(75, poll)


def show_tools(wizard):
    wizard.page('Gamesave Tools', 'Experimental Steam player-save tools. Work on disposable copies only. '
                'Existing JSON workflows remain unchanged. Use Replicate a Base for construction-only native output.')
    for title, operation in (
        ('Decode Gamesave to JSON', lambda: decode(wizard)),
        ('Derive Private Key Mapping from Matching JSON', lambda: derive(wizard)),
        ('Encode JSON to Native Gamesave (template required)', lambda: encode(wizard)),
        ('Inspect Gamesave Metadata', lambda: inspect(wizard, validate=False)),
        ('Validate Gamesave Integrity', lambda: inspect(wizard, validate=True)),
        ('Back Up Gamesave Files', lambda: backup(wizard)),
    ):
        ttk.Button(wizard.body, text=title, command=operation).pack(fill='x', ipady=5, pady=(0, 6))
    wizard.navigation(wizard.show_workflow, back_label='Return to Workflows')


def _result(wizard, title, description, output=None):
    wizard.page(title, description)
    if output is not None:
        ttk.Label(wizard.body, text=str(output), wraplength=630).pack(anchor='w')
        wizard.folder_buttons([output if output.is_dir() else output.parent])
    wizard.navigation(lambda: show_tools(wizard), back_label='Return to Gamesave Tools')


def decode(wizard):
    chosen = choose_native(wizard)
    if not chosen:
        return
    mapped = messagebox.askyesnocancel('Choose JSON export type',
                                       'Yes: readable keys using your own complete mapping.\n'
                                       'No: raw-key JSON (not suitable for existing base workflows).\n'
                                       'Cancel: return without exporting.', parent=wizard.root)
    if mapped is None:
        return
    map_path = choose_mapping(wizard, chosen) if mapped else None
    if mapped and not map_path:
        return
    source = Path(chosen)
    back = lambda: show_tools(wizard)

    def loaded(result):
        document, mapping = result
        suffix = 'decoded' if mapped else 'raw-keys'
        output = filedialog.asksaveasfilename(parent=wizard.root, title='Create a new JSON export',
                                               initialdir=source.parent, initialfile=f'{source.stem}.{suffix}.json',
                                               defaultextension='.json', filetypes=[('JSON', '*.json')])
        if not output:
            back()
            return
        run_task(wizard, 'Exporting JSON', lambda: export_json(document, Path(output), mapping),
                 lambda path: _result(wizard, 'JSON export created',
                                      'Native source untouched. ' + ('Readable mapping supplied by you.' if mapped else
                                      'Obfuscated keys retained; this is a diagnostic export.'), path), back,
                 cancellable=False)

    run_task(wizard, 'Reading native gamesave', lambda: (open_native(source),
             load_mapping(Path(map_path)) if mapped else None), loaded, back)


def derive(wizard):
    chosen = choose_native(wizard)
    if not chosen:
        return
    path = choose_mapping(wizard, chosen, create_only=True)
    if path:
        _result(wizard, 'Private candidate map created',
                'Use this private mapping with compatible native copies only.', Path(path))


def encode(wizard):
    from native_base_edit import prepare_template_encoding, write_candidate_pair
    from native_gamesave import _read, MAX_PAYLOAD
    from gamesave_input import check_replication_source
    from bulk_export import validate_folder_name
    if not messagebox.askyesno('Template-matched native encoding',
                              'Use a disposable native pair and readable JSON from that exact save. Only one base Objects array may differ; unrelated changes or precision loss are rejected. Output is a new folder. Continue?', parent=wizard.root):
        return
    template = choose_native(wizard)
    if not template:
        return
    source = filedialog.askopenfilename(parent=wizard.root, title='Choose matching readable JSON (at most one construction edit)',
                                        filetypes=[('Gamesave JSON', '*.json')], initialdir=Path(template).parent)
    if not source:
        return
    mapping = choose_mapping(wizard, template)
    if not mapping:
        return
    parent = filedialog.askdirectory(parent=wizard.root, title='Choose parent folder for new native pair', mustexist=True)
    if not parent:
        return
    name = simpledialog.askstring('New native pair folder', 'New folder name:', parent=wizard.root,
                                  initialvalue=Path(template).stem+'-encoded')
    if not name:
        return
    try:
        validate_folder_name(name)
    except ValueError as exc:
        messagebox.showerror('Invalid folder name', str(exc), parent=wizard.root)
        return
    folder = Path(parent)/name
    if folder.exists() or folder.is_symlink():
        messagebox.showerror('Folder already exists', 'Choose a new folder.', parent=wizard.root)
        return
    if not messagebox.askyesno('Confirm separate native output', f'{slot_label(Path(template))}\n\nCreate new pair in {folder}? Originals remain unchanged.', parent=wizard.root):
        return
    back = lambda: show_tools(wizard)
    def operation():
        doc = open_native(Path(template), require_metadata=True)
        raw = _read(Path(source), MAX_PAYLOAD)
        candidate = prepare_template_encoding(doc, load_mapping(Path(mapping)), Path(source), source_bytes=raw)
        return write_candidate_pair(doc, candidate, folder,
                                    check_source=lambda: check_replication_source(Path(source), None, raw))
    run_task(wizard, 'Validating and encoding template-matched JSON', operation,
             lambda output: _result(wizard, 'Native pair created', 'Verified separate output. Test on disposable copies before use.', output),
             back, cancellable=False)


def inspect(wizard, *, validate):
    chosen = choose_native(wizard)
    if not chosen:
        return
    source = Path(chosen)

    def complete(document):
        wizard.page('Gamesave integrity checks' if validate else 'Gamesave metadata',
                    'Structural checks passed for the selected pair. This does not establish game compatibility, '
                    'authenticity, or a safe native write.')
        view = tk.Text(wizard.body, height=12, wrap='word')
        view.insert('1.0', json.dumps(document.summary(), indent=2))
        view.configure(state='disabled')
        view.pack(fill='both', expand=True)
        wizard.navigation(lambda: show_tools(wizard), back_label='Return to Gamesave Tools')

    run_task(wizard, 'Checking native pair', lambda: open_native(source, require_metadata=True),
             complete, lambda: show_tools(wizard))


def backup(wizard):
    chosen = choose_native(wizard)
    if not chosen:
        return
    source = Path(chosen)
    back = lambda: show_tools(wizard)

    def loaded(document):
        parent = filedialog.askdirectory(parent=wizard.root, title='Choose backup parent folder')
        if not parent:
            back()
            return
        name = simpledialog.askstring('New backup folder', 'Enter a new folder name:', parent=wizard.root,
                                       initialvalue=f'{source.stem}-backup')
        if not name:
            back()
            return
        if name in ('.', '..') or Path(name).name != name or any(c in name for c in '<>:"/\\|?*'):
            messagebox.showerror('Invalid folder', 'Enter a single new folder name.', parent=wizard.root)
            back()
            return
        target = Path(parent) / name
        if not messagebox.askyesno('Back up selected pair?', f'{slot_label(source)}\n\n{source}\n\n'
                                  f'Create byte-identical copies in:\n{target}', parent=wizard.root):
            back()
            return
        run_task(wizard, 'Backing up native pair', lambda: backup_pair(document, target),
                 lambda folder: _result(wizard, 'Backup created', 'Both original files are unchanged.', folder),
                 back, cancellable=False)

    run_task(wizard, 'Checking native pair', lambda: open_native(source, require_metadata=True), loaded, back)


def mapped_document(source, mapping_path):
    document = open_native(Path(source))
    return readable_data(document.payload, load_mapping(Path(mapping_path)))
