"""Whether a turn may bypass the global emergency stop (``hermes pause``).

Pause blocks NEW agent turns, never running work or control traffic: recognised slash commands
(including ``/pause off``, the in-band resume) and replies owned by in-flight work - a pending
update prompt, a running session, a pending slash-confirm, a dangerous-command approval - all pass.
"""

from contextlib import suppress

from gateway.platforms.event import MessageEvent
from gateway.session import SessionSource


def estop_turn_allowed(runner, event, source) -> bool:
    """Whether a turn may bypass the global emergency stop: pause blocks NEW agent turns, never
    running work or control traffic — recognized slash commands (incl. /pause off, the in-band
    resume) and replies owned by in-flight work (pending update prompt, running session,
    pending slash-confirm, dangerous-command approval) all pass through."""
    with suppress(Exception):
        _estop_cmd = event.get_command()
        if _estop_cmd:
            from hermes_cli.commands import resolve_command as _resolve_estop_cmd
            if _resolve_estop_cmd(_estop_cmd) is not None:
                return True
    with suppress(Exception):
        _estop_key = runner._session_key_for_source(source)
        _estop_state = runner._peek_session_state(_estop_key)
        if _estop_state is not None and _estop_state.persistent.update_prompt_pending \
                and not runner._hm_update_reply_refused(event):
            return True
        # A running session covers steering plus pending clarify / tool approvals it holds.
        if runner._is_session_running(_estop_key):
            return True
        from approval import slash_confirm as _estop_confirm_mod
        if _estop_confirm_mod.get_pending(_estop_key):
            return True
        from approval.gate import has_blocking_approval as _estop_has_approval
        if _estop_has_approval(_estop_key):
            return True
    return False
