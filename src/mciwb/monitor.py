"""
Background threads that call functions repeatedly, mostly to watch the
state of things in the Minecraft world.
"""

import threading
from collections.abc import Callable
from time import sleep
from typing import Any, ClassVar

from rcon.exceptions import SessionTimeout

from mciwb.logging import log
from mciwb.player import PlayerNotInWorldError
from mciwb.threads import get_client, get_thread_name, new_thread

# supports any function arguments
CallbackFunction = Callable[..., Any]


class Monitor:
    """
    A background thread that calls a list of functions again and again.

    The thread calls each of its functions in turn, sleeps for *poll_rate*
    seconds, and repeats until the monitor is stopped. It is made with
    :func:`~mciwb.new_thread`, so it has its own connection to the server,
    and the functions use it without doing anything special: any call that
    goes through :func:`~mciwb.get_client` or :func:`~mciwb.get_world`
    works. The thread that creates (or starts) the monitor must have a
    client itself, as the new connection copies its details.

    An exception in a function does not stop the monitor. The rest of that
    round is skipped (with no sleep) and the next round starts:

    - a :exc:`~mciwb.PlayerNotInWorldError` is logged as a warning, and the
      monitor waits :attr:`~mciwb.Monitor.player_missing_backoff` seconds
      before the next round, as the player may come back
    - a timeout of the connection is logged as a warning
    - anything else is logged as an error with its traceback

    Only a lost connection to the server (a :exc:`ConnectionError`, such as
    a :exc:`BrokenPipeError`) stops the monitor.

    The threads are daemon threads, so they do not keep a script running:
    a script that only starts monitors exits at once, and must wait for as
    long as it wants them to run, for example with ``while
    monitor.poll_thread: sleep(1)``. Call :meth:`~mciwb.Monitor.stop_all`
    before exiting (``mciwb run`` and ``mciwb shell`` do).

    The functions of one monitor are called one after another, so a
    function that takes a long time delays the rest. Functions that must
    not wait for each other go in separate monitors.

    Args:
        func: A function to call in the monitor's thread. If None, the
            monitor starts with no functions: add them with
            :meth:`~mciwb.Monitor.add_poller_func`.
        params: The positional arguments to pass to *func*.
        once: If True, call the functions once only and then stop. Use
            this to run one task in the background.
        name: The name of the monitor and of its thread. Defaults to
            ``"Monitor0"``, ``"Monitor1"`` and so on.
        poll_rate: How long to sleep between rounds of calls, in seconds.
        start: If True, start the thread at once. If False, call
            :meth:`~mciwb.Monitor.start_poller` to start it.

    Example::

        from time import sleep

        from mciwb.imports import Item, Monitor, Vec3, get_world

        world = get_world()

        def flash(pos: Vec3) -> None:
            lit = world.get_block(pos) == Item.GLOWSTONE
            world.set_block(pos, Item.STONE if lit else Item.GLOWSTONE)

        Monitor(flash, params=(Vec3(0, 70, 0),), name="flasher", poll_rate=1)
        sleep(30)
        Monitor.stop_named("flasher")
    """

    monitor_num = 0
    #: The monitors of this process whose threads are running (or about to
    #: stop). A monitor is added when it starts and taken out when it stops.
    monitors: ClassVar[list["Monitor"]] = []
    # protects the monitors list, which the monitor threads also modify
    _lock = threading.Lock()

    #: Seconds to wait before polling again after a function raised
    #: :exc:`~mciwb.PlayerNotInWorldError`, which happens while the player
    #: respawns, changes dimension or is briefly disconnected.
    player_missing_backoff = 5.0

    def __init__(
        self,
        func: CallbackFunction | None = None,
        params: tuple[Any, ...] = (),
        once: bool = False,
        name: str | None = None,
        poll_rate: float = 0.2,
        start: bool = True,
    ) -> None:
        if name is None:
            name = f"Monitor{Monitor.monitor_num}"
            Monitor.monitor_num += 1

        #: The functions that the thread calls, each with the tuple of
        #: arguments to pass to it, in the order they are called. Emptied
        #: when the monitor stops.
        self.pollers: list[tuple[CallbackFunction, tuple[Any, ...]]] = (
            [] if func is None else [(func, params)]
        )

        #: The name of the monitor, which is also the name of its thread.
        self.name = name
        #: True if the monitor stops after calling its functions once.
        self.once = once
        #: Seconds to sleep between rounds of calls. May be changed while
        #: the monitor is running.
        self.poll_rate = poll_rate
        #: The monitor's thread, or None when it is not running.
        self.poll_thread: threading.Thread | None = None
        self._polling = False

        if start:
            self.start_poller()

    def start_poller(self):
        """
        Start the monitor's thread, which calls the functions repeatedly.

        Only needed for a monitor created with ``start=False``, or to start
        a monitor again after it has stopped (add its functions again
        first, as stopping empties the list). Does nothing if the monitor
        has a thread already.

        Call this from a thread that has a client, such as the main thread
        of a script: the new thread connects to the same server.
        """
        if self.poll_thread is None:
            log.debug(f"starting polling thread {self.name}")
            # set up state before the thread starts, it may run immediately
            self._polling = True
            with self._lock:
                self.monitors.append(self)
            self.poll_thread = new_thread(get_client(), self._poller, self.name)

    def _poller(self):
        """
        the polling function will run until the monitor is stopped
        """

        while self._polling:
            try:
                for func, params in list(self.pollers):
                    func(*params)
                sleep(self.poll_rate)
            except ConnectionError:
                log.error(
                    f"Connection to Minecraft Server lost, "
                    f"polling terminated in {get_thread_name()}"
                )
                self._polling = False
            except SessionTimeout:
                log.warning(f"Connection timeout in {get_thread_name()}")
            except PlayerNotInWorldError as e:
                # the player may come back, so keep polling but slow down
                log.warning(f"{e}, {get_thread_name()} will retry")
                sleep(self.player_missing_backoff)
            except BaseException:
                # report any other exception and continue polling
                log.error(f"Error in {get_thread_name()}", exc_info=True)

            if self.once:
                self._polling = False

        self._remove()
        self.poll_thread = None
        self.pollers = []
        if not self.once:
            log.info(f"Monitor {self.name} stopped")

    def _remove(self):
        with self._lock:
            if self in self.monitors:
                self.monitors.remove(self)

    def add_poller_func(self, func: CallbackFunction, params: tuple[Any, ...] = ()):
        """
        Add a function to those that the monitor calls.

        It is called after the functions already in the list, starting
        with the next round if the monitor is running.

        Args:
            func: The function to add.
            params: The positional arguments to pass to *func*.
        """
        self.pollers.append((func, params))

    # TODO: consider using a dict or indexing pollers in some fashion
    # currently this does not support 2 calls to same function
    def remove_poller_func(self, func: CallbackFunction):
        """
        Remove a function from those that the monitor calls.

        If the function was added more than once, only its first entry is
        removed. If it is not in the list, an error is logged and nothing
        else happens.

        Args:
            func: The function to remove.
        """
        for t in self.pollers:
            f, _params = t
            if f == func:
                self.pollers.remove(t)
                break
        else:
            log.error("removing unknown poller function")

    @classmethod
    def stop_all(cls, timeout: float = 5.0):
        """
        Stop every running monitor and wait for their threads to finish.

        Call this before exiting the program so that background work is
        finished cleanly.

        Args:
            timeout: The most seconds to wait for each thread to finish.
        """
        with cls._lock:
            monitors = list(cls.monitors)
            cls.monitors.clear()
        for monitor in monitors:
            monitor.stop()
        for monitor in monitors:
            thread = monitor.poll_thread
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout)
        log.info("Stopped all monitoring threads")

    def stop(self):
        """
        Ask this monitor to stop.

        This returns at once. The thread finishes the round of calls that
        it is in (and its sleep), then exits, empties
        :attr:`~mciwb.Monitor.pollers` and takes the monitor out of
        :attr:`~mciwb.Monitor.monitors`. Calling it from one of the
        monitor's own functions is fine. Use
        :meth:`~mciwb.Monitor.stop_all` to wait for threads to finish.
        """
        self._polling = False

    def join(self) -> None:
        """
        Wait until this monitor stops, or until Ctrl-C is pressed.

        A script that only starts monitors ends at once, which stops them
        (see the class description). Call this last in such a script to
        keep it running. It returns when the monitor has stopped, or
        straight away if it is not running. Ctrl-C makes it return too,
        with no :exc:`KeyboardInterrupt`: the monitor is still running then,
        so stop it, or let ``mciwb run`` do so as the script ends.

        Example::

            monitor = Monitor(flash, params=(Vec3(0, 70, 0),), poll_rate=1)
            monitor.join()
        """
        thread = self.poll_thread
        try:
            while thread is not None and thread.is_alive():
                sleep(0.2)
        except KeyboardInterrupt:
            pass

    @classmethod
    def stop_named(cls, name: str):
        """
        Ask every running monitor with the given name to stop.

        Like :meth:`~mciwb.Monitor.stop`, this does not wait for the
        threads to finish, but the monitors are taken out of
        :attr:`~mciwb.Monitor.monitors` at once. Does nothing if no running
        monitor has the name.

        Args:
            name: The name given to the monitor when it was created.
        """
        with cls._lock:
            matches = [m for m in cls.monitors if m.name == name]
        for monitor in matches:
            monitor.stop()
            monitor._remove()  # noqa: SLF001

    def __del__(self):
        self.stop()

    def __repr__(self):
        func_list = [getattr(f, "__qualname__", repr(f)) for f, _ in self.pollers]
        return f"{self.name} polling {func_list} at {self.poll_rate}"
