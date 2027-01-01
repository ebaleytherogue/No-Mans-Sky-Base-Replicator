"""Read-only embedded Qt viewer in an isolated companion process."""
from html import escape
import json
from multiprocessing.connection import Client
from PySide6.QtCore import QBuffer, QIODevice, Qt, QUrl, QTimer, Signal
from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor,
                                     QWebEngineUrlRequestJob, QWebEngineUrlScheme,
                                     QWebEngineUrlSchemeHandler)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QPushButton, QSplitter, QTextEdit,
                               QVBoxLayout, QWidget)

from preview_session import activate_foreground, allow_foreground, receive, send
from base_preview import DISPLAY_MODE, REMEMBER_DISPLAY, display_preferences

SCHEME = b'nms-preview'
VIEWER = QUrl('nms-preview://viewer/index.html')


class ViewerRequests(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, request):
        if request.requestUrl() != VIEWER:
            request.block(True)


class ViewerContent(QWebEngineUrlSchemeHandler):
    def __init__(self, parent):
        super().__init__(parent)
        self.html = b'<!doctype html><title>Choose a base</title><p>Choose a base to preview.</p>'

    def requestStarted(self, job):
        if job.requestUrl() != VIEWER:
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        buffer = QBuffer(job)
        buffer.setData(self.html)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(b'text/html', buffer)


class ViewerPage(QWebEnginePage):
    display_changed = Signal(bool, str)

    def javaScriptConsoleMessage(self, level, message, line, source):
        # Only the trusted local viewer can navigate or execute script. Accept
        # three fixed messages, not paths, arbitrary commands or base data.
        states = {'NMS_DISPLAY:off': (False, 'points'),
                  'NMS_DISPLAY:points': (True, 'points'),
                  'NMS_DISPLAY:shapes': (True, 'shapes')}
        if message in states and self.url() == VIEWER:
            self.display_changed.emit(*states[message])
        else:
            super().javaScriptConsoleMessage(level, message, line, source)

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        return is_main_frame and url == VIEWER

    def createWindow(self, window_type):
        return None


