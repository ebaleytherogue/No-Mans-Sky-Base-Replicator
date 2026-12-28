"""Validate the actual local IPC protocol with a simulated viewer subprocess."""
from multiprocessing.connection import Client
import os
from pathlib import Path
from queue import Empty
from unittest.mock import Mock, patch
import unittest

from base_preview import PreviewEntry, REPLICATE
from preview_session import Session, activate_foreground, allow_foreground, receive, send


class PreviewSessionTests(unittest.TestCase):
    def test_only_selected_geometry_and_allowed_handoff_cross_local_pipe(self):
        process = Mock()
        process.poll.return_value = 0
        entries = [
            PreviewEntry({'Name':'First','GalacticAddress':'0x1','Objects':[]},Path('first.nmsbase')),
            PreviewEntry({'Name':'Second','GalacticAddress':'0x2','Owner':{'UID':'local'},
                          'Objects':[{'ObjectID':'^BASE_FLAG','Position':[0,0,0]}]},Path('second.nmsbase')),
        ]
        with patch('preview_session.subprocess.Popen', return_value=process) as launch:
            session = Session(None, entries, '', Mock(), 'Explorer')
        self.addCleanup(session.close)
        family, address, key = launch.call_args.args[0][-3:]
        with Client(address, family=family, authkey=bytes.fromhex(key)) as connection:
            initial = receive(connection)
            self.assertEqual(initial['parent_pid'], os.getpid())
            self.assertEqual(len(initial['entries']), 2)
            self.assertNotIn('record', initial['entries'][1])
            self.assertNotIn('local', str(initial))
            send(connection, {'kind':'ready'})
            send(connection, {'kind':'select','index':1})
            result = receive(connection)
            self.assertEqual(result['index'], 1)
            self.assertIn('Second', result['html'])
            self.assertNotIn('First', result['html'])
            self.assertNotIn('local', result['html'])
            self.assertIn('UID: local', result['details'])
            send(connection, {'kind':'handoff','index':0,'action':'invalid'})
            send(connection, {'kind':'handoff','index':1,'action':REPLICATE})
            events = [session.messages.get(timeout=2) for _ in range(3)]
            self.assertEqual(events[0][0], 'connected')
            self.assertEqual(events[1][0], 'ready')
            self.assertEqual(events[2], ('handoff',(entries[1], REPLICATE)))
            with self.assertRaises(Empty):
                session.messages.get_nowait()

    def test_companion_pipe_separate_from_explorer_workflows(self):
        process = Mock()
        process.poll.return_value = 0
        entry = PreviewEntry({'Name':'Test','GalacticAddress':'0x1','Objects':[]}, Path('test.nmsbase'))
        for enabled in (True, False):
            with patch('preview_session.subprocess.Popen', return_value=process) as launch:
                session = Session(None, [entry], '', None, 'Single preview', Mock() if enabled else None)
            self.addCleanup(session.close)
            family, address, key = launch.call_args.args[0][-3:]
            with Client(address, family=family, authkey=bytes.fromhex(key)) as connection:
                initial = receive(connection)
                self.assertEqual(initial['companion'], enabled)
                self.assertFalse(initial['handoff'])
                self.assertEqual(initial['entries'][0]['actions'], [])
                send(connection, {'kind':'companion','index':-1})
                send(connection, {'kind':'companion','index':True})
                send(connection, {'kind':'handoff','index':0,'action':REPLICATE})
                send(connection, {'kind':'companion','index':0})
                send(connection, {'kind':'ready'})
                self.assertEqual(session.messages.get(timeout=2)[0], 'connected')
                if enabled:
                    self.assertEqual(session.messages.get(timeout=2), ('companion', entry))
                self.assertEqual(session.messages.get(timeout=2)[0], 'ready')
                with self.assertRaises(Empty):
                    session.messages.get_nowait()

    def test_windows_native_focus_uses_specific_process_and_top_level_handle(self):
        user32 = Mock()
        user32.AllowSetForegroundWindow.return_value = 1
        user32.GetAncestor.return_value = 456
        user32.SetForegroundWindow.return_value = 1
        with patch('preview_session.os.name', 'nt'), \
                patch('preview_session.ctypes.windll', create=True, user32=user32):
            self.assertTrue(allow_foreground(123))
            self.assertTrue(activate_foreground(789))
        user32.AllowSetForegroundWindow.assert_called_once_with(123)
        user32.GetAncestor.assert_called_once_with(789, 2)
        user32.SetForegroundWindow.assert_called_once_with(456)

    def test_return_to_viewer_grants_foreground_before_sending_raise(self):
        session = Session.__new__(Session)
        session.closed = False
        session.process = Mock(pid=123)
        session.process.poll.return_value = None
        session.outgoing = Mock()
        with patch('preview_session.allow_foreground') as grant:
            session.outgoing.put.side_effect = lambda message: grant.assert_called_once_with(123)
            session.raise_()
        session.outgoing.put.assert_called_once_with({'kind': 'raise'})

    def test_viewer_grants_parent_foreground_before_sending_handoff(self):
        try:
            from preview_window import PreviewWindow
        except ImportError:
            self.skipTest('Qt WebEngine is not installed')
        viewer = Mock(current=0, entries=[{'actions': [REPLICATE]}], parent_pid=123)
        viewer.actions.currentText.return_value = REPLICATE
        with patch('preview_window.allow_foreground') as grant, patch('preview_window.send') as transmit:
            transmit.side_effect = lambda *args: grant.assert_called_once_with(123)
            PreviewWindow.send_selected(viewer)
        transmit.assert_called_once_with(viewer.conn, {'kind': 'handoff', 'index': 0, 'action': REPLICATE})


if __name__ == '__main__':
    unittest.main()
