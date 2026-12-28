import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from .passive import install


class PassiveTest(unittest.TestCase):
    def setUp(self):
        class Link:
            def __init__(self):
                self.commands = []
                self.received = []

            def send(self, command):
                self.commands.append(command)

            def _take(self, message):
                self.received.append(message)
                return message

        bridge = ModuleType("sts_bridge")
        bridge.agent = SimpleNamespace(Link=Link)
        bridge.advisor = SimpleNamespace(autoplay=lambda message: True)
        self.advisor = bridge.advisor
        self.link = Link()
        with patch.dict(sys.modules, {"sts_bridge": bridge}):
            install()
            first_send, first_take = Link.send, Link._take
            install()
        self.assertIs(Link.send, first_send)
        self.assertIs(Link._take, first_take)

    def test_pipe_allows_only_state_and_wait_polls(self):
        allowed = ["state", "wait 1", "wait 9999"]
        for command in allowed:
            self.link.send(command)
        for command in ("play 1 0", "choose 0", "confirm", "proceed", "end", "potion use 0",
                        "click Left 1080 700", "start ironclad 20 1", "key F9", "key F10",
                        "state extra", "wait -1", "wait 10000", "state\nend", "wait 1\r\nend",
                        "state\n", "", None):
            with self.subTest(command=command), self.assertRaisesRegex(RuntimeError, "Blocked outbound"):
                self.link.send(command)
        self.assertEqual(self.link.commands, allowed)

    def test_autoplay_signals_leave_live_state_and_advice_intact(self):
        for flag in (True, False, "on", None):
            with self.subTest(flag=flag):
                wire = {
                    "game_state": {
                        "floor": 7,
                        "selfsts": {"autoplay": flag, "idle": True, "marks": {"seq": 4}},
                    },
                    "available_commands": ["choose"],
                }
                state = self.link._take(wire)
                self.assertIs(state["game_state"]["selfsts"]["autoplay"], False)
                self.assertEqual(state["game_state"]["selfsts"]["marks"], {"seq": 4})
                self.assertEqual(state["game_state"]["floor"], 7)
                self.assertEqual(state["available_commands"], ["choose"])
                self.assertIs(self.link.received[-1], wire)
                self.assertIs(wire["game_state"]["selfsts"]["autoplay"], flag)
                self.assertFalse(self.advisor.autoplay(wire))

    def test_disconnect_menu_and_missing_mode_remain_player_controlled(self):
        for message in (None, {"in_game": False}, {"game_state": {"floor": 7}}):
            with self.subTest(message=message):
                self.assertIs(self.link._take(message), message)
                self.assertFalse(self.advisor.autoplay(message))


if __name__ == "__main__":
    unittest.main()
