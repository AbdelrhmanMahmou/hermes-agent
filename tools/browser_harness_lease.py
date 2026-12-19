"""Cross-process use of a named browser-harness daemon, for its idle expiry (#121095).

A named daemon is shared by every Hermes process on the same profile and session name (the harness
keys it by its runtime dir + ``BU_NAME``), so one process's own bookkeeping cannot tell whether another
process is driving it. Beside the daemon's pid file each call holds a lease, and the call's start and
end stamp a shared activity file:

- ``<pid file>.lease-<pid>-<id>``: one file per call, byte-locked for the call's whole run. A lockable
  lease file belongs to a call that is over (its process may have died) and is removed by expiry.
- ``<pid file>.activity``: mtime = the last time any process started or ended a call on the daemon.
- ``<pid file>.expiry``: the gate. A call takes it (waiting) only while it creates its lease; expiry
  takes it without waiting and holds it through its check and the stop, so a call either is seen by
  the check or starts after the stop (on a fresh daemon).
"""
from __future__ import annotations

import contextlib
import logging
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Generator, Optional

from pm.filesystem import lock_fd, unlock_fd

logger = logging.getLogger(__name__)

_GATE_WAIT_S = 30.0  # a call waits this long for an in-progress expiry stop (a --reload takes up to 15 s)


class LeaseUnavailableError(OSError):
    """Raised when a browser-harness daemon lease or expiry gate cannot be acquired."""


@dataclass
class Lease:
    fd: Optional[int]
    path: Optional[Path]
    activity: Path


def _ensure_private_dir(parent: Path) -> None:
    if not parent.exists():
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix":
            with contextlib.suppress(OSError):
                os.chmod(parent, 0o700)


def _open_lock(path: Path) -> int:
    _ensure_private_dir(path.parent)
    return os.open(path, os.O_RDWR | os.O_CREAT, 0o600)


def _stamp(activity: Path) -> None:
    with contextlib.suppress(OSError):
        _ensure_private_dir(activity.parent)
        activity.touch()
        os.utime(activity, None)


@contextlib.contextmanager
def _gate(pid_file: Path, *, wait: bool) -> Generator[bool, None, None]:
    try:
        fd = _open_lock(Path(f"{pid_file}.expiry"))
    except OSError as exc:
        logger.debug("harness lease gate unavailable for %s: %s", pid_file, exc)
        yield False
        return
    try:
        try:
            held = lock_fd(fd, wait=wait, timeout=_GATE_WAIT_S if wait else 0)
        except OSError as exc:
            logger.debug("harness lease gate lock failed for %s: %s", pid_file, exc)
            yield False
            return
        try:
            yield held
        finally:
            if held:
                unlock_fd(fd)
    finally:
        os.close(fd)


def acquire(pid_file: Path) -> Lease:
    """Hold a lease on the daemon behind ``pid_file`` for one call, and stamp its activity.

    Fails closed (raises ``LeaseUnavailableError``) if the expiry gate or per-call lease cannot be
    acquired so a call never runs unprotected while another process is stopping the daemon."""
    activity = Path(f"{pid_file}.activity")
    path = Path(f"{pid_file}.lease-{os.getpid()}-{uuid.uuid4().hex[:12]}")
    with _gate(pid_file, wait=True) as gated:
        if not gated:
            raise LeaseUnavailableError(f"Timed out waiting for browser daemon gate: {pid_file}")
        fd: Optional[int] = None
        locked = False
        try:
            fd = _open_lock(path)
            if not lock_fd(fd, wait=False):
                raise LeaseUnavailableError(f"Could not lock browser daemon lease: {path}")
            locked = True
        except BaseException as exc:
            if fd is not None:
                if locked:
                    with contextlib.suppress(OSError):
                        unlock_fd(fd)
                with contextlib.suppress(OSError):
                    os.close(fd)
            with contextlib.suppress(OSError):
                path.unlink()
            if isinstance(exc, LeaseUnavailableError):
                raise
            if isinstance(exc, OSError):
                raise LeaseUnavailableError(f"Browser daemon lease unavailable for {pid_file}: {exc}") from exc
            raise
        _stamp(activity)
    return Lease(fd, path, activity)


def release(lease: Lease) -> None:
    """End the call ``acquire`` started: stamp its activity, then drop and remove its lease."""
    _stamp(lease.activity)
    if lease.fd is not None:
        unlock_fd(lease.fd)
        os.close(lease.fd)
    if lease.path is not None:
        with contextlib.suppress(OSError):
            lease.path.unlink()


def _lease_held(path: Path) -> bool:
    """Whether a live call holds ``path``; a lease nobody holds is removed after closing its handle.

    Only ``FileNotFoundError`` means the lease disappeared; any other ``OSError`` fails safe (busy)."""
    try:
        fd = os.open(path, os.O_RDWR)
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.debug("harness lease unreadable for %s (treating as held): %s", path, exc)
        return True
    stale = False
    try:
        if not lock_fd(fd, wait=False):
            return True
        stale = True
        unlock_fd(fd)
    except OSError as exc:
        logger.debug("harness lease lock check failed for %s (treating as held): %s", path, exc)
        return True
    finally:
        os.close(fd)
    if stale:
        # Unlink after closing fd (while _gate is held) so Windows does not deny deletion of an open file.
        with contextlib.suppress(OSError):
            path.unlink()
    return False


@contextlib.contextmanager
def expiry_window(pid_file: Path, idle_s: float) -> Generator[bool, None, None]:
    """Yield True when no process is using the daemon behind ``pid_file`` and none has for ``idle_s``
    seconds; the caller stops it inside the window, which no new call can enter."""
    with _gate(pid_file, wait=False) as gated:
        if not gated:
            yield False
            return
        exact = f"{pid_file.name}.lease-"
        folded = exact.lower()
        gate_path = Path(f"{pid_file}.expiry")

        def _matches_daemon(name: str) -> bool:
            if name.startswith(exact):
                return True
            if not name.lower().startswith(folded):
                return False
            # Case-different lease names share this daemon only when their expiry gate is the same file
            # (case-insensitive macOS/Windows volumes); on case-sensitive Linux they are distinct daemons.
            cand_gate = pid_file.parent / f"{name[:len(pid_file.name)]}.expiry"
            try:
                return os.path.samefile(gate_path, cand_gate)
            except OSError:
                return False

        try:
            with os.scandir(pid_file.parent) as entries:
                leases = [Path(entry.path) for entry in entries if _matches_daemon(entry.name)]
        except FileNotFoundError:
            leases = []
        except OSError as exc:
            logger.debug("harness lease scan failed for %s (skipping expiry): %s", pid_file, exc)
            yield False
            return
        if any(_lease_held(p) for p in leases):
            yield False
            return
        try:
            stamped: Optional[float] = Path(f"{pid_file}.activity").stat().st_mtime
        except FileNotFoundError:
            stamped = None
        except OSError as exc:
            logger.debug("harness activity stat failed for %s (skipping expiry): %s", pid_file, exc)
            yield False
            return
        yield stamped is None or time.time() - stamped > idle_s
