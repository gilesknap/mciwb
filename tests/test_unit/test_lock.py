"""
mciwb.lock: one run at a time holds a lock file
"""

import logging
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from mciwb.lock import LockError, run_lock


def test_lock_and_release(tmp_path: Path):
    lock = tmp_path / "world.lock"
    with run_lock(lock) as held:
        assert held == lock
        assert lock.exists()
        # a second lock on the same file fails when told not to wait
        with pytest.raises(LockError, match=r"world\.lock is locked by another run"):
            with run_lock(lock, wait=False):
                pass
        # another file is another lock
        with run_lock(tmp_path / "other.lock", wait=False):
            pass

    # the lock was released, the file is kept and is empty
    with run_lock(str(lock), wait=False):
        pass
    assert lock.read_bytes() == b""


def test_released_after_an_error(tmp_path: Path):
    lock = tmp_path / "world.lock"
    with pytest.raises(ZeroDivisionError):
        with run_lock(lock):
            _ = 1 / 0
    with run_lock(lock, wait=False):
        pass


def test_second_lock_waits(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    lock = tmp_path / "world.lock"
    caplog.set_level(logging.INFO, logger="mciwb")
    order: list[str] = []
    waiting = f"waiting for lock {lock}"

    def second():
        with run_lock(lock):
            order.append("second")

    thread = threading.Thread(target=second)
    with run_lock(lock):
        assert waiting not in caplog.text
        thread.start()
        # the second run logs that it waits, then stays blocked for as long as
        # the first holds the lock
        deadline = time.monotonic() + 10
        while waiting not in caplog.text and time.monotonic() < deadline:
            time.sleep(0.01)
        assert waiting in caplog.text
        thread.join(0.2)
        assert thread.is_alive()
        assert order == []
        order.append("first")
    thread.join(10)

    assert not thread.is_alive()
    assert order == ["first", "second"]


def test_lock_between_processes(tmp_path: Path):
    """the lock holds off another process, and a dead process frees it"""
    lock = tmp_path / "world.lock"
    code = (
        "import sys\n"
        "from mciwb.lock import run_lock\n"
        "with run_lock(sys.argv[1]):\n"
        "    print('held', flush=True)\n"
        "    sys.stdin.read()\n"
    )
    with subprocess.Popen(
        [sys.executable, "-c", code, str(lock)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as other:
        try:
            assert other.stdout and other.stdout.readline() == "held\n"
            with pytest.raises(LockError):
                with run_lock(lock, wait=False):
                    pass
        finally:
            other.kill()
    with run_lock(lock, wait=False):
        pass


def test_cannot_open(tmp_path: Path):
    lock = tmp_path / "missing" / "world.lock"
    with pytest.raises(LockError, match="cannot open the lock file"):
        with run_lock(lock):
            pass


def test_read_only_lock_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """a lock file that another user owns, and that this one may only read"""
    lock = tmp_path / "world.lock"
    lock.touch()
    lock.chmod(0o444)
    # root may write to any file, so refuse the open for writing here
    path_open = Path.open

    def no_writing(self: Path, mode: str = "r", *args, **kwargs):
        if mode == "a":
            raise PermissionError(13, "Permission denied")
        return path_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", no_writing)

    with run_lock(lock):
        with pytest.raises(LockError, match="is locked by another run"):
            with run_lock(lock, wait=False):
                pass
    assert lock.read_bytes() == b""

    # a file that is missing cannot be made, which is still an error
    with pytest.raises(LockError, match="cannot open the lock file"):
        with run_lock(tmp_path / "missing.lock"):
            pass


def test_no_fcntl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """a platform with no fcntl module (Windows) gets a clear error"""
    monkeypatch.setitem(sys.modules, "fcntl", None)
    with pytest.raises(LockError, match="need the fcntl module"):
        with run_lock(tmp_path / "world.lock"):
            pass
    assert not (tmp_path / "world.lock").exists()
