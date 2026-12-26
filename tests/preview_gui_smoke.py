"""Manual desktop smoke test; run with the viewer dependencies installed."""
import sys
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from base_preview import PreviewEntry
from preview_session import PreviewWindows


def main():
    root = tk.Tk()
    root.title('Viewer smoke test: original Tk window must remain responsive')
    manager = PreviewWindows(root)
    record = {'Name': 'Test base', 'GalacticAddress': '0x123456',
              'Objects': [{'ObjectID': '^F_FLOOR', 'Position': [0,0,0], 'Up': [0,1,0], 'At': [0,0,1]},
                          {'ObjectID': '^BASE_FLAG', 'Position': [4,0,0], 'Up': [0,1,0], 'At': [0,0,1]}]}
    entry = PreviewEntry(record, Path('test.nmsbase'))
    first = manager.open([entry], '')
    second = manager.open([entry, entry], '', lambda *args: None, 'Browse and Preview Bases')
    started = time.monotonic()
    failures = []
    messagebox.showerror = lambda *args, **kwargs: failures.append(args)

    def finish():
        manager.close()
        root.destroy()

    def check():
        if first.connected and second.connected:
            print('Both independent windows reported ready. Inspect them during the next five seconds.', flush=True)
            root.after(5000, finish)
        elif failures or time.monotonic() - started > 35:
            print('Viewer startup failed; main Tk event loop is still responsive.', flush=True)
            finish()
        else:
            root.after(100, check)

    root.after(100, check)
    root.mainloop()
    assert first.connected and second.connected, failures


if __name__ == '__main__':
    main()
