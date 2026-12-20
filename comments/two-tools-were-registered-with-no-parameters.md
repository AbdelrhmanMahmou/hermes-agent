# Two tools were registered with no parameters

- commit: (this commit)
- date: 2026-12-20

`tests/tools/test_browser_vault.py::test_every_registered_tool_schema_declares_openai_style_parameters`
names the tools whose registered schema has no `parameters` key, and it was red:

    assert not missing, missing
    E   AssertionError: ['prayer_times', 'presence']

The registry reads `schema["parameters"]` (`tools/registry.py:805`) and every provider adapter converts
from that OpenAI function shape. `prayer_times` and `presence` passed a bare JSON Schema
(`{"type": "object", "properties": {...}}`), so `schema.get("parameters")` was `None`: the model was
told both tools take no arguments. `presence` requires `action`, so every call it could make was one it
had to guess; `prayer_times` lost `place`, `when`, `method` and the coordinates.

Both constants now carry their schema under `parameters`. The guard passes (1 passed), ruff clean.
