"""
The RCON client that mciwb talks to the server with, and one client for
each thread.

**One client per thread.** A :class:`~mciwb.Client` is one RCON connection
to the server, and each thread that sends commands needs its own. The
client of a thread is kept in thread local storage:
:func:`~mciwb.get_client` returns the client of the thread that calls it,
and everything in mciwb that sends a command gets its client that way. The
first client is made on the main thread, by :class:`~mciwb.Iwb` (or by
hand, and stored with :func:`~mciwb.set_client`). A thread started with
:func:`~mciwb.new_thread`, as :class:`~mciwb.Monitor` does, opens its own
connection to the same server. A plain :class:`threading.Thread` has no
client until it calls :func:`~mciwb.set_client`.

**Replies are checked and commands retried.** The Minecraft server
collects the output of all its RCON connections in one buffer, so two
connections that run commands at the same moment can get each other's
output, or none. Within one process, mciwb sends one command at a time,
whatever the thread, which prevents that. It can not stop another process
(a second script, or a dashboard that polls the server) from running a
command at the same moment. So the client checks the replies of
``setblock``, ``fill`` and ``loot spawn ... mine``, which are safe to send twice, and
sends the command again, up to :data:`~mciwb.threads.RCON_ATTEMPTS` times
in all, until the reply is the command's own. Every other command is sent
once: for one that is safe to repeat, pass *expect* to
:meth:`~mciwb.Iwb.cmd`, or use :func:`~mciwb.threads.retry_command`.
"""

import re
import threading
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from mcipc.rcon.client import Client as _RawClient
from mcipc.rcon.functions import str_until_none
from mcipc.rcon.je.client import Client as _McipcClient

from mciwb.logging import log

thread_local = threading.local()

# The Minecraft server collects the output of every RCON connection in one
# shared buffer (DedicatedServer.rconConsoleSource), which it clears before
# each command and reads after it. Two connections running commands at the
# same time therefore receive each other's output, or none at all.
#
# This lock lets only one command of this process run at a time. It can not
# stop other processes (another script, a dashboard polling ``list``) from
# interleaving with us, so replies are also checked, and the commands that
# are safe to send twice are retried, see retry_command.
_rcon_lock = threading.RLock()

#: The most times that a command which is safe to repeat is sent when its
#: reply is lost or garbled by another RCON client. After that the last
#: reply is returned as it is.
RCON_ATTEMPTS = 5

#: The type of a check of a command's reply. It is a function that takes the
#: reply and returns the command's own output, without any other client's
#: output around it, or None if the command's output is not in the reply. See
#: :func:`~mciwb.threads.reply_matches`.
ReplyCheck = Callable[[str], str | None]


def reply_matches(pattern: str | re.Pattern[str]) -> ReplyCheck:
    """
    Make a reply check that looks for a regular expression in the reply.

    Args:
        pattern: The regular expression that a command's own output
            matches. It is searched for anywhere in the reply.

    Returns:
        A :data:`~mciwb.threads.ReplyCheck` for
        :func:`~mciwb.threads.retry_command`: given a reply, it returns
        the first text in it that matches *pattern*, or None if nothing
        matches.

    >>> from mciwb.threads import reply_matches
    >>> check = reply_matches("The time is [0-9]+")
    >>> check("There are 0 of a max of 20 players online: The time is 1000")
    'The time is 1000'
    >>> check("") is None
    True
    """
    regex = re.compile(pattern)

    def check(reply: str) -> str | None:
        match = regex.search(reply)
        return match.group(0) if match else None

    return check


def retry_command(
    send: Callable[[], str],
    check: ReplyCheck,
    description: str,
    attempts: int = RCON_ATTEMPTS,
) -> str:
    """
    Send a command again until its reply is the command's own.

    This is for when another RCON client of the server may have emptied
    the reply or added its own output to it (see :mod:`mciwb.threads`).
    The command is sent until its reply passes *check*, or it has been
    sent *attempts* times. Each failed reply is logged as a warning.

    Only use this for commands that do the same thing when sent twice,
    such as ``setblock`` or ``tp`` to a fixed place, but not ``give`` or
    ``summon``: a garbled reply does not mean that the command failed.

    A non-empty reply that fails *check* twice in a row, word for word,
    is taken to be the server's real reply (for example an error such as
    "That position is not loaded"): garbled replies are random, so it is
    returned at once and the command is not sent again.

    Args:
        send: A function that sends the command and returns the reply.
        check: A function that returns the command's own output from a
            reply, or None if it is not there. See
            :func:`~mciwb.threads.reply_matches`.
        description: The command, for the log messages.
        attempts: The most times to send the command.

    Returns:
        The command's own output, as returned by *check*, or the last
        reply as it is if no reply passed the check.

    Example::

        from mciwb.imports import get_client
        from mciwb.threads import reply_matches, retry_command

        client = get_client()
        command = "tp Steve 0 70 0"
        reply = retry_command(
            lambda: client.run_raw(command),
            reply_matches(r"Teleported Steve to "),
            command,
        )
    """
    previous = None
    reply = ""
    for attempt in range(1, attempts + 1):
        reply = send()
        output = check(reply)
        if output is not None:
            if attempt > 1:
                log.info(
                    f"RCON reply recovered after {attempt} attempts: {description}"
                )
            return output
        # the same garbled reply twice is very unlikely, so take it as the
        # server's real reply. (Rarely, a client polling one command could
        # garble ours the same way twice: then we give up early.)
        if reply and reply == previous:
            break
        previous = reply
        if attempt < attempts:
            log.warning(
                f"RCON reply to '{description}' looks lost or garbled by "
                f"another client, retrying: {reply[:200]!r}"
            )
    return reply


