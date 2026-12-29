import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, call, mock_open, patch

CONFIG = {
    "tautulli_url": "https://monitor.invalid",
    "tautulli_api_key": "test",
    "plex_url": "https://plex.invalid",
    "allowed_users": ["alice", "bob"],
}
with patch("builtins.open", mock_open(read_data=json.dumps(CONFIG))):
    import plex2dlna as app


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.effects = Mock()
        self.session = {
            "username": "alice", "full_title": "Fixture", "file": "fixture.mkv",
            "bif_thumb": "/library/parts/432/indexes/sd/10",
        }
        for name in ("terminate_session", "mark_watched", "play_on_tv", "show_message",
                     "get_activity", "resolve_to_ip"):
            replacement = getattr(self.effects, name)
            guard = patch.object(app, name, replacement)
            guard.start()
            self.addCleanup(guard.stop)
        self.effects.resolve_to_ip.side_effect = lambda url: url

    def execute(self, sessions, *args):
        self.effects.get_activity.return_value = {"sessions": sessions}
        with patch.object(sys, "argv", ["plex2dlna.py", *args]), redirect_stdout(io.StringIO()):
            app.main()

    def assert_rejected(self, sessions, reason, *args):
        with self.assertRaises(SystemExit) as raised:
            self.execute(sessions, *args)
        self.assertEqual(raised.exception.code, 1)
        self.assertIn(reason, self.effects.show_message.call_args[0][0])
        self.effects.resolve_to_ip.assert_not_called()
        self.assert_no_transfer()

    def assert_no_transfer(self):
        self.effects.terminate_session.assert_not_called()
        self.effects.mark_watched.assert_not_called()
        self.effects.play_on_tv.assert_not_called()

    def test_empty(self):
        self.assert_rejected([], "No active")

    def test_no_allowed_user(self):
        self.assert_rejected([{"username": "guest"}], "No streams for allowed users")

    def test_two_sessions_of_the_same_user(self):
        self.assert_rejected([self.session, dict(self.session)], "Multiple allowed")

    def test_two_allowed_users(self):
        self.assert_rejected([self.session, {"username": "guest"}, {"username": "bob"}],
                             "Multiple allowed")

    def test_debug_does_not_pick_a_winner(self):
        self.assert_rejected([self.session, {"username": "bob"}], "Multiple allowed", "--debug")

    def test_debug_does_not_transfer_a_unique_session(self):
        self.execute([self.session], "--debug")
        self.assert_no_transfer()

    def test_unique_after_filtering_keeps_the_transfer_order(self):
        self.execute([{"username": "guest"}, self.session])
        self.assertEqual(self.effects.mock_calls[-3:], [
            call.terminate_session(self.session),
            call.mark_watched(self.session),
            call.play_on_tv("https://plex.invalid/library/parts/432/file.mkv",
                            title="Fixture", mime_type="video/x-matroska"),
        ])
