"""Keep the Steam Advisor Python worker in player-controlled mode."""

import re


_POLL = re.compile(r"state|wait [0-9]{1,4}")


def _player_message(message):
    """Present the live adapter with player-controlled state after wire logging."""
    game = (message or {}).get("game_state")
    if not game:
        return message
    bridge = game.get("selfsts")
    if not isinstance(bridge, dict) or bridge.get("autoplay") is False:
        return message
    return {**message, "game_state": {**game, "selfsts": {**bridge, "autoplay": False}}}


def _player_controls(_message):
    return False


def install():
    """Apply process-local guards before the Steam worker starts reading state.

    Keep the normal human-following path and overlay recommendations. At the
    CommunicationMod pipe, allow only the exact state and wait poll commands.
    The Steam bridge separately controls its in-game shortcuts.
    """
    from sts_bridge import advisor, agent

    if advisor.autoplay is _player_controls:
        return

    send = agent.Link.send
    take = agent.Link._take

    def send_poll(link, command):
        if not isinstance(command, str) or _POLL.fullmatch(command) is None:
            raise RuntimeError(f"Blocked outbound command in player-controlled mode: {command!r}")
        return send(link, command)

    def take_player_state(link, item):
        return _player_message(take(link, item))

    agent.Link.send = send_poll
    agent.Link._take = take_player_state
    advisor.autoplay = _player_controls
