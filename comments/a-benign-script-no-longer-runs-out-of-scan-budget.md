# A benign script no longer runs out of its scan budget

- commit: (this commit)
- date: 2026-12-20

A 175-line ordinary shell script (`TEKNIUM_175`: `if [ -f "$f" ]; then v=$(grep -o ...); echo ...; fi`)
was refused with

    command too complex to scan fully; review before running

That is a prompt for an ordinary command, and the command was not too complex: the scanner passes each
variant through the same command-start finder, and every pass re-lexed the whole text from scratch,
so the script spent its scan budget re-reading itself. The finder is pure in its argument.

    @functools.lru_cache(maxsize=8)
    def _shell_command_starts(command: str) -> tuple[int, ...]:
        return tuple(_iter_shell_command_starts(command))

`_mark_command_starts` and `_iter_shell_command_word_spans` now go through it, so a text is lexed once
per pass instead of once per caller.

**Before / after on this branch**

| command | before | after | verdict |
| --- | --- | --- | --- |
| `TEKNIUM_175` (175 benign lines) | 3.21s | **2.37s** | over-budget prompt -> **read in full, no prompt** |
| `GREP_500` (over-budget on purpose) | 3.64s | 2.46s | still `command too complex to scan fully` |
| `BEAR_800` + `rm -rf build/` | 0.05s, `recursive delete` | 0.05s, `recursive delete` | unchanged |

**The profile line that proves the cause:** the command-start finder and the lexer behind it, before
and after, on `detect_dangerous_command(TEKNIUM_175)`:

    before:  _iter_shell_command_starts  32,406 calls  5.34s cum
             _scan_shell             6,358,825 calls  4.32s cum
    after:   _iter_shell_command_starts  14,585 calls  3.19s cum
             _scan_shell             4,275,456 calls  2.85s cum

The fail-closed path is intact: a command that really is over budget still gets its one-shot approval
prompt (`GREP_500` above, and the `BEAR_800` cases are untouched). `tests/approval/test_approval_scan_budget_prompt.py`:
9 passed, including the new test that asserts the clean verdict for the shape that used to prompt.
