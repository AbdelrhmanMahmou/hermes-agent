# decisions: the route is the path, not an option

- commit: `cfe64451`
- date: 2026-12-20

The first integration measured one question and concluded the framework was a library: one call saved of three, tokens doubled, the command guard dropped because that slice showed no gain. The slice was the mistake. A framework that shapes architecture pays out over a build, in every unit that would otherwise be re-derived and every defect that would otherwise be found by reading code.

ADR 0004 records the decision and its costs in writing. The command guard stays out, and that is still right for its own reason: `approval/detection` is deeper than the framework's hook, and the probe shows it catches nothing this repository misses.