# checks for the replies of the commands that the client retries itself:
# commands that mciwb uses a lot, that do the same thing when sent
# twice, and always reply with a message that says they ran. The patterns are
# the Minecraft 26.3 messages (commands.<name>.* in its en_us.json). Each ends
# in a lookahead, so that output another client appends can not merge into
# its last number or name: a reply that does not match is just sent again.
#
# clone is not retried: 'clone ... move' empties its source, and a clone
# whose source and destination overlap (as CopyPaste.paste allows) reads a
# source that the first clone changed, so sending it again does harm.
_REPLIES: dict[str, ReplyCheck] = {
    "setblock": reply_matches(
        r"Changed the block at -?\d+, -?\d+, -?\d+(?!\d)|Could not set the block"
    ),
    "fill": reply_matches(r"Successfully filled \d+ block\(s\)|No blocks were filled"),
    # get_block reads blocks with 'loot spawn <dump> mine <pos>', which
    # drops the block's loot into the void
    "loot": reply_matches(
        r"Dropped [^\n]*? from loot table minecraft:[\w/.-]+(?=\n|$)"
        r"|Block [^\n]+? has no loot table"
    ),
}

# 'destroy' mode drops the old block as an item, and a second send would
# destroy the block just placed: such commands are sent once
_destroy = re.compile(r" destroy(?= |$)")

# only get_block's 'loot spawn ... mine ...' is checked: other loot commands,
# such as 'loot give', hand out items again each time they are sent
_loot_mine = re.compile(r"loot spawn .* mine ")

_setblock_at = re.compile(r"setblock (-?\d+) (-?\d+) (-?\d+) ")
_changed_at = re.compile(r"Changed the block at (-?\d+), (-?\d+), (-?\d+)(?!\d)")
_could_not_set = "Could not set the block"


def _reply_check(command: str) -> ReplyCheck | None:
    """the check for the reply to *command*, or None to send it just once"""
    word = command.partition(" ")[0]
    check = _REPLIES.get(word)
    if check is not None and _destroy.search(command):
        return None
    if word == "loot" and not _loot_mine.match(command):
        return None
    if check is None or not (at := _setblock_at.match(command)):
        return check

    # a setblock reply names the block, so a reply to another client's
    # setblock can be told apart from ours
    def setblock_check(reply: str) -> str | None:
        for changed in _changed_at.finditer(reply):
            if changed.groups() == at.groups():
                return changed.group(0)
        if _could_not_set in reply:
            return _could_not_set
        return None

    return setblock_check


def _no_exponent(value: Any) -> Any:
    """
    Write a very small or large float, alone or in a tuple such as a Vec3,
    in full: Minecraft does not accept 1e-05 as a coordinate.
    """
    if isinstance(value, tuple):
        return tuple(map(_no_exponent, value))
    if isinstance(value, float) and "e" in repr(float(value)):
        return format(Decimal(repr(float(value))), "f")
    return value


