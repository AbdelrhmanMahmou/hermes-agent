"""A scenario voice reaches the engine; a scenario without one leaves the default alone."""

from __future__ import annotations

import pytest

from tools.tts_tool import _apply_scenario_voice


def test_a_narration_voice_replaces_the_edge_voice():
    config = {"provider": "edge", "edge": {"voice": "en-US-AriaNeural"},
              "scenarios": {"narration": {"voice": "ar-EG-ShakirNeural"}}}
    applied = _apply_scenario_voice(config, "narration")
    assert applied["edge"]["voice"] == "ar-EG-ShakirNeural"
    assert config["edge"]["voice"] == "en-US-AriaNeural"  # the caller's dict is untouched


def test_a_scenario_with_no_voice_of_its_own_keeps_the_default():
    config = {"provider": "edge", "edge": {"voice": "en-US-AriaNeural"},
              "scenarios": {"narration": {"voice": "ar-EG-ShakirNeural"}}}
    assert _apply_scenario_voice(config, "chat")["edge"]["voice"] == "en-US-AriaNeural"


def test_no_scenario_is_the_same_as_no_change():
    config = {"edge": {"voice": "ar-EG-ShakirNeural"}}
    assert _apply_scenario_voice(config, None) == config


def test_another_provider_is_not_rewritten():
    config = {"provider": "elevenlabs", "edge": {"voice": "x"},
              "scenarios": {"narration": {"voice": "ar-EG-ShakirNeural"}}}
    assert _apply_scenario_voice(config, "narration")["edge"]["voice"] == "x"
