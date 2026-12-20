"""A repair rewrites the shape its rule names, and says so when the shape is not there.

The BLE001 rewrite is the one the repository already accepts: the caught exception moves out of
the format arguments and into ``exc_info=True``, so the traceback survives instead of only the
message. A handler that logs something else, or returns a value instead of logging, is not that
shape and is left alone for the loop to escalate.
"""

from pathlib import Path

from architecture import repairs
from architecture.findings import Finding


def _finding(path: str, line: int) -> Finding:
    return Finding(
        rule="BLE001",
        path=path,
        line=line,
        scope="remember_authorized_turn",
        detail="blind `except Exception`",
        remedy="log the traceback",
    )


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "mod.py"
    path.write_text(body, encoding="utf-8")
    return path


def test_a_message_only_log_becomes_a_traceback(tmp_path):
    path = _write(
        tmp_path,
        "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
        "def f(store):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception as exc:  # a store that cannot answer is not an answer\n"
        '        logger.debug("store check failed: %s", exc)\n'
        "        return False\n",
    )
    applied = repairs.TracebackLogging().apply(_finding("mod.py", 9), tmp_path)

    assert applied.changed
    body = path.read_text(encoding="utf-8")
    assert 'logger.debug("store check failed", exc_info=True)' in body
    assert "%s" not in body


def test_a_handler_that_does_not_log_is_left_alone(tmp_path):
    path = _write(
        tmp_path,
        "def f(store):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception as exc:\n"
        "        return False, type(exc).__name__\n",
    )
    applied = repairs.TracebackLogging().apply(_finding("mod.py", 4), tmp_path)

    assert not applied.changed
    assert "does not log" in applied.detail
    assert "type(exc).__name__" in path.read_text(encoding="utf-8")


def test_a_handler_that_already_logs_the_traceback_is_unchanged(tmp_path):
    _write(
        tmp_path,
        "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
        "def f(store):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception:\n"
        '        logger.debug("store check failed", exc_info=True)\n'
        "        return False\n",
    )
    applied = repairs.TracebackLogging().apply(_finding("mod.py", 9), tmp_path)

    assert not applied.changed
    assert applied.detail


def test_a_call_with_more_than_the_exception_is_not_the_known_shape(tmp_path):
    _write(
        tmp_path,
        "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
        "def f(store, name):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception as exc:\n"
        '        logger.debug("store %s failed: %s", name, exc)\n'
        "        return False\n",
    )
    applied = repairs.TracebackLogging().apply(_finding("mod.py", 9), tmp_path)

    assert not applied.changed
    assert "not the shape" in applied.detail


def test_a_line_that_is_not_a_handler_is_not_a_repair(tmp_path):
    _write(tmp_path, "def f():\n    return 1\n")
    applied = repairs.TracebackLogging().apply(_finding("mod.py", 2), tmp_path)

    assert not applied.changed
    assert "no `except` handler" in applied.detail


def test_a_rule_with_no_entry_has_no_repair():
    assert repairs.repair_for("FILE_LINES") is None
    assert repairs.repair_for("BLE001") is not None


def test_the_name_is_dropped_once_the_traceback_carries_it(tmp_path):
    path = _write(
        tmp_path,
        "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
        "def f(store):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception as exc:  # a store that cannot answer is not an answer\n"
        '        logger.debug("store check failed: %s", exc)\n'
        "        return False\n",
    )
    repairs.TracebackLogging().apply(_finding("mod.py", 9), tmp_path)

    body = path.read_text(encoding="utf-8")
    assert "except Exception:  # a store" in body
    assert "as exc" not in body


# ── the handler that swallowed it with no log at all ────────────────────────


def test_a_handler_that_swallows_its_exception_gets_the_traceback(tmp_path):
    path = _write(
        tmp_path,
        "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
        "def f(store):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception:\n"
        "        return {}\n",
    )
    applied = repairs.TracebackInserted().apply(_finding("mod.py", 9), tmp_path)

    assert applied.changed
    body = path.read_text(encoding="utf-8")
    assert '        logger.debug("mod.f swallowed an exception", exc_info=True)' in body
    # before the fallback, so a fallback that raises cannot eat the traceback
    assert body.index("exc_info=True") < body.index("return {}")


def test_a_module_with_no_logger_is_given_one(tmp_path):
    path = _write(
        tmp_path,
        "import json\nimport re\n\n\ndef f():\n"
        "    try:\n"
        "        pass\n"
        "    except Exception:\n"
        "        return {}\n",
    )
    applied = repairs.TracebackInserted().apply(_finding("mod.py", 8), tmp_path)

    assert applied.changed
    body = path.read_text(encoding="utf-8")
    assert "import json\nimport logging\nimport re\n" in body
    assert "logger = logging.getLogger(__name__)" in body
    assert "logger.debug(" in body
    assert "added" in applied.detail


def test_a_handler_whose_body_is_on_the_except_line_is_refused(tmp_path):
    path = _write(
        tmp_path,
        "def f():\n    try:\n        pass\n    except Exception: return {}\n",
    )
    applied = repairs.TracebackInserted().apply(_finding("mod.py", 4), tmp_path)

    assert not applied.changed
    assert "on the `except` line" in applied.detail
    assert "except Exception: return {}" in path.read_text(encoding="utf-8")


def test_a_module_with_no_plain_import_line_is_refused(tmp_path):
    _write(
        tmp_path,
        "from json import dumps\n\n\ndef f():\n"
        "    try:\n"
        "        pass\n"
        "    except Exception:\n"
        "        return {}\n",
    )
    applied = repairs.TracebackInserted().apply(_finding("mod.py", 7), tmp_path)

    assert not applied.changed
    assert "hand edit" in applied.detail


def test_the_chain_rewrites_a_message_only_log_instead_of_inserting_one(tmp_path):
    path = _write(
        tmp_path,
        "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
        "def f(store):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception as exc:\n"
        '        logger.debug("store check failed: %s", exc)\n'
        "        return False\n",
    )
    applied = repairs.repair_for("BLE001").apply(_finding("mod.py", 9), tmp_path)

    assert applied.changed
    body = path.read_text(encoding="utf-8")
    assert body.count("exc_info=True") == 1
    assert 'logger.debug("store check failed", exc_info=True)' in body


def test_a_second_attempt_does_not_insert_a_second_log(tmp_path):
    path = _write(
        tmp_path,
        "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
        "def f(store):\n"
        "    try:\n"
        "        return store()\n"
        "    except Exception:\n"
        '        logger.debug("mod.f swallowed an exception", exc_info=True)\n'
        "        return {}\n",
    )
    applied = repairs.TracebackInserted().apply(_finding("mod.py", 9), tmp_path)

    assert not applied.changed
    assert "already logs the traceback" in applied.detail
    assert path.read_text(encoding="utf-8").count("exc_info=True") == 1