class PreviewWindow(QMainWindow):
    def __init__(self, conn, entries, handoff=False, title='3D Base Viewer', parent_pid=None, companion=False, display=None):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f'NMS Base Replicator — {title}')
        self.resize(1370 if handoff else 1040, 780)
        self.setMinimumSize(650, 410)
        self.entries = entries
        self.conn = conn
        self.handoff = handoff
        self.parent_pid = parent_pid
        self.current = None
        self.display = display_preferences(display or {})
        self.companion_button = None
        # Off-the-record profile parented to the application, explicitly block all other requests.
        self.profile = QWebEngineProfile(QApplication.instance())
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        self.requests = ViewerRequests(self.profile)
        self.profile.setUrlRequestInterceptor(self.requests)
        self.content = ViewerContent(self.profile)
        self.profile.installUrlSchemeHandler(SCHEME, self.content)
        self.profile.downloadRequested.connect(lambda request: request.cancel())
        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.page = ViewerPage(self.profile, self.view)
        self.page.display_changed.connect(self.change_display)
        self.view.setPage(self.page)
        self.view.loadFinished.connect(self.loaded)
        self.destroyed.connect(self.profile.deleteLater)
        if handoff or title == 'Browse and Preview Bases' or len(entries) > 1:
            split = QSplitter(Qt.Orientation.Horizontal)
            left = QWidget()
            layout = QVBoxLayout(left)
            self.filter = QLineEdit()
            self.filter.setPlaceholderText('Filter bases by name, address, or filename…')
            self.filter.textChanged.connect(self.filter_items)
            layout.addWidget(self.filter)
            self.list = QListWidget()
            for i, entry in enumerate(entries):
                item = QListWidgetItem(entry['label'])
                item.setData(Qt.ItemDataRole.UserRole, i)
                self.list.addItem(item)
            self.list.currentItemChanged.connect(self.choose)
            layout.addWidget(self.list, 2)
            self.details = QTextEdit()
            self.details.setReadOnly(True)
            layout.addWidget(self.details, 1)
            if handoff:
                self.actions = QComboBox()
                self.send = QPushButton('Send Base to Workflow…')
                self.send.setEnabled(False)
                self.send.clicked.connect(self.send_selected)
                layout.addWidget(self.actions)
                layout.addWidget(self.send)
            if companion:
                layout.addWidget(self.make_companion_button())
            split.addWidget(left)
            split.addWidget(self.view)
            split.setSizes([350, 1020])
            split.setStretchFactor(1, 1)
            self.setCentralWidget(split)
            if entries:
                self.list.setCurrentRow(0)
        else:
            if companion:
                panel = QWidget()
                layout = QVBoxLayout(panel)
                layout.addWidget(self.view, 1)
                layout.addWidget(self.make_companion_button())
                self.setCentralWidget(panel)
            else:
                self.setCentralWidget(self.view)
            if entries:
                self.show_entry(0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(50)

    def loaded(self, ok):
        if not ok:
            self.statusBar().showMessage('Preview could not load. Close and reopen this window.')
        else:
            self.sync_display()

    def sync_display(self):
        self.page.runJavaScript('if(typeof applyDisplayPreference==="function")applyDisplayPreference('
                                + json.dumps(self.display) + ')')

    def change_display(self, remember, mode):
        self.display = display_preferences({REMEMBER_DISPLAY: remember, DISPLAY_MODE: mode})
        try:
            send(self.conn, {'kind': 'display', **self.display})
        except (OSError, EOFError):
            self.close()

    def filter_items(self, text):
        needle = text.strip().casefold()
        for index, entry in enumerate(self.entries):
            item = self.list.item(index)
            item.setHidden(needle not in entry['search'].casefold())
        item = self.list.currentItem()
        if item and item.isHidden():
            self.list.setCurrentRow(-1)
        if self.list.currentItem() is None:
            for index in range(self.list.count()):
                if not self.list.item(index).isHidden():
                    self.list.setCurrentRow(index)
                    break

    def choose(self, item, previous=None):
        if item is None or item.isHidden():
            self.current = None
            self.details.clear()
            if self.companion_button is not None:
                self.companion_button.setEnabled(False)
            if self.handoff:
                self.actions.clear()
                self.actions.setEnabled(False)
                self.send.setEnabled(False)
            self.content.html = b'<!doctype html><p>No matching base selected.</p>'
            self.view.load(VIEWER)
            return
        index = item.data(Qt.ItemDataRole.UserRole)
        entry = self.entries[index]
        self.show_entry(index)
        if self.handoff:
            self.actions.clear()
            self.actions.addItems(entry['actions'])
            self.send.setEnabled(bool(entry['actions']))
            self.actions.setEnabled(bool(entry['actions']))
            self.send.setToolTip('Send the selected base to a compatible workflow.' if entry['actions'] else
                                 'No compatible workflow is available for this selection. Reopen the source if validation is required.')

    def show_entry(self, index):
        self.current = index
        if self.companion_button is not None:
            self.companion_button.setEnabled(True)
        if hasattr(self, 'details'):
            self.details.setPlainText('Loading preview…')
        self.statusBar().showMessage('Loading preview…')
        self.content.html = b'<!doctype html><p>Loading preview...</p>'
        self.view.load(VIEWER)
        try:
            send(self.conn, {'kind': 'select', 'index': index})
        except (OSError, EOFError):
            self.close()

    def poll(self):
        try:
            while self.conn.poll():
                message = receive(self.conn)
                if message.get('kind') == 'raise':
                    if self.isMinimized():
                        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
                    self.raise_()
                    self.activateWindow()
                    activate_foreground(int(self.winId()))
                elif message.get('kind') == 'display':
                    self.display = display_preferences(message['display'])
                    self.sync_display()
                elif message.get('index') == self.current:
                    if message.get('kind') == 'preview':
                        self.content.html = message['html'].replace(
                            '/*DISPLAY_PREF*/null', json.dumps(self.display), 1).encode('utf-8')
                        self.statusBar().showMessage(message['status'])
                    elif message.get('kind') == 'error':
                        self.content.html = ('<!doctype html><p>' + escape(message['details']) + '</p>').encode('utf-8')
                        self.statusBar().showMessage('This base could not be rendered.')
                    else:
                        continue
                    if hasattr(self, 'details'):
                        self.details.setPlainText(message['details'])
                    self.view.load(VIEWER)
        except (OSError, EOFError, ValueError):
            self.close()

    def make_companion_button(self):
        self.companion_button = QPushButton('Send Base to NMS 3D Base Aligner')
        self.companion_button.setEnabled(False)
        self.companion_button.clicked.connect(self.send_companion)
        return self.companion_button

    def send_companion(self):
        if self.current is not None:
            try:
                allow_foreground(self.parent_pid)
                send(self.conn, {'kind': 'companion', 'index': self.current})
            except (OSError, EOFError):
                self.close()

    def send_selected(self):
        if self.current is not None and self.actions.currentText() in self.entries[self.current]['actions']:
            try:
                # Grant permission while this viewer still owns the user's click.
                allow_foreground(self.parent_pid)
                send(self.conn, {'kind': 'handoff', 'index': self.current, 'action': self.actions.currentText()})
            except (OSError, EOFError):
                self.close()


def main(family, address, key):
    with Client(address, family=family, authkey=bytes.fromhex(key)) as conn:
        initial = receive(conn)
        scheme = QWebEngineUrlScheme(SCHEME)
        scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
        QWebEngineUrlScheme.registerScheme(scheme)
        app = QApplication(['NMS Base Replicator Viewer'])
        window = PreviewWindow(conn, initial['entries'], initial['handoff'], initial['title'], initial['parent_pid'],
                               initial.get('companion', False), initial.get('display'))
        window.show()
        send(conn, {'kind': 'ready'})
        return app.exec()
