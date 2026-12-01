"""
Server commands sent over RCON so that a long build can rely on them.

Each function here sends a command with the RCON client of the calling
thread (:func:`~mciwb.get_client`), so they work inside ``mciwb run``,
after :class:`~mciwb.Iwb` has connected, and with no server inside
:func:`~mciwb.fake.offline`. Import the module by name, as none of it is
in :mod:`mciwb.imports`::

    from mciwb import commands

    commands.forceload(0, 0, 47, 47)            # load the site and wait for it
    commands.fill((0, 64, 0), (47, 64, 47), "minecraft:stone")
    if commands.is_block((0, 64, 0), "minecraft:stone"):
        commands.set_score("#built", 1, "demo")
    commands.advance(40)                        # let the game run two seconds

They are for the build that sends tens of thousands of commands and must
not be thrown by one bad reply:

- A command longer than :data:`~mciwb.commands.MAX_RCON_COMMAND` bytes is
  refused before it is sent. The server drops the connection on one, and
  what the build had forceloaded stays loaded.
- Another RCON client of the server can empty a reply or add its own
  output to it (see :mod:`mciwb.threads`). Every function that reads
  something sends its command again until the reply is that command's
  own. So does :func:`~mciwb.commands.cmd` when it is given the pattern to
  expect.
- A block command does nothing in a chunk that is not loaded, and a server
  with nobody online does not tick. :func:`~mciwb.commands.forceload`
  waits until the chunks have their blocks, and
  :func:`~mciwb.commands.advance` sprints the game's clock and checks that
  it moved.

A position is a tuple of three whole numbers, (x, y, z). A block is the
text of a command, such as ``"minecraft:oak_stairs[facing=east]"``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager

from mciwb.builders.placer import MAX_FILL
from mciwb.datapack import fill as _fill_command
from mciwb.datapack import fill_volume
from mciwb.threads import get_client, reply_matches, retry_command

__all__ = [
    "FORCELOAD_LIMIT",
    "MAX_RCON_COMMAND",
    "advance",
    "boxes",
    "chunk_pieces",
    "cmd",
    "count",
    "data",
    "fill",
    "fill_boxes",
    "fill_cells",
    "forceload",
    "forceloaded",
    "forceloaded_while",
    "gametime",
    "is_block",
    "players_online",
    "runs",
    "score",
    "set_score",
    "setblock",
    "test",
    "tick",
    "unforceload",
    "unloaded",
    "world_seed",
]

#: The longest command, in bytes, that RCON takes. The server drops the
#: connection on a longer one. It was found by experiment against Minecraft
#: 26.3.
MAX_RCON_COMMAND = 1446

#: The most chunks that one ``forceload`` command may name: the server's
#: limit.
FORCELOAD_LIMIT = 256

Cell = tuple[int, int, int]
Box = tuple[Cell, Cell]
Pause = Callable[[float], None]

_AIR = "minecraft:air"


# ------------------------------------------------------------------ commands


def cmd(command: str, expect: str | None = None, raw: bool = False) -> str:
    """
    Send a command with the client of this thread, and return its reply.

    Args:
        command: The command, with no leading slash.
        expect: A regular expression that the command's own reply
            contains. If the reply does not contain it, the command is
            sent again, a few times (see
            :func:`~mciwb.threads.retry_command`). Only give it for a
            command that does the same thing when sent twice.
        raw: Send the command with :meth:`~mciwb.Client.run_raw`, which
            returns an error message from the server as the reply. The
            default is :meth:`~mciwb.Client.run`, which raises an mcipc
            exception for the errors that mcipc knows.

    Returns:
        The whole reply. With *expect* that is still everything the
        server sent, not only the text that matched.

    Raises:
        ValueError: If the command is longer than
            :data:`~mciwb.commands.MAX_RCON_COMMAND` bytes. It is not
            sent.

    Example::

        from mciwb import commands

        # "The game time is 3758542 tick(s)"
        reply = commands.cmd("time query gametime", r"\\d+ tick")
    """
    size = len(command.encode())
    if size > MAX_RCON_COMMAND:
        raise ValueError(
            f"command of {size} bytes (RCON takes {MAX_RCON_COMMAND}): "
            f"{command[:60]}..."
        )
    client = get_client()
    send = client.run_raw if raw else client.run
    if expect is None:
        return send(command)
    # the whole reply, not the match: callers parse what is round it
    whole = reply_matches(f"(?s).*(?:{expect}).*")
    return retry_command(lambda: send(command), whole, command)


def fill(a: Cell, b: Cell, block: str, how: str = "") -> str:
    """
    Fill a box with a block.

    Args:
        a: One corner of the box, as (x, y, z).
        b: The opposite corner. Both corners are in the box.
        block: The block to fill with, with any states and NBT.
        how: The rest of the command, for example
            ``"replace minecraft:water"``.

    Returns:
        The server's reply. It says ``not loaded`` if the box is not all
        in loaded chunks: nothing was filled then.

    Raises:
        PackError: If the box holds more than
            :data:`~mciwb.datapack.MAX_FILL` blocks, which the game
            refuses.
    """
    return cmd(_fill_command(a, b, block, how), "filled|No blocks|not loaded|Too many")


def fill_cells(cells: Iterable[Cell], block: str, how: str = "") -> None:
    """
    Fill a set of cells with a block, one command for each row along x.

    Args:
        cells: The cells, each as (x, y, z).
        block: The block to fill with.
        how: The rest of each ``fill`` command.
    """
    for a, b in runs(cells):
        fill(a, b, block, how)


def fill_boxes(cells: Iterable[Cell], block: str, how: str = "") -> None:
    """
    Fill a set of cells with a block, one command for each box of them.

    This sends far fewer commands than :func:`~mciwb.commands.fill_cells`
    where the cells make boxes (see :func:`~mciwb.commands.boxes`).

    Args:
        cells: The cells, each as (x, y, z).
        block: The block to fill with.
        how: The rest of each ``fill`` command.
    """
    for a, b in boxes(cells):
        fill(a, b, block, how)


def setblock(pos: Cell, block: str) -> str:
    """
    Set one block.

    Args:
        pos: The position, as (x, y, z).
        block: The block, with any states and NBT.

    Returns:
        The server's reply. It says ``Could not set the block`` if the
        block was already there, and ``not loaded`` if the chunk is not
        loaded.
    """
    return cmd(
        f"setblock {pos[0]} {pos[1]} {pos[2]} {block}",
        "Changed the block|Could not set|not loaded",
    )


# ------------------------------------------------------------------- reading


def test(command: str) -> bool:
    """
    Ask whether an ``execute if ...`` or ``execute unless ...`` passes.

    Args:
        command: The whole command, with no ``run`` part, for example
            ``"execute if block 0 64 0 minecraft:stone"``.

    Returns:
        True if the server replied ``Test passed``. A test in a chunk that
        is not loaded is False.
    """
    return "Test passed" in cmd(command, "Test (passed|failed)|not loaded")


# stops pytest collecting ``commands.test`` as a test when this file is
# named on its command line
test.__test__ = False  # type: ignore[attr-defined]


def is_block(pos: Cell, block: str) -> bool:
    """
    Ask whether a position holds a block.

    Args:
        pos: The position, as (x, y, z).
        block: The block. With no states, any state of it passes; a block
            tag such as ``#minecraft:stairs`` is allowed too.

    Returns:
        True if the block is there. False if it is not, or its chunk is
        not loaded.
    """
    return test(f"execute if block {pos[0]} {pos[1]} {pos[2]} {block}")


def count(selector: str) -> int:
    """
    Count the entities that a selector finds.

    Args:
        selector: The selector, for example
            ``"@e[type=minecraft:armor_stand,tag=mine]"``.

    Returns:
        The number of entities, in loaded chunks, that it matches.
    """
    reply = cmd(f"execute if entity {selector}", "Test (passed|failed)")
    m = re.search(r"Count: (\d+)", reply)
    return int(m.group(1)) if m else int("passed" in reply)


def score(name: str, objective: str) -> int | None:
    """
    Read a score.

    Args:
        name: The score holder: a fake player such as ``#ticks``, a
            player's name, or a selector that finds one entity.
        objective: The scoreboard objective.

    Returns:
        The score, or None if the holder has none in that objective.
    """
    reply = cmd(
        f"scoreboard players get {name} {objective}",
        r"has -?\d+|Can't get|Unknown|none is set",
    )
    m = re.search(r"has (-?\d+)", reply)
    return int(m.group(1)) if m else None


def set_score(name: str, value: int, objective: str) -> None:
    """
    Set a score.

    Args:
        name: The score holder, as for :func:`~mciwb.commands.score`.
        value: The new score.
        objective: The scoreboard objective.
    """
    cmd(f"scoreboard players set {name} {objective} {value}", "Set ")


def data(what: str) -> str:
    """
    Read NBT data with ``data get``.

    Args:
        what: The rest of the command: the target and the path, for
            example ``"storage demo:state door.open"`` or
            ``"entity @e[tag=mine,limit=1] Pos"``.

    Returns:
        The value as the game prints it (SNBT), or ``""`` if there is
        nothing at that path.
    """
    reply = cmd(f"data get {what}", "following|Found no|has the")
    return reply.partition(": ")[2] if "following" in reply else ""


_LIST = re.compile(r"There are (\d+) of a max of \d+ players online:([^\n]*)")


def players_online() -> list[str]:
    """
    List the players who are online.

    Returns:
        Their names. If the server says that players are online and
        names none, the list is ``["?"]``.

    Raises:
        RuntimeError: If no reply to ``list`` could be read, after several
            tries. That is not the same as nobody being online.
    """
    reply = retry_command(lambda: cmd("list"), reply_matches(_LIST), "list")
    m = _LIST.search(reply)
    if not m:
        raise RuntimeError(f"cannot tell who is online from {reply!r}")
    if int(m.group(1)) == 0:
        return []
    return [n.strip() for n in m.group(2).split(",") if n.strip()] or ["?"]


_SEED = re.compile(r"Seed: \[(-?\d+)\]")


def world_seed() -> int:
    """
    Read the seed of the world.

    Returns:
        The seed that the world was generated from.

    Raises:
        RuntimeError: If no reply to ``seed`` could be read, after several
            tries.
    """
    reply = retry_command(lambda: cmd("seed"), reply_matches(_SEED), "seed")
    m = _SEED.search(reply)
    if not m:
        raise RuntimeError(f"cannot read the world's seed from {reply!r}")
    return int(m.group(1))


# ---------------------------------------------------------------------- time


def gametime() -> int | None:
    """
    Read the game's clock.

    Returns:
        The number of ticks that the world has run, or None if the reply
        could not be read.
    """
    reply = cmd("time query gametime", r"\d+ tick")
    m = re.search(r"(\d+) tick", reply)
    return int(m.group(1)) if m else None


def tick(ticks: int, pause: Pause = time.sleep) -> None:
    """
    Let the game run about a number of ticks.

    With nobody online the server does not tick, so the ticks are sprinted
    (``tick sprint``). With a player online the server is ticking for
    them, and a sprint would wreck their game, so this waits that long
    instead. Use :func:`~mciwb.commands.advance` when the ticks must
    really have passed.

    Args:
        ticks: The number of ticks: 20 make a second.
        pause: The function that waits a number of seconds. Pass
            ``lambda seconds: None`` with a fake client.
    """
    if players_online():
        pause(ticks / 20 + 0.5)
    else:
        cmd(f"tick sprint {ticks}")
        pause(min(0.15 + ticks / 100, 3))


def advance(ticks: int, pause: Pause = time.sleep) -> None:
    """
    Let the game run at least a number of ticks, and check that it did.

    The check is by the game's own clock. A ``tick sprint`` returns before
    it is done, and a second one sent too soon cuts the first short, so
    this sprints at most 150 ticks at a time and waits for each sprint to
    end. With a player online, or a clock that cannot be read, it does
    what :func:`~mciwb.commands.tick` does.

    Args:
        ticks: The number of ticks: 20 make a second.
        pause: The function that waits a number of seconds. Pass
            ``lambda seconds: None`` with a fake client.

    Raises:
        RuntimeError: If the clock has not moved that far after 30
            seconds and a tenth of a second for each tick.
    """
    start = gametime()
    if start is None or players_online():
        tick(ticks, pause)
        return
    deadline = time.time() + 30 + ticks / 10
    while (left := start + ticks - (gametime() or 0)) > 0:
        if time.time() > deadline:
            raise RuntimeError(f"the game did not advance {ticks} ticks")
        cmd(f"tick sprint {min(left, 150)}")
        for _ in range(200):
            pause(0.05)
            if "sprinting" not in cmd("tick query", "game is|The game"):
                break


# ----------------------------------------------------------------- forceload


def chunk_pieces(
    x1: int, z1: int, x2: int, z2: int, limit: int = FORCELOAD_LIMIT
) -> list[tuple[int, int, int, int]]:
    """
    Split a box of blocks into boxes of whole chunks, each small enough
    for one ``forceload`` command.

    Args:
        x1: The lowest x of the box.
        z1: The lowest z of the box.
        x2: The highest x of the box.
        z2: The highest z of the box.
        limit: The most chunks in a piece.

    Returns:
        The pieces, each as (x1, z1, x2, z2) in blocks, on chunk
        boundaries. Together they cover every chunk that the box touches.

    >>> from mciwb.commands import chunk_pieces
    >>> chunk_pieces(0, 0, 40, 20)
    [(0, 0, 47, 31)]
    >>> chunk_pieces(0, 0, 40, 20, limit=4)
    [(0, 0, 47, 15), (0, 16, 47, 31)]
    """
    cx1, cx2, cz1, cz2 = x1 // 16, x2 // 16, z1 // 16, z2 // 16
    columns = min(cx2 - cx1 + 1, limit)
    rows = max(1, limit // columns)
    pieces = []
    for cx in range(cx1, cx2 + 1, columns):
        for cz in range(cz1, cz2 + 1, rows):
            ex, ez = min(cx + columns - 1, cx2), min(cz + rows - 1, cz2)
            pieces.append((cx * 16, cz * 16, ex * 16 + 15, ez * 16 + 15))
    return pieces


def unloaded(points: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """
    Find which of some places are in chunks that are not loaded.

    Args:
        points: The places, each as (x, z).

    Returns:
        Those of *points* whose chunk has no blocks loaded, so that a
        block command there would do nothing.
    """
    return [
        (x, z)
        for x, z in points
        if "not loaded" in cmd(f"execute if block {x} 0 {z} {_AIR}")
    ]


def forceload(
    x1: int, z1: int, x2: int, z2: int, pause: Pause = time.sleep
) -> list[str]:
    """
    Forceload a box of blocks, and wait until its chunks have their blocks.

    ``forceload add`` only asks for the chunks, and a build is faster than
    the loading: a block command sent too soon does nothing. So this
    looks at the corners, the middle of each edge and the centre of the
    box until all are loaded, then lets the game run a second so that the
    chunks' entities are in too. (``execute if loaded`` does not serve
    for this: a server with nobody online does not tick, and never calls
    a chunk fully loaded.)

    The chunks stay loaded until :func:`~mciwb.commands.unforceload`, or
    ``forceload remove``, releases them.

    Args:
        x1: The lowest x of the box.
        z1: The lowest z of the box.
        x2: The highest x of the box.
        z2: The highest z of the box.
        pause: The function that waits a number of seconds. Pass
            ``lambda seconds: None`` with a fake client.

    Returns:
        The server's reply to each ``forceload add`` command: one for
        each of the box's :func:`~mciwb.commands.chunk_pieces`.

    Raises:
        RuntimeError: If the box is still not loaded after a minute.
    """
    replies = [
        cmd(f"forceload add {px1} {pz1} {px2} {pz2}")
        for px1, pz1, px2, pz2 in chunk_pieces(x1, z1, x2, z2)
    ]
    probes = [
        (x, z) for x in (x1, (x1 + x2) // 2, x2) for z in (z1, (z1 + z2) // 2, z2)
    ]
    for _ in range(120):
        if not unloaded(probes):
            break
        pause(0.5)
    else:
        raise RuntimeError(
            f"the box {x1} {z1} to {x2} {z2} is still not loaded after a minute: "
            f"{replies}"
        )
    tick(20, pause)
    return replies


def unforceload(x1: int, z1: int, x2: int, z2: int) -> list[str]:
    """
    Release the forceloaded chunks of a box of blocks.

    Args:
        x1: The lowest x of the box.
        z1: The lowest z of the box.
        x2: The highest x of the box.
        z2: The highest z of the box.

    Returns:
        The server's reply to each ``forceload remove`` command.
    """
    return [
        cmd(f"forceload remove {px1} {pz1} {px2} {pz2}")
        for px1, pz1, px2, pz2 in chunk_pieces(x1, z1, x2, z2)
    ]


_FORCELOADED = re.compile(
    r"(No|A|\d+) force loaded chunks? (was|were) found in minecraft:overworld"
    r"( at: [-\d\[\], ]+)?"
)


def forceloaded(asks: int = 1) -> set[tuple[int, int]]:
    """
    List the forceloaded chunks of the overworld.

    Args:
        asks: How many times to ask. A chunk in any of the replies
            counts. Ask twice where a chunk that is missed would be
            costly, as another RCON client can spoil a reply.

    Returns:
        The chunks, each as (chunk x, chunk z): a block's chunk is its x
        and z divided by 16, rounded down.
    """
    found: set[tuple[int, int]] = set()
    for _ in range(asks):
        reply = retry_command(
            lambda: cmd("forceload query"),
            reply_matches(_FORCELOADED),
            "forceload query",
        )
        found |= {
            (int(x), int(z)) for x, z in re.findall(r"\[(-?\d+), (-?\d+)\]", reply)
        }
    return found


@contextmanager
def forceloaded_while(
    chunks: Iterable[tuple[int, int]], pause: Pause = time.sleep
) -> Iterator[None]:
    """
    Forceload some chunks for as long as a ``with`` block runs.

    On the way in, the chunks are forceloaded and waited for, as
    :func:`~mciwb.commands.forceload` does. On the way out, those that
    were not forceloaded before are released, and only those, even if the
    block raised an exception.

    Args:
        chunks: The chunks, each as (chunk x, chunk z).
        pause: The function that waits a number of seconds. Pass
            ``lambda seconds: None`` with a fake client.

    Raises:
        RuntimeError: If a chunk has not loaded after a minute.

    Example::

        from mciwb import commands

        with commands.forceloaded_while({(10, 4), (10, 5)}):
            commands.setblock((165, 70, 70), "minecraft:lantern")
    """
    chunks = set(chunks)
    # asked twice: a chunk missed in a spoiled reply would be released
    # below as if it had been added here
    added = sorted(chunks - forceloaded(asks=2))
    try:
        for cx, cz in added:
            cmd(f"forceload add {cx * 16} {cz * 16}")
        for cx, cz in sorted(chunks):
            for _ in range(120):
                if not unloaded([(cx * 16, cz * 16)]):
                    break
                pause(0.5)
            else:
                raise RuntimeError(f"chunk {cx}, {cz} did not load")
        advance(10, pause)  # their entities too
        yield
    finally:
        for cx, cz in added:
            cmd(f"forceload remove {cx * 16} {cz * 16}")


# --------------------------------------------------------------------- cells


def runs(cells: Iterable[Cell]) -> list[Box]:
    """
    Turn a set of cells into rows along x.

    Args:
        cells: The cells, each as (x, y, z).

    Returns:
        The (first cell, last cell) of each unbroken row, sorted by y,
        then z, then x. Each is a box for one ``fill`` command.

    >>> from mciwb.commands import runs
    >>> runs({(0, 0, 0), (1, 0, 0), (3, 0, 0)})
    [((0, 0, 0), (1, 0, 0)), ((3, 0, 0), (3, 0, 0))]
    """
    out = []
    rows: dict[tuple[int, int], list[int]] = {}
    for x, y, z in cells:
        rows.setdefault((y, z), []).append(x)
    for (y, z), xs in sorted(rows.items()):
        xs.sort()
        start = prev = xs[0]
        for x in xs[1:]:
            if x != prev + 1:
                out.append(((start, y, z), (prev, y, z)))
                start = x
            prev = x
        out.append(((start, y, z), (prev, y, z)))
    return out


def boxes(cells: Iterable[Cell]) -> list[Box]:
    """
    Turn a set of cells into boxes.

    The rows of :func:`~mciwb.commands.runs` are joined across z and then
    up y where they match. No box holds more than
    :data:`~mciwb.datapack.MAX_FILL` blocks, so each is a box for one
    ``fill`` command. For anything box-like there are far fewer boxes
    than rows.

    Args:
        cells: The cells, each as (x, y, z).

    Returns:
        The (low corner, high corner) of each box, sorted.

    >>> from mciwb.commands import boxes
    >>> boxes({(x, y, z) for x in range(4) for y in range(2) for z in range(3)})
    [((0, 0, 0), (3, 1, 2))]
    """
    merged: list[Box] = []
    for axis in (2, 1):
        flat = merged if axis == 1 else runs(cells)
        merged = []
        open_: dict[tuple, Box] = {}
        for a, b in sorted(flat, key=lambda r: (r[0][axis], r[0])):
            # the part of a box that must match for two to join along axis
            key = tuple(v for i, v in enumerate(a + b) if i % 3 != axis)
            last = open_.get(key)
            if (
                last
                and last[1][axis] == a[axis] - 1
                and fill_volume(last[0], b) <= MAX_FILL
            ):
                open_[key] = (last[0], b)
            else:
                if last:
                    merged.append(last)
                open_[key] = (a, b)
        merged += open_.values()
    return sorted(merged)
