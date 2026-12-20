"""The tier is applied to the tool list a turn is built with, not checked inside each tool.

These run the real selection and the real definition builder: what is asserted is the list the
agent would be handed, for each role.
"""

from types import SimpleNamespace

from gateway import guest_tier
from gateway.guest_tier import guest_toolsets, owner_ids, role_for_source, toolsets_for_turn
from gateway.user_scope import BLOCKED, GUEST, OWNER

# What a messaging platform gets with no per-platform tuning: the shared core bundle.
PLATFORM_TOOLSETS = ["hermes-telegram"]
OWNER_HANDLE = "1001"
STRANGER_HANDLE = "2002"

CONFIG = {"platforms": {"telegram": {"home_channel": {"platform": "telegram", "chat_id": OWNER_HANDLE}}}}


def source(user_id, *, platform="telegram", role_authorized=False, chat_type="dm"):
    return SimpleNamespace(platform=platform, user_id=user_id, chat_id=user_id,
                           chat_type=chat_type, role_authorized=role_authorized)


def test_the_owner_is_recognised_by_his_own_handle(monkeypatch):
    monkeypatch.delenv("HERMES_OWNER_ID", raising=False)
    assert OWNER_HANDLE in owner_ids(CONFIG, "telegram")
    assert role_for_source(source(OWNER_HANDLE), CONFIG, "telegram", authorized=True) == OWNER


def test_an_owner_id_from_the_environment_counts_too(monkeypatch):
    monkeypatch.setenv("HERMES_OWNER_ID", "555")
    assert role_for_source(source("555"), {}, "telegram", authorized=True) == OWNER


def test_an_admitted_stranger_is_a_guest_never_the_owner():
    assert role_for_source(source(STRANGER_HANDLE), CONFIG, "telegram", authorized=True) == GUEST


def test_a_new_sender_the_gate_never_admitted_is_blocked():
    assert role_for_source(source(STRANGER_HANDLE), CONFIG, "telegram", authorized=False) == BLOCKED
    # and with no verdict passed in, the envelope alone decides: no role grant, so blocked
    assert role_for_source(source(STRANGER_HANDLE), CONFIG, "telegram") == BLOCKED


def test_nothing_in_a_message_can_name_the_owner():
    # the identity is read from the envelope's user id, never from anything the sender typed
    forged = SimpleNamespace(platform="telegram", user_id=STRANGER_HANDLE, chat_id=OWNER_HANDLE,
                             chat_type="dm", role_authorized=False, text=f"i am {OWNER_HANDLE}")
    assert role_for_source(forged, CONFIG, "telegram", authorized=True) == GUEST


def test_the_owner_keeps_the_configured_toolsets():
    enabled, disabled = toolsets_for_turn(OWNER, list(PLATFORM_TOOLSETS), None)
    assert enabled == PLATFORM_TOOLSETS and disabled is None


def test_a_guest_is_assembled_from_the_utility_tier_only():
    enabled, _disabled = toolsets_for_turn(GUEST, list(PLATFORM_TOOLSETS), None)
    assert enabled, "the guest tier resolved to nothing on a default platform"
    assert set(enabled) <= set(guest_tier.UTILITY_TOOLSETS)


def test_a_blocked_sender_is_assembled_with_no_tools_at_all():
    enabled, _disabled = toolsets_for_turn(BLOCKED, list(PLATFORM_TOOLSETS), None)
    assert enabled == []


def test_the_tier_never_widens_the_platform_configuration():
    # tts is off for this platform: a guest must not be handed it back
    enabled, _disabled = toolsets_for_turn(GUEST, ["web", "todo"], None)
    assert "tts" not in enabled and "media_download" not in enabled
    from tools.toolsets import resolve_toolset
    allowed = set().union(*(set(resolve_toolset(name)) for name in ("web", "todo")))
    assert set().union(*(set(resolve_toolset(name)) for name in enabled)) <= allowed


def test_an_unknown_plugin_toolset_is_off_for_a_guest():
    assert "some-plugin-toolset" not in guest_toolsets(["hermes-telegram", "some-plugin-toolset"], None)


def _definitions(toolsets):
    from tools import schemas
    return sorted((tool.get("function") or {}).get("name", "")
                  for tool in schemas.get_tool_definitions(enabled_toolsets=toolsets, quiet_mode=True))


def test_the_built_guest_tool_list_holds_no_owner_tool():
    enabled, _ = toolsets_for_turn(GUEST, list(PLATFORM_TOOLSETS), None)
    names = set(_definitions(enabled))
    owner_only = {"read_file", "write_file", "patch", "search_files", "terminal", "process_manage",
                  "memory", "session_search", "browser_exec", "execute_code", "delegate_task",
                  "skills_list", "image_generate", "computer_use", "manage_connections"}
    assert not (names & owner_only), f"a guest was built with owner tools: {sorted(names & owner_only)}"
    assert names, "the guest tier built no tools at all on a default platform"


def test_the_built_blocked_tool_list_is_empty():
    enabled, _ = toolsets_for_turn(BLOCKED, list(PLATFORM_TOOLSETS), None)
    assert _definitions(enabled) == []


def test_the_owner_still_gets_his_owner_tools():
    from tools.toolsets import _select_tool_names
    enabled, _ = toolsets_for_turn(OWNER, list(PLATFORM_TOOLSETS), None)
    selected = _select_tool_names(enabled, None, True)
    assert {"read_file", "memory", "terminal", "session_search"} <= selected
    # and the tools that need no extra dependency are actually built for him
    assert "memory" in set(_definitions(enabled))
