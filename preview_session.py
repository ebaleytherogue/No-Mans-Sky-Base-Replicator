"""Launch the local, isolated Qt viewer and keep all workflow state in Tk."""
import json
import importlib.util
import ctypes
from ctypes import wintypes
from multiprocessing.connection import Listener
import os
from pathlib import Path
from queue import Empty, Queue
import secrets
import subprocess
import sys
from threading import Thread
import time

from base_preview import DISPLAY_MODE, REMEMBER_DISPLAY, display_preferences, metadata, render_preview
from tkinter import messagebox

LIMIT = 64 * 1024 * 1024


def allow_foreground(process_id):
    """Pass Windows foreground activation permission to the other app process."""
    if os.name != 'nt' or not process_id:
        return False
    try:
        grant = ctypes.windll.user32.AllowSetForegroundWindow
        grant.argtypes = [wintypes.DWORD]
        grant.restype = wintypes.BOOL
        return bool(grant(process_id))
    except (AttributeError, OSError):
        return False


def activate_foreground(window_id):
    """Activate a native top-level window (Tk's widget HWND may be a child)."""
    if os.name != 'nt':
        return False
    try:
        user32 = ctypes.windll.user32
        ancestor = user32.GetAncestor
        ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
        ancestor.restype = wintypes.HWND
        activate = user32.SetForegroundWindow
        activate.argtypes = [wintypes.HWND]
        activate.restype = wintypes.BOOL
        return bool(activate(ancestor(window_id, 2) or window_id))  # GA_ROOT
    except (AttributeError, OSError):
        return False


def send(connection, value):
    connection.send_bytes(json.dumps(value, ensure_ascii=True).encode('utf-8'))


def receive(connection):
    return json.loads(connection.recv_bytes(LIMIT))


class Session:
    def __init__(self, manager, entries, model_folder, handoff, title, companion=None):
        self.manager, self.entries, self.handoff = manager, entries, handoff
        self.model_folder, self.title = model_folder, title
        self.companion = companion
        self.display = dict(manager.display) if manager is not None else display_preferences({})
        self.messages = Queue()
        self.outgoing = Queue()
        self.connected = False
        self.closed = False
        self.started = time.monotonic()
        key = secrets.token_bytes(32)
        # Local OS pipe/socket only; no TCP server, disk export or browser navigation.
        family = 'AF_PIPE' if os.name == 'nt' else 'AF_UNIX'
        address = r'\\.\pipe\LOCAL\nms-preview-' + secrets.token_hex(16) if os.name == 'nt' else None
        self.listener = Listener(address=address, family=family, authkey=key)
        command = [sys.executable]
        if not getattr(sys, 'frozen', False):
            command.append(str(Path(__file__).with_name('wizard.py')))
        command += ['--preview-child', family, self.listener.address, key.hex()]
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL,
                                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        except OSError:
            self.listener.close()
            raise
        Thread(target=self.serve, daemon=True).start()

    def serve(self):
        try:
            with self.listener.accept() as conn:
                self.messages.put(('connected', None))
                send(conn, {'title': self.title, 'handoff': self.handoff is not None,
                            'parent_pid': os.getpid(), 'companion': self.companion is not None,
                            'display': self.display,
                            'entries': [{'label': e.label, 'search': e.label + ' ' + str(e.source)
                                         + ' ' + str(e.record.get('GalacticAddress','')),
                                         'actions': list(e.actions) if self.handoff else []}
                                        for e in self.entries]})
                while not self.closed:
                    if conn.poll(.05):
                        request = receive(conn)
                        if not isinstance(request, dict):
                            continue
                        index = request.get('index')
                        kind = request.get('kind')
                        if type(index) is int and 0 <= index < len(self.entries):
                            entry = self.entries[index]
                            if kind == 'select':
                                try:
                                    html, payload = render_preview(entry.record, entry.label, self.model_folder)
                                    send(conn, {'kind': 'preview', 'index': index, 'html': html,
                                                'details': metadata(entry) + f"\nModel coverage: {payload['coverage']} of {payload['total']} objects",
                                                'status': f"{payload['total']} saved entries | {payload['coverage']} usable model matches"})
                                except (OSError, ValueError, TypeError, RecursionError) as exc:
                                    send(conn, {'kind': 'error', 'index': index, 'details': str(exc)})
                            elif kind == 'handoff' and self.handoff and request.get('action') in entry.actions:
                                self.messages.put(('handoff', (entry, request['action'])))
                            elif kind == 'companion' and self.companion:
                                self.messages.put(('companion', entry))
                        elif kind == 'display' and type(request.get(REMEMBER_DISPLAY)) is bool and request.get(DISPLAY_MODE) in ('points', 'shapes'):
                            self.messages.put(('display', display_preferences(request)))
                        elif kind == 'ready':
                            self.messages.put(('ready', None))
                    try:
                        command = self.outgoing.get_nowait()
                    except Empty:
                        continue
                    send(conn, command)
        except (OSError, EOFError, ValueError, TypeError):
            pass
        finally:
            self.listener.close()

    def raise_(self):
        if self.closed or self.process.poll() is not None:
            return
        # The main app owns foreground focus after a canceled workflow dialog.
        allow_foreground(self.process.pid)
        self.outgoing.put({'kind': 'raise'})

    def activateWindow(self):
        self.raise_()

    def close(self):
        self.closed = True
        if self.process.poll() is None:
            self.process.terminate()
        try:
            self.listener.close()
        except OSError:
            pass


class PreviewWindows:
    def __init__(self, root, preferences=None):
        self.root = root
        self.preferences = preferences
        self.display = display_preferences(preferences.values if preferences is not None else {})
        self.sessions = []
        self.timer = root.after(100, self.tick)

    def open(self, entries, model_folder, handoff=None, title='3D Base Viewer', companion=None):
        if importlib.util.find_spec('PySide6') is None:
            raise ImportError('PySide6 is not installed in this Python environment.')
        session = Session(self, entries, model_folder, handoff, title, companion)
        self.sessions.append(session)
        return session

    def change_display(self, session, value):
        if value != self.display:
            if self.preferences is not None and not self.preferences.update(value):
                session.outgoing.put({'kind': 'display', 'display': self.display})
                return
            self.display = value
            for other in self.sessions:
                other.outgoing.put({'kind': 'display', 'display': self.display})
        else:
            # Acknowledge even an unchanged value so concurrent updates from
            # multiple viewers converge on the last preference handled by Tk.
            session.outgoing.put({'kind': 'display', 'display': self.display})

    def tick(self):
        self.timer = None
        for session in self.sessions[:]:
            try:
                while True:
                    kind, value = session.messages.get_nowait()
                    if kind == 'ready':
                        session.connected = True
                    elif kind == 'handoff':
                        session.handoff(*value, session)
                    elif kind == 'companion':
                        session.companion(value, session)
                    elif kind == 'display':
                        self.change_display(session, value)
            except Empty:
                pass
            if session.process.poll() is not None or (not session.connected and time.monotonic() - session.started > 30):
                session.close()
                self.sessions.remove(session)
                if not session.connected or session.process.returncode not in (0, None):
                    messagebox.showerror('3D viewer unavailable',
                                         'The embedded viewer could not start or stopped unexpectedly. '
                                         'Check the PySide6/Qt WebEngine installation. Your workflow and source files are unchanged.',
                                         parent=self.root)
        self.timer = self.root.after(100, self.tick)

    def close(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        for session in self.sessions:
            session.close()
        self.sessions.clear()
