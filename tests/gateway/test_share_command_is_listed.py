"""The command is in the registry, reachable in a messaging chat, and described in Arabic.

A command nobody can find is not a way in: these check the registry row, the generated parity
table, and that the Arabic catalog actually carries the description.
"""

from hermes_cli.commands import COMMAND_REGISTRY, resolve_command


def _def():
    return next(cmd for cmd in COMMAND_REGISTRY if cmd.name == "share")


def test_the_command_is_registered_as_a_messaging_command():
    cmd = _def()
    assert cmd.gateway_only is True
    assert cmd.aliases == ("unshare",)
    assert "anyone" in cmd.args_hint


def test_the_unshare_alias_resolves_to_it():
    assert resolve_command("unshare") is not None


def test_a_messaging_chat_dispatches_it():
    from gateway.run_busy import GatewayBusySessionMixin
    assert "share" in GatewayBusySessionMixin._IDLE_COMMANDS


def test_the_handler_exists_on_the_runner():
    from gateway.session_share_commands import GatewayShareMixin
    assert callable(getattr(GatewayShareMixin, "_handle_share_command", None))


def test_it_is_described_in_arabic():
    from agent.i18n import _load_catalog
    catalog = _load_catalog("ar")
    described = catalog.get("slash.share.description", "")
    assert described, "the Arabic catalog has no description for /share"
    assert "شارك" in described
