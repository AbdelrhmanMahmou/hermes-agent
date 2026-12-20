# video: ruff-clean the animation layer

- commit: `11fdb89424c81ff25935393574752b1f2912870c`
- date: 2026-12-20

Two redundant int(round(...)) casts and two unused unpacked layout values, left behind by the
previous commit. No behaviour change: 41 tests in the frames and tool suites still pass.
