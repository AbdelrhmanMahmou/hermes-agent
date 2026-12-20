"""A tool's menu is asked as a poll, and the tap answers the turn."""

from gateway import pending_menu


def test_menu_is_left_for_the_reply_path():
    pending_menu.clear()
    pending_menu.set_pending("sess-1", [{"label": "mp3"}, {"label": "360p"}])
    assert pending_menu.peek_pending("sess-1") == [{"label": "mp3"}, {"label": "360p"}]


def test_one_poll_per_menu():
    pending_menu.clear()
    pending_menu.set_pending("sess-2", [{"label": "a"}])
    assert pending_menu.take_pending("sess-2")
    assert pending_menu.take_pending("sess-2") == []


def test_a_session_without_a_menu_gets_none():
    pending_menu.clear()
    assert pending_menu.peek_pending("nobody") == []
    assert pending_menu.peek_pending(None) == []
