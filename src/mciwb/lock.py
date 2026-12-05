"""
A lock file, so that one run at a time changes a world.

Two scripts that build in the same world at the same moment undo each
other's work, and garble each other's replies (see :mod:`mciwb.threads`).
:func:`~mciwb.lock.run_lock` makes the second one wait for the first::

    from mciwb.lock import run_lock

    with run_lock("/tmp/my-world.lock"):
        ...  # the only run that holds this lock file

``mciwb run --lock FILE`` and ``mciwb cmd --lock FILE`` hold the lock for
the whole command, as do ``mciwb snapshot`` and ``mciwb undo``, and take
the file from the ``MCIWB_LOCK`` environment variable when it is set. None
of this module is in :mod:`mciwb.imports`.

**The lock is per host.** It is a ``flock`` on a file of this machine, so
it serialises the runs that are started on one machine and that name the
same file. It does not stop a run on another machine, a player, or an RCON
client that does not take the lock. The ``flock`` command takes the same
lock: ``flock FILE COMMAND`` and ``mciwb run --lock FILE`` wait for each
other.

**The lock does not nest.** A command that takes a lock file which its own
run already holds waits for ever, after logging "waiting for lock FILE". So
once ``MCIWB_LOCK`` is set, do not wrap ``mciwb run`` in ``flock FILE``, and
do not call ``mciwb cmd`` or ``mciwb run`` from inside a locked run: send
the command with :meth:`world.cmd <mciwb.Iwb.cmd>`.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from mciwb.logging import log


class LockError(RuntimeError):
    """
    The lock file could not be locked: another run holds it and
    :func:`~mciwb.lock.run_lock` was told not to wait, the file cannot be
    opened, or this platform has no ``fcntl`` module.
    """


@contextmanager
def run_lock(path: str | Path, wait: bool = True) -> Iterator[Path]:
    """
    Hold an exclusive lock on a file for the length of a ``with`` block.

    The lock is per host: it serialises runs from one machine only (see
    :mod:`mciwb.lock`). It is released at the end of the block, and by the
    operating system if the process dies. The file is created if it is
    missing, is left empty, and is not deleted afterwards. A file that
    exists only has to be readable, as for the ``flock`` command, so runs
    of several users can share a lock file that one of them made.

    The lock is not re-entrant: a second ``run_lock`` of the same file in
    the same process, such as a script that ``mciwb run --lock`` started
    with that file, waits for ever. So does one in a process that the
    holder started and waits for: once ``MCIWB_LOCK`` is set, do not wrap
    ``mciwb run`` in ``flock FILE``, and do not call ``mciwb cmd`` or
    ``mciwb run`` from inside a locked run (use
    :meth:`world.cmd <mciwb.Iwb.cmd>`).

    Args:
        path: The lock file. Every run that should wait for the others
            names the same file.
        wait: True to wait until the lock is free, after logging
            "waiting for lock FILE". False to raise
            :exc:`~mciwb.lock.LockError` at once if another run holds it.

    Yields:
        The path of the lock file.

    Raises:
        LockError: If the lock is held and *wait* is False, if the file
            cannot be opened, or on a platform with no ``fcntl`` module
            (Windows).

    Example::

        from mciwb.lock import LockError, run_lock

        try:
            with run_lock("/tmp/my-world.lock", wait=False):
                ...  # build
        except LockError as e:
            print(e)  # /tmp/my-world.lock is locked by another run
    """
    try:
        import fcntl
    except ImportError:
        raise LockError(
            f"lock files need the fcntl module, which {sys.platform} does not have"
        ) from None

    path = Path(path)
    try:
        try:
            file = path.open("a")
        except PermissionError:
            # another user's lock file: reading it is enough to lock it
            file = path.open("r")
    except OSError as e:
        raise LockError(f"cannot open the lock file {path}: {e.strerror}") from None
    with file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not wait:
                raise LockError(f"{path} is locked by another run") from None
            log.info(f"waiting for lock {path}")
            fcntl.flock(file, fcntl.LOCK_EX)
        log.debug(f"holding lock {path}")
        # closing the file releases the lock
        yield path
