# A zombie is not a live process group

- commit: (this commit)
- date: 2026-12-24

The owner-death supervisor reaps a registered process group when the Hermes process that owns it
dies. Whether a group is still alive was decided with `killpg(pgid, 0)`, and that answers the wrong
question: it says whether the number exists, not whether anything is running behind it.

Where PID 1 does not reap orphans - a container whose init is the app, a sandbox - a killed child
stays a zombie for as long as the host lives. The number keeps answering, so a dead group reads as
alive. Two production sites depend on that answer:

- `_prune_dead_supervised_pgids` never forgets a group that died, so `_supervised_pgids` only grows.
- `release_process_group_once_empty` never releases, so a group stays registered after the process
  that owned it stopped its children itself.

Both leave the supervisor with a registration it should have dropped, and the supervisor TERMs and
then KILLs registered numbers when Hermes dies. A pgid that exited can be recycled, so that is a
signal aimed at whatever took the number.

**The fix.** `group_has_live_member(pgid)`: the existence probe decides first - absent is dead, and
an ambiguous answer (not ours to signal, probe failed) keeps the coverage, which is the cheap
mistake. On Linux the member states then decide: anything but `Z` is alive, `Z` alone is dead. Where
`/proc` is unreadable, or off Linux, the old answer stands: keep the coverage rather than assume the
group is gone.

**Why the tests were red, and what changed in them.** The end-to-end reap tests asserted "gone" with
`os.kill(pid, 0)`, which answers for a zombie too, so in this sandbox they waited 15 s for a process
that had already died. `_alive` now asks the same question the production code does: it answers, and
it is not a zombie. The assertion is still there and still fails when the process really survives -
the tests pass now because the victim is dead, not because the check was removed. The daemon test's
`_group_alive` uses the new helper for the same reason.

**Measured.** Before: `test_a_sigkilled_owner_takes_its_harness_daemon_with_it` failed after 15 s
waiting for a dead daemon (`state=Z ppid=1` on every probe), and the two end-to-end reap tests failed
the same way. After: 49 tests green across the supervisor suite, the daemon suite and every other
suite that registers process groups. Three new tests pin the helper itself: an unreaped killed child
is not a live group, a running child is, and a group number nobody holds is not.
