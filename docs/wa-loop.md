# The loop that closes without a person

The framework routes a change to the rule that owns it and ships the check that judges it. This is
the part between: a finding the lane already produced goes in, and one of three states comes out.

```
python -m architecture.loop --file gateway/memory_inbox.py --rule BLE001
```

## The loop

1. **Take a finding.** `architecture.findings` runs the lane that blocks a commit
   (`python -m scripts.code_health --json`) and reads one object per finding, with the rule's own
   `fix:` text attached. The loop never invents a defect and never scrapes the human report.
2. **Route it.** `architecture.route.owner_for` asks the framework's router which skill owns the
   change and reads that skill's brief. When the top-ranked skill ships no check the loop can run,
   it walks the ranks the router gave it rather than inventing a skill of its own.
3. **Apply.** `architecture.repairs` holds one rewrite per rule id. A rule with no entry is refused
   before anything is written: the loop does not write code it has no rule for.
4. **Judge.** The lane runs again on the working tree, and the check the owning skill ships runs
   beside it. Every blocking finding on the file counts, not only the rule being fixed, so a repair
   that trades one violation for another is not accepted. A failing check's output is the next
   attempt's input.
5. **Bound the attempts.** `--attempts` (default 3). An attempt that changes nothing ends the loop
   at once - re-applying the same rewrite is not a retry.
6. **Run the gate.** `architecture.gate` runs `wa gate check --mode branch`. A gate that did not run
   is not a green gate.
7. **Commit.** Only after a green gate, and only on the branch already checked out.

## The three states

| State | When | What it carries |
|---|---|---|
| `green` | the check passed and the gate passed | the commit |
| `escalated` | the check or the gate would not pass | the check's own output, what each attempt tried, and one question answerable in one word |
| `refused` | the finding does not say enough, no skill owns it, no repair exists, or the branch is protected | the missing piece |

There is no fourth state and no exit path that skips the gate. "It is probably fine" is not an
outcome the code can produce.

## No model call

Nothing in the loop asks a model anything. The route, the brief, the rewrite and the verdict are
all deterministic, so a finding costs zero model calls - `Outcome.model_calls` is reported on every
run, and the tests assert it. A rule the loop has no rewrite for is refused, not handed to a model
to improvise; adding one is a table entry in `architecture/repairs.py` with its own test.

## Outside the loop

Pushing, deleting, spending and contacting anyone. The loop commits on the branch it is on and
never pushes; `guard` refuses `main`/`master`, and `git push` appears nowhere in the module.

## The first run

The defect is real and the framework already flagged it: `gateway/memory_inbox.py:103`, `BLE001`,
a catch-all boundary that logged the message instead of the traceback. The whole run, unedited:

```
$ python -m architecture.loop --base origin/main --file gateway/memory_inbox.py --rule BLE001
loop: green - 1 attempt(s), 0 model calls
finding  gateway/memory_inbox.py:103  BLE001  blind `except Exception`
rule     error-handling-design: catch the exceptions this code can actually raise; a deliberate catch-all boundary must re-raise or log the traceback (`logger.exception(...)` or `exc_info=True`; `logger.warning(..., e)` is not enough). `# noqa` is ignored here: waive with `# health: allow BLE001 -- <why>`
attempt 1  log the traceback where the handler swallows it  ->  ok
         lane: clean
         check error-handling-design: ok
gate     ok (branch, base origin/main)
commit   595f9c96
```

The commit it made, in full:

```diff
-    except Exception as exc:  # a pairing store that cannot answer is not an approval
-        logger.debug("memory inbox approval check failed: %s", exc)
+    except Exception:  # a pairing store that cannot answer is not an approval
+        logger.debug("memory inbox approval check failed", exc_info=True)
```

The same shape the repository's accepted handlers use (`gateway/memory_inbox.py:52`, ten lines
above), which is why the rule has a rewrite at all: the rewrite is the repository's own answer, not
the loop's. The name goes with the placeholder - a caught exception nothing reads is `F841`, and the
judge counts every blocking finding on the file, which is how that trade was caught on the first
run rather than shipped.
