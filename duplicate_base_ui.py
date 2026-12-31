"""Tk workflow for duplicate-base review and copy-only repair."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from duplicate_base_repair import (analyze_gamesave, repair_gamesave,
                                   write_analysis_reports, write_repair_outputs)
from preferences import DUPE_REPAIR_FOLDER, GAMESAVES
from replicator import ReplicationError, load_json
from base_preview import PreviewEntry


class DuplicateBaseUI:
    def __init__(self, wizard):
        self.wizard = wizard
        self.root = wizard.root
        self.source_path = None
        self.source_hash = None
        self.data = None
        self.findings = []
        self.keep_by_group = {}
        self.native_input = None

    def open(self):
        self.wizard.page("Duplicate Base Detection and Repair",
                         "Analyze a gamesave, review duplicate candidates, and create a repaired copy. The selected source is never overwritten.")
        row = ttk.Frame(self.wizard.body)
        row.pack(fill="x")
        self.path_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.path_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self.browse).pack(side="left", padx=(8, 0))
        self.status = ttk.Label(self.wizard.body, text="Select a JSON or native Steam gamesave copy. Repairs create readable JSON.", wraplength=660)
        self.status.pack(anchor="w", pady=(8, 8))

        columns = ("context", "classification", "risk", "members", "keeper", "repair")
        tree_panel = ttk.Frame(self.wizard.body)
        tree_panel.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_panel, columns=columns, show="headings", height=10,
                                 selectmode="browse")
        scrollbar = ttk.Scrollbar(tree_panel, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        headings = {"context": "Context", "classification": "Finding", "risk": "Risk",
                    "members": "Records", "keeper": "Suggested keeper", "repair": "Selected"}
        widths = {"context": 120, "classification": 155, "risk": 115,
                  "members": 220, "keeper": 115, "repair": 65}
        for key in columns:
            self.tree.heading(key, text=headings[key])
            self.tree.column(key, width=widths[key], anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.detail = tk.Text(self.wizard.body, height=5, wrap="word", state="disabled")
        self.detail.pack(fill="x", pady=(8, 0))
        self.tree.bind("<<TreeviewSelect>>", self.show_detail)
        self.tree.bind("<Double-1>", lambda _event: self.review_selected())

        actions = ttk.Frame(self.wizard.body)
        actions.pack(fill="x", pady=(8, 0))
        ttk.Button(actions, text="Analyze gamesave", command=self.analyze).pack(side="left")
        ttk.Button(actions, text="Review / select keeper", command=self.review_selected).pack(side="left", padx=6)
        ttk.Button(actions, text="Select all recommended", command=self.select_recommended).pack(side="left")
        ttk.Button(actions, text="Clear repair selections", command=self.clear_selections).pack(side="left", padx=6)
        ttk.Button(actions, text="Create repaired copy", command=self.repair).pack(side="right")
        ttk.Button(self.wizard.body, text='Preview Records in Highlighted Group', command=self.preview_selected).pack(anchor='w')
        self.wizard.navigation(self.wizard.show_workflow, back_label="Return to Workflows")

    def preview_selected(self):
        index = self._selected_index()
        if index is None:
            messagebox.showinfo('Choose a finding', 'Highlight a finding to preview its records.', parent=self.root)
            return
        finding = self.findings[index]
        entries = [PreviewEntry(member.record, self.source_path, 'native' if self.source_path.suffix.casefold() == '.hg' else 'gamesave',
                                (member.context, 'PlayerStateData', 'PersistentPlayerBases', member.index))
                   for member in finding.members
                   if isinstance(member.record, dict) and isinstance(member.record.get('Objects'), list)]
        self.wizard.open_previews(entries, title='Duplicate Base Records')

    def browse(self):
        initial = self.wizard.preferences.folder(GAMESAVES)
        path = filedialog.askopenfilename(parent=self.root, title="Choose gamesave JSON or native Steam copy",
                                          filetypes=[("Gamesave JSON", "*.json"), ("Native Steam copy", "save*.hg")],
                                          initialdir=initial or None)
        if path:
            self.path_var.set(path)
            self.source_path = Path(path).resolve()

    def analyze(self):
        try:
            path = Path(self.path_var.get().strip()).resolve()
            if not path.is_file() or path.suffix.casefold() not in ('.json', '.hg'):
                raise ReplicationError('Choose an existing gamesave JSON or native Steam copy.')
            self.native_input = None
            if path.suffix.casefold() == '.hg':
                from native_gamesave_ui import choose_mapping
                from gamesave_input import load_native_input
                mapping = choose_mapping(self.wizard, path)
                if not mapping:
                    return
                self.root.configure(cursor='watch')
                self.root.update_idletasks()
                self.native_input = load_native_input(path, Path(mapping))
                self.finish_analysis(path, self.native_input.document.data, self.native_input.data)
            else:
                self.finish_analysis(path, path.read_bytes(), load_json(path))
        except (OSError, ValueError, TypeError, ReplicationError) as exc:
            messagebox.showerror('Could not analyze gamesave', str(exc), parent=self.root)
        finally:
            self.root.configure(cursor='')

    def finish_analysis(self, path, raw, data):
        self.findings = analyze_gamesave(data)
        self.source_path, self.source_hash, self.data = path, hashlib.sha256(raw).hexdigest(), data
        self.keep_by_group = {}
        self.wizard.preferences.remember(GAMESAVES, path.parent)
        output_dir = Path(self.wizard.preferences.folder(DUPE_REPAIR_FOLDER) or path.parent)
        csv_path, md_path = write_analysis_reports(self.findings, path, output_dir, self.source_hash)
        for item in self.tree.get_children():
            self.tree.delete(item)
        for index, finding in enumerate(self.findings):
            members = ', '.join(f'{m.index}: {m.record.get("Name") or "(unnamed)"}' for m in finding.members)
            keeper = '-' if finding.recommended_keeper is None else str(finding.recommended_keeper)
            self.tree.insert('', 'end', iid=str(index), values=(finding.context, finding.classification,
                              finding.risk, members, keeper, 'No'))
        self.status.configure(text=f'Found {len(self.findings)} finding group(s). Analysis reports saved: {csv_path.name} and {md_path.name}')

    def _selected_index(self):
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def show_detail(self, _event=None):
        index = self._selected_index()
        if index is None or index >= len(self.findings):
            return
        finding = self.findings[index]
        lines = [f"{finding.classification} | {finding.context} | {finding.risk}", finding.recommendation, ""]
        for member in finding.members:
            record = member.record
            owner = record.get("Owner") if isinstance(record.get("Owner"), dict) else {}
            lines.append(f"Index {member.index}: {record.get('Name') or '(unnamed)'} | "
                         f"Owner UID: {owner.get('UID', '(missing)')} | RID: {record.get('RID') or '(blank)'} | "
                         f"Objects: {len(record.get('Objects', [])) if isinstance(record.get('Objects'), list) else 'invalid'} | "
                         f"Timestamp: {record.get('LastUpdateTimestamp', '(missing)')}")
        if finding.recommended_keeper is not None:
            lines.append(f"Suggested keeper: array index {finding.recommended_keeper}")
        self._set_detail("\n".join(lines))

    def _set_detail(self, value):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", value)
        self.detail.configure(state="disabled")

    def review_selected(self):
        index = self._selected_index()
        if index is None:
            messagebox.showinfo("Select a finding", "Choose a finding group first.", parent=self.root)
            return
        finding = self.findings[index]
        if not finding.repair_eligible:
            messagebox.showinfo("Read-only finding", finding.recommendation, parent=self.root)
            return
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Review {finding.group_id}")
        dialog.transient(self.root)
        dialog.grab_set()
        ttk.Label(dialog, text=f"{finding.classification} — choose the record to keep.",
                  wraplength=520).pack(anchor="w", padx=14, pady=(14, 8))
        options = []
        for member in finding.members:
            record = member.record
            objects = len(record.get("Objects", [])) if isinstance(record.get("Objects"), list) else "invalid"
            name = record.get("Name") or "(unnamed)"
            options.append((member.index, f"Index {member.index} | {name} | {objects} objects | "
                            f"timestamp {record.get('LastUpdateTimestamp', 'unknown')}"))
        current = self.keep_by_group.get(finding.group_id, finding.recommended_keeper)
        choice = tk.IntVar(value=current if current is not None else options[0][0])
        for idx, label in options:
            ttk.Radiobutton(dialog, text=label, variable=choice, value=idx).pack(anchor="w", padx=20, pady=2)
        ttk.Label(dialog, text="The repair removes every other record in this group from the output copy.",
                  wraplength=520).pack(anchor="w", padx=14, pady=8)

        def approve():
            self.keep_by_group[finding.group_id] = choice.get()
            self._refresh_row(index)
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.pack(fill="x", padx=14, pady=(4, 14))
        ttk.Button(buttons, text="Select for repair", command=approve).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="right", padx=8)
        def preview():
            member = next(m for m in finding.members if m.index == choice.get())
            self.wizard.preview_base(member.record, self.source_path,
                                     path=(member.context, 'PlayerStateData', 'PersistentPlayerBases', member.index))
        ttk.Button(buttons, text='Preview Base', command=preview).pack(side='left')

    def _refresh_row(self, index):
        finding = self.findings[index]
        values = list(self.tree.item(str(index), "values"))
        values[5] = "Yes" if finding.group_id in self.keep_by_group else "No"
        self.tree.item(str(index), values=values)

    def select_recommended(self):
        for index, finding in enumerate(self.findings):
            if finding.repair_eligible and finding.recommended_keeper is not None:
                self.keep_by_group[finding.group_id] = finding.recommended_keeper
                self._refresh_row(index)

    def clear_selections(self):
        self.keep_by_group.clear()
        for index in range(len(self.findings)):
            self._refresh_row(index)

    def repair(self):
        if self.data is None or self.source_path is None:
            messagebox.showinfo("Analyze first", "Analyze a gamesave before creating a repaired copy.", parent=self.root)
            return
        if not self.keep_by_group:
            messagebox.showinfo("Select findings", "Select at least one eligible finding for repair.", parent=self.root)
            return
        approved = [finding for finding in self.findings if finding.group_id in self.keep_by_group]
        removal_count = sum(len(finding.members) - 1 for finding in approved)
        details = "\n".join(
            f"• {finding.context} / {finding.classification}: keep index "
            f"{self.keep_by_group[finding.group_id]} ({finding.members[0].record.get('Name') or '(unnamed)'})"
            for finding in approved[:6])
        if len(approved) > 6:
            details += f"\n…plus {len(approved) - 6} more group(s)"
        message = (f"Create a repaired copy for {len(approved)} approved finding group(s), "
                   f"removing {removal_count} record(s)?\n\n{details}\n\n"
                   "The source file will not be overwritten. Teleporter endpoints will remain unchanged.")
        if not messagebox.askyesno("Confirm repair", message, parent=self.root):
            return
        try:
            if self.native_input is not None:
                self.native_input.recheck()
            output, removed = repair_gamesave(self.data, self.source_path, self.source_hash, self.keep_by_group)
            output_dir = Path(self.wizard.preferences.folder(DUPE_REPAIR_FOLDER) or self.source_path.parent)
            save_path, archive_path = write_repair_outputs(output, removed, self.source_path, output_dir)
            self.status.configure(text=f"Repaired copy: {save_path}\nRemoved-record archive: {archive_path}")
            self.wizard.folder_buttons([save_path.parent])
            messagebox.showinfo("Repair copy created", f"Repaired gamesave:\n{save_path}\n\n"
                                f"Removed records archive:\n{archive_path}", parent=self.root)
        except (OSError, ValueError, TypeError, ReplicationError) as exc:
            messagebox.showerror("Repair was not written", str(exc), parent=self.root)