class Client(_McipcClient):
    """
    An RCON client for Minecraft Java Edition that copes with the server's
    other RCON clients.

    This is :class:`mcipc.rcon.je.client.Client` with a different way of
    sending commands, so it has a method for each Minecraft command
    (``client.setblock(...)``, ``client.fill(...)``, ``client.data.get(...)``
    and so on) and is created in the same way. Most code does not create
    one: :class:`~mciwb.Iwb` connects the first client, and
    :func:`~mciwb.get_client` returns the client of the current thread.

    Each command waits for any command running on another connection of this
    process to complete, so that the server returns the output of this
    command only.

    Other processes can still run commands at the same moment, which can
    empty our reply or add theirs to it (about 1 in 10000 commands while
    another client polls the server). So the replies of ``setblock`` and
    ``fill`` (except in ``destroy`` mode) and ``loot spawn ... mine`` (as used by
    :func:`~mciwb.cuboids.get_block`) are checked, the command is sent again
    if the reply is lost, and only the command's own output is returned. Other commands,
    including ``clone``, are sent once: use
    :func:`~mciwb.threads.retry_command`, or the *expect* argument of
    :meth:`~mciwb.Iwb.cmd`, for those that are safe to send again.

    Example::

        from mciwb import Client, set_client

        with Client("localhost", 25575, passwd="secret") as client:
            set_client(client)
            print(client.run("time", "query", "day"))
    """

    def run(self, command: str, *arguments: str) -> str:
        """
        Run a command and raise an exception for an error that mcipc knows.

        Every command method of the client goes through here, so this is
        where the reply is checked and the command sent again (for the
        commands described in the class).

        If the reply is one of the error messages that mcipc recognises,
        such as ``Unknown or incomplete command`` or ``Incorrect argument
        for command``, the matching exception from ``mcipc.rcon.exceptions``
        is raised (``UnknownCommand``, ``InvalidArgument`` and so on, all
        of them a ``CommandError``). Any other error message is returned
        as the reply.

        Args:
            command: The command, or its first word, with no leading
                slash.
            *arguments: More words of the command. They are joined to
                *command* with spaces, and the first None ends the
                command.

        Returns:
            The server's reply, or just the command's own output for the
            commands whose replies are checked.
        """
        return self._run(command, arguments, raw=False)

    def run_raw(self, command: str, *arguments: str) -> str:
        """
        Run a command and return the server's reply, whatever it says.

        Like :meth:`~mciwb.Client.run`, with the same checks and retries,
        but an error message from the server is returned as text and no
        mcipc exception is raised. :meth:`~mciwb.Iwb.cmd` uses this.

        Args:
            command: The command, or its first word, with no leading
                slash.
            *arguments: More words of the command. They are joined to
                *command* with spaces, and the first None ends the
                command.

        Returns:
            The server's reply, or just the command's own output for the
            commands whose replies are checked.
        """
        return self._run(command, arguments, raw=True)

    def _run(self, command: str, arguments: tuple[str, ...], raw: bool) -> str:
        text = " ".join(str_until_none(command, *map(_no_exponent, arguments)))

        def send() -> str:
            with _rcon_lock:
                if raw:
                    return _RawClient.run(self, text)
                # mcipc's check_result may raise here on another client's
                # error text, with no retry: acceptable, as it is rare
                return super(Client, self).run(text)

        check = _reply_check(text)
        if check is None:
            return send()
        return retry_command(send, check, text)


def _enter_thread(client: Client, target: Callable[[], None], name: str) -> None:
    thread_local.name = name
    # make new client connection for this thread
    # Note use of type(client). When testing the type may be MockClient
    new_client = type(client)(client.host, client.port, passwd=client.passwd)
    new_client.connect(True)
    set_client(new_client)

    target()


def new_thread(
    client: Client, target: Callable[[], None], name: str
) -> threading.Thread:
    """
    Start a thread that has its own RCON connection to the server.

    The new thread first opens a connection to the same server as *client*
    and logs in, makes that its client (see :func:`~mciwb.get_client`),
    then calls *target*. If the connection fails, the exception ends the
    thread and *target* is not called.

    The thread is a daemon thread so that it can never keep the Python
    interpreter alive on exit. :class:`~mciwb.Monitor` starts its threads
    with this function: use :meth:`~mciwb.Monitor.stop_all` to stop those
    cleanly.

    Args:
        client: The client whose host, port and password the new thread
            uses for its own connection.
        target: The function to run in the new thread, called with no
            arguments.
        name: The name of the new thread, as returned by
            :func:`~mciwb.threads.get_thread_name`.

    Returns:
        The thread, which has already been started.

    Example::

        from mciwb import new_thread
        from mciwb.imports import Item, Vec3, get_client, get_world

        world = get_world()

        def build() -> None:
            for x in range(100):
                world.set_block(Vec3(x, 70, 0), Item.STONE)

        thread = new_thread(get_client(), build, "builder")
        thread.join()
    """
    # Start a new thread and use _enter_thread to set it up with a new RCON client
    thread = threading.Thread(
        target=_enter_thread, args=(client, target, name), name=name, daemon=True
    )
    thread.start()

    return thread


def set_client(client: Client) -> None:
    """
    Set the client for the current thread.

    Use this when the client has been created by hand, not by
    :class:`~mciwb.Iwb` or :func:`~mciwb.new_thread`. A client is one
    connection, so do not give the same client to two threads.

    Args:
        client: The connected client that this thread sends its commands
            through from now on.
    """
    # save our new client in the thread local storage
    thread_local.client = client


def get_client() -> Client:
    """
    Get the RCON client of the current thread.

    Every thread needs its own RCON connection. The thread that creates an
    :class:`~mciwb.Iwb` gets one from it, and threads created with
    :func:`~mciwb.new_thread` (as :class:`~mciwb.Monitor` does) get one
    automatically.

    Returns:
        The client that was set for the calling thread.

    Raises:
        AttributeError: If no client has been set for this thread: no
            world has been connected, or this is a plain
            :class:`threading.Thread`.

    Example::

        from mciwb.imports import Item, Vec3, get_client

        reply = get_client().setblock(Vec3(0, 70, 0), Item.STONE)
    """
    return thread_local.client


def get_thread_name() -> str:
    """
    Get the name of the current thread.

    Returns:
        The name that was passed to :func:`~mciwb.new_thread`, or the
        Python thread name for any other thread.
    """
    return getattr(thread_local, "name", threading.current_thread().name)
