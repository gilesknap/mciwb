"""
A fake RCON client, for running a build with no server.

:class:`~mciwb.fake.FakeClient` records every command it is sent and
answers it plausibly, and :class:`~mciwb.fake.FakeWorld` holds the blocks
that the commands place. With them a build script can be run in a unit
test, two builds can be compared by their commands and their blocks, and
the result can be drawn. :func:`~mciwb.fake.offline` makes a fake client
the client of the current thread, so that :class:`~mciwb.builders.Placer`,
the builders and :meth:`~mciwb.Iwb.cmd` all send their commands to it::

    from mciwb.builders import Placer
    from mciwb.fake import FakeClient, FakeWorld, offline
    from mciwb.geometry import Vec3

    fake = FakeClient(FakeWorld((0, 0, 0), (31, 31, 31)), everything_loaded=True)
    with offline(fake):
        Placer().fill(Vec3(0, 0, 0), Vec3(4, 0, 4), "minecraft:stone")
    print(fake.commands)                    # ['fill 0 0 0 4 0 4 minecraft:stone']
    print(fake.world.name_at((2, 0, 2)))    # minecraft:stone

Import the names from this module, as none of them is in
:mod:`mciwb.imports`.

**What it simulates.**

- ``setblock`` and ``fill``, with fill's modes and a block filter. The
  filter may be one of the block tags in :data:`~mciwb.fake.TAGS`.
- ``execute if block``, which compares block names and ignores states.
- ``forceload`` (add, remove and query), with the server's limit of 256
  chunks a command. A block command outside the forceloaded chunks is
  refused as the server refuses it, so a build that works outside its
  loaded site fails here too.
- ``fillbiome``: its size limit and the loaded chunks. The boxes are kept
  in :attr:`~mciwb.fake.FakeClient.biomes`.
- ``list``, ``seed`` and ``gamerule <rule> <value>``.
- A game clock that only ``tick sprint`` moves (``time query gametime``,
  ``tick query``).
- The loading of datapacks. Given the world's ``datapacks`` folder,
  ``reload`` runs the functions of each pack's load tag. ``data modify
  storage ... set value`` and ``data get storage`` keep and give back a
  value. That is how :func:`mciwb.datapack.install` sees that its pack
  loaded.

**What it does not simulate.**

- Terrain. A cell that nothing has set reads as air: there is no ground,
  sea or sea bed, so this checks the logic of a build and not how it sits
  in a world.
- Reading blocks back. The fake client has only the ``setblock`` and
  ``fill`` command methods, so :meth:`~mciwb.Iwb.get_block` and
  :func:`~mciwb.render.scan` over RCON, which read blocks with the
  client's ``loot`` method, raise :exc:`AttributeError`. ``clone`` sent
  as text is recorded, gets an empty reply and copies nothing. Read the
  blocks from the :class:`~mciwb.fake.FakeWorld`.
- Entities, players' positions, scoreboards, bossbars, and ``data`` on
  anything but the one storage form above.
- Datapack functions. Nothing ticks, ``function`` is only recorded, and
  ``reload`` runs only the load tags' functions, whose block and storage
  commands take effect.
- Physics and block updates: water does not flow, sand does not fall and
  redstone does nothing.
- Errors. A block name is not checked, a command that the fake does not
  know is recorded and answered with an empty reply, and no command raises
  an exception. ``fill`` always replies that it filled 1 block, and its
  ``destroy`` mode drops nothing.
- Other RCON clients: no reply is ever lost or garbled.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
from mcipc.rcon.enumerations import FillMode

from mciwb.blockgrid import BlockGrid
from mciwb.geometry import Vec3
from mciwb.threads import thread_local

__all__ = [
    "AIR",
    "FILLBIOME_LIMIT",
    "FORCELOAD_LIMIT",
    "NOT_LOADED",
    "TAGS",
    "FakeClient",
    "FakeWorld",
    "offline",
]

#: The name of air, which is how a cell that nothing has set reads.
AIR = "minecraft:air"

#: The server's reply to a block command in a chunk that is not loaded.
NOT_LOADED = "That position is not loaded"

#: The most chunks that one ``forceload`` command may name (the server's
#: limit).
FORCELOAD_LIMIT = 256

#: The most blocks that one ``fillbiome`` command may cover, counted in
#: whole 4 x 4 x 4 cells (the server's limit).
FILLBIOME_LIMIT = 32768

_CORALS = ("tube", "brain", "bubble", "fire", "horn")

#: The block tags that a ``fill`` filter may name, with the blocks of each
#: as far as the fake world can hold them: it has no plants and no lava.
#: Add a tag here to use it in a filter.
TAGS: dict[str, set[str]] = {
    "#minecraft:replaceable": {AIR, "minecraft:water"},
    "#minecraft:coral_blocks": {f"minecraft:{c}_coral_block" for c in _CORALS},
    "#minecraft:wall_corals": {f"minecraft:{c}_coral_wall_fan" for c in _CORALS},
    "#minecraft:corals": {
        f"minecraft:{c}_coral{kind}" for c in _CORALS for kind in ("", "_fan")
    },
}

Cell = tuple[int, int, int]


def _ints(v: Any) -> Cell:
    return int(v[0]), int(v[1]), int(v[2])


def _name(block: str) -> str:
    """a block without its states and NBT, with its namespace"""
    name = block.partition("[")[0].partition("{")[0]
    return name if ":" in name else f"minecraft:{name}"


class FakeWorld:
    """
    The blocks inside a box, as the text that placed them.

    Each cell holds the block that was last set there, with its states and
    NBT, or ``""`` if nothing has set it. Outside the box there is
    nothing: setting a block there does nothing, and reading one gives
    ``""``.

    Positions are anything with three numbers, such as a tuple or a
    :class:`~mciwb.geometry.Vec3`.

    Args:
        lo: The low corner of the box, as (x, y, z).
        hi: The high corner. Both corners are in the box.

    Example::

        from mciwb.fake import FakeWorld

        world = FakeWorld((0, 0, 0), (15, 15, 15))
        world.fill((0, 0, 0), (15, 0, 15), "minecraft:stone")
        world.setblock((3, 1, 3), "minecraft:oak_stairs[facing=east]")
        print(world.at((3, 1, 3)))        # minecraft:oak_stairs[facing=east]
        print(world.name_at((3, 2, 3)))   # minecraft:air
    """

    def __init__(self, lo: Cell, hi: Cell) -> None:
        #: The low corner of the box.
        self.lo = np.array(lo)
        #: The size of the box along x, y and z.
        self.shape = tuple(int(h - lo_ + 1) for lo_, h in zip(lo, hi, strict=True))
        #: The block of each cell, indexed by its offset from
        #: :attr:`~mciwb.fake.FakeWorld.lo`. ``""`` is a cell that nothing
        #: has set.
        self.blocks = np.full(self.shape, "", dtype=object)

    def _box(self, a: Any, b: Any) -> tuple[slice, ...] | None:
        a, b = np.array(_ints(a)), np.array(_ints(b))
        lo = np.minimum(a, b) - self.lo
        hi = np.maximum(a, b) - self.lo + 1
        lo = np.maximum(lo, 0)
        hi = np.minimum(hi, self.shape)
        if (hi <= lo).any():
            return None
        return tuple(slice(int(s), int(e)) for s, e in zip(lo, hi, strict=True))

    def setblock(self, pos: Any, block: str) -> None:
        """
        Set the block of one cell.

        Args:
            pos: The position of the cell.
            block: The block, with any states and NBT.
        """
        box = self._box(pos, pos)
        if box is not None:
            self.blocks[box] = block

    def fill(
        self,
        a: Any,
        b: Any,
        block: str,
        mode: FillMode | str | None = None,
        filter: str | None = None,
    ) -> None:
        """
        Set the blocks of a box, as the ``fill`` command does.

        The part of the box that is outside the world is ignored.

        Args:
            a: One corner of the box.
            b: The opposite corner. Both corners are in the box.
            block: The block, with any states and NBT.
            mode: The mode of the fill, as a
                :class:`mcipc.rcon.enumerations.FillMode` or its text.
                ``keep`` sets only the cells that are air or unset.
                ``outline`` sets only the faces of the box, and ``hollow``
                also sets the inside to air. ``replace`` (the default) and
                ``destroy`` set every cell.
            filter: With ``replace``, set only the cells that hold this
                block (compared by name, without states), or a block of
                this tag from :data:`~mciwb.fake.TAGS`.

        Raises:
            ValueError: If *filter* is a tag that is not in
                :data:`~mciwb.fake.TAGS`, or *mode* is not a fill mode.
        """
        box = self._box(a, b)
        if box is None:
            return
        view = self.blocks[box]
        mode = FillMode(mode) if mode is not None else FillMode.REPLACE
        if mode == FillMode.KEEP:
            view[(view == "") | (view == AIR)] = block
        elif mode in (FillMode.HOLLOW, FillMode.OUTLINE):
            # (the outline of the whole box, clipped to the world)
            inner = np.zeros(view.shape, bool)
            if all(s > 2 for s in view.shape):
                inner[1:-1, 1:-1, 1:-1] = True
            if mode == FillMode.HOLLOW:
                view[inner] = AIR
            view[~inner] = block
        elif filter:
            if filter.startswith("#") and filter not in TAGS:
                raise ValueError(f"the fake world does not know the tag {filter}")
            wanted = TAGS.get(filter, {_name(filter)})
            names = np.vectorize(lambda s: _name(s) if s else AIR, otypes=[object])(
                view
            )
            view[np.isin(names, list(wanted))] = block
        else:
            view[...] = block

    def at(self, pos: Any) -> str:
        """
        Get the block that was placed in a cell.

        Args:
            pos: The position of the cell.

        Returns:
            The block, with its states and NBT as they were given, or
            ``""`` if nothing has set the cell or it is outside the box.
        """
        box = self._box(pos, pos)
        return "" if box is None else self.blocks[box][0, 0, 0]

    def name_at(self, pos: Any) -> str:
        """
        Get the name of the block in a cell.

        Args:
            pos: The position of the cell.

        Returns:
            The block's name with its namespace and without its states,
            such as ``"minecraft:oak_stairs"``. A cell that nothing has
            set is ``"minecraft:air"``.
        """
        block = self.at(pos)
        return _name(block) if block else AIR

    def grid(self, lo: Any = None, hi: Any = None) -> BlockGrid:
        """
        Get the blocks as a :class:`~mciwb.BlockGrid`, to draw them.

        Args:
            lo: One corner of the box to get. By default, the whole world.
            hi: The opposite corner, needed with *lo*.

        Returns:
            The names of the blocks, without their states, for
            :func:`mciwb.render.render`.
        """
        box = self._box(lo, hi) if lo is not None else (slice(None),) * 3
        assert box is not None
        names = np.vectorize(lambda s: _name(s) if s else AIR)(self.blocks[box])
        origin = [int(b.start or 0) + int(o) for b, o in zip(box, self.lo, strict=True)]
        return BlockGrid.from_blocks(names, Vec3(*origin))

    def dump(self) -> list[str]:
        """
        List every cell that was set.

        Returns:
            A line for each cell, as ``"x y z block"``, sorted as text.
            Two builds placed the same blocks if their dumps are equal.
        """
        out = []
        for idx in zip(*np.nonzero(self.blocks != ""), strict=True):
            x, y, z = (int(i + o) for i, o in zip(idx, self.lo, strict=True))
            out.append(f"{x} {y} {z} {self.blocks[idx]}")
        return sorted(out)


class FakeClient:
    """
    A fake RCON client that records every command and answers it plausibly.

    It stands in for :class:`~mciwb.Client` with no server: make it the
    client of the thread with :func:`~mciwb.fake.offline`, or pass it to
    :class:`~mciwb.builders.Placer`. See :mod:`mciwb.fake` for what it
    simulates and what it does not.

    Block commands work only in chunks that a ``forceload`` command has
    loaded, unless *everything_loaded* is set.

    Args:
        world: The blocks that the commands place.
        players: The names that ``list`` reports as online.
        everything_loaded: Let block commands work anywhere, with no
            ``forceload``.
        datapacks_dir: The fake world's ``datapacks`` folder, which
            ``reload`` reads. With None, ``reload`` does nothing.
        seed: The world seed that ``seed`` reports.

    Example::

        from mciwb.fake import NOT_LOADED, FakeClient, FakeWorld

        fake = FakeClient(FakeWorld((0, 0, 0), (31, 31, 31)))
        assert fake.run("setblock 1 2 3 stone") == NOT_LOADED
        fake.run("forceload add 0 0 31 31")
        assert fake.run("setblock 1 2 3 stone") == "Changed the block at 1, 2, 3"
        assert fake.run("execute if block 1 2 3 stone") == "Test passed"
        print(fake.commands)
    """

    def __init__(
        self,
        world: FakeWorld,
        players: tuple[str, ...] = (),
        everything_loaded: bool = False,
        datapacks_dir: Path | str | None = None,
        seed: int = 0,
    ) -> None:
        #: The blocks that the commands place.
        self.world = world
        #: The names that ``list`` reports as online.
        self.players = list(players)
        #: Whether block commands work in chunks that are not forceloaded.
        self.everything_loaded = everything_loaded
        #: The world seed that ``seed`` reports.
        self.seed = seed
        #: Every command that was sent, in order.
        self.commands: list[str] = []
        #: The reply to each of :attr:`~mciwb.fake.FakeClient.commands`.
        self.replies: list[str] = []
        #: The chunks that ``forceload`` has loaded, as (chunk x, chunk z).
        self.forceloaded: set[tuple[int, int]] = set()
        #: The fake world's ``datapacks`` folder, read on ``reload``, or
        #: None.
        self.datapacks_dir = Path(datapacks_dir) if datapacks_dir else None
        #: What ``data modify storage`` has set: the SNBT text of each
        #: value, by (storage, path).
        self.storage: dict[tuple[str, str], str] = {}
        #: The game time in ticks, which only ``tick sprint`` moves.
        self.gametime = 0
        #: Each box that ``fillbiome`` has set, as (corner, corner, biome).
        self.biomes: list[tuple[tuple, tuple, str]] = []
        self.host, self.port, self.passwd = "fake", 0, ""

    def connect(self, retry: bool = True) -> None:
        """
        Do nothing: there is no server to connect to.

        Args:
            retry: Ignored.
        """

    def loaded(self, a: Any, b: Any = None) -> bool:
        """
        Check that the chunks of a position, or of a box, are loaded.

        Args:
            a: The position, or one corner of the box.
            b: The opposite corner of the box.

        Returns:
            True if every chunk is forceloaded, or the client was made
            with *everything_loaded*.
        """
        if self.everything_loaded:
            return True
        a = _ints(a)
        b = _ints(b) if b is not None else a
        cx1, cx2 = sorted((a[0] // 16, b[0] // 16))
        cz1, cz2 = sorted((a[2] // 16, b[2] // 16))
        return all(
            (cx, cz) in self.forceloaded
            for cx in range(cx1, cx2 + 1)
            for cz in range(cz1, cz2 + 1)
        )

    # the two commands that mciwb and its Placer send by method
    def setblock(self, pos: Any, block: Any, mode: Any = None) -> str:
        """
        Place a block, as the client's ``setblock`` method does.

        Args:
            pos: The position of the block.
            block: The block, with any states and NBT.
            mode: Ignored.

        Returns:
            The reply: that the block was changed, or
            :data:`~mciwb.fake.NOT_LOADED`.
        """
        x, y, z = _ints(pos)
        self.commands.append(f"setblock {x} {y} {z} {block}")
        self.replies.append(self._setblock((x, y, z), str(block)))
        return self.replies[-1]

    def fill(
        self,
        a: Any,
        b: Any,
        block: Any,
        mode: FillMode | str | None = None,
        filter: str | None = None,
    ) -> str:
        """
        Fill a box, as the client's ``fill`` method does.

        Args:
            a: One corner of the box.
            b: The opposite corner. Both corners are in the box.
            block: The block, with any states and NBT.
            mode: The mode of the fill (see
                :meth:`~mciwb.fake.FakeWorld.fill`).
            filter: The block or tag to replace.

        Returns:
            The reply: that 1 block was filled, whatever the size of the
            box, or :data:`~mciwb.fake.NOT_LOADED`.
        """
        a, b = _ints(a), _ints(b)
        extra = f" {FillMode(mode).value}" if mode is not None else ""
        extra += f" {filter}" if filter else ""
        self.commands.append(f"fill {' '.join(map(str, a + b))} {block}{extra}")
        self.replies.append(self._fill(a, b, str(block), mode, filter))
        return self.replies[-1]

    def _setblock(self, pos: Cell, block: str) -> str:
        if not self.loaded(pos):
            return NOT_LOADED
        self.world.setblock(pos, block)
        return f"Changed the block at {pos[0]}, {pos[1]}, {pos[2]}"

    def _fill(
        self,
        a: Any,
        b: Any,
        block: str,
        mode: FillMode | str | None = None,
        filter: str | None = None,
    ) -> str:
        if not self.loaded(a, b):
            return NOT_LOADED
        self.world.fill(a, b, block, mode, filter)
        return "Successfully filled 1 block(s)"

    def run(self, command: str, *args: str) -> str:
        """
        Record a command and answer it.

        Args:
            command: The command, or its first word, with no leading
                slash.
            *args: More words of the command, joined to *command* with
                spaces.

        Returns:
            The reply: what the server would say for the commands that
            are simulated, and ``""`` for any other.
        """
        command = " ".join((command, *args))
        self.commands.append(command)
        self.replies.append(self._answer(command))
        return self.replies[-1]

    def run_raw(self, command: str, *args: str) -> str:
        """
        Record a command and answer it, as :meth:`~mciwb.fake.FakeClient.run`
        does.

        The fake client raises no exception for an error reply, so the two
        methods are the same. :meth:`~mciwb.Iwb.cmd` sends its commands
        with this one.

        Args:
            command: The command, or its first word, with no leading
                slash.
            *args: More words of the command.

        Returns:
            The reply.
        """
        return self.run(command, *args)

    def cmd(self, cmd: str, /) -> str:
        """
        Record a whole command and answer it.

        This makes the client a world for
        :func:`mciwb.datapack.install`, as :meth:`~mciwb.Iwb.cmd` makes an
        :class:`~mciwb.Iwb` one.

        Args:
            cmd: The command, with no leading slash.

        Returns:
            The reply.
        """
        return self.run(cmd)

    def _answer(self, command: str) -> str:
        word = command.split(" ", 1)[0]
        if word == "list":
            names = ", ".join(self.players)
            return (
                f"There are {len(self.players)} of a max of 20 players online: {names}"
            )
        if word == "seed":
            return f"Seed: [{self.seed}]"
        if word == "forceload":
            return self._forceload(command.split()[1:])
        if m := re.match(r"setblock (\S+) (\S+) (\S+) (.+)", command):
            return self._setblock(_ints(m.groups()[:3]), m.group(4))
        if m := re.match(
            r"fill((?: -?\d+){6}) (\S+)"
            r"(?: (destroy|hollow|keep|outline|replace)(?: (\S+))?)?$",
            command,
        ):
            c = [int(v) for v in m.group(1).split()]
            return self._fill(c[:3], c[3:], m.group(2), m.group(3), m.group(4))
        if m := re.match(r"fillbiome((?: -?\d+){6}) (\S+)$", command):
            c = [int(v) for v in m.group(1).split()]
            if not self.loaded(c[:3], c[3:]):
                return NOT_LOADED
            lo, hi = np.minimum(c[:3], c[3:]) // 4, np.maximum(c[:3], c[3:]) // 4
            size = int(np.prod((hi - lo + 1) * 4))
            if size > FILLBIOME_LIMIT:
                return (
                    "Too many blocks in the specified area "
                    f"(maximum {FILLBIOME_LIMIT}, specified {size})"
                )
            self.biomes.append((tuple(c[:3]), tuple(c[3:]), m.group(2)))
            return f"{size // 64} biome entries set between {c[:3]} and {c[3:]}"
        if m := re.match(r"execute if block (\S+) (\S+) (\S+) (\S+)$", command):
            pos = _ints(m.groups()[:3])
            if not self.loaded(pos):
                return NOT_LOADED
            same = self.world.name_at(pos) == _name(m.group(4))
            return "Test passed" if same else "Test failed"
        if m := re.match(r"data modify storage (\S+) (\S+) set value (.+)", command):
            self.storage[m.group(1), m.group(2)] = m.group(3)
            return f"Modified storage {m.group(1)}"
        if m := re.match(r"data get storage (\S+) (\S+)$", command):
            if m.groups() not in self.storage:
                return f"Found no elements matching {m.group(2)}"
            value = self.storage[m.group(1), m.group(2)]
            return f"Storage {m.group(1)} has the following contents: {value}"
        if word == "reload":
            self._load_packs()
            return "Reloading!"
        if m := re.match(r"tick sprint (\d+)$", command):
            self.gametime += int(m.group(1))
            return f"Sprinting {m.group(1)} ticks"
        if command == "tick query":
            return "The game is running normally"
        if command == "time query gametime":
            return f"The game time is {self.gametime} tick(s)"
        if word == "gamerule":
            return (
                f"Game rule {command.split()[1]} is now set to: {command.split()[-1]}"
            )
        return ""

    def _load_packs(self) -> None:
        """run the functions of every pack's load tag, as a reload does"""
        if self.datapacks_dir is None:
            return
        for tag in sorted(
            self.datapacks_dir.glob("*/data/minecraft/tags/function/load.json")
        ):
            pack = tag.parents[4]
            for name in json.loads(tag.read_text())["values"]:
                namespace, _, path = name.partition(":")
                file = pack / "data" / namespace / "function" / f"{path}.mcfunction"
                for line in file.read_text().splitlines():
                    if line and not line.startswith("#"):
                        self._answer(line)

    def _forceload(self, args: list[str]) -> str:
        """``forceload add|remove x1 z1 [x2 z2]`` and ``forceload remove all``"""
        if args == ["query"]:
            chunks = ", ".join(f"[{x}, {z}]" for x, z in sorted(self.forceloaded))
            n = len(self.forceloaded)
            where = "minecraft:overworld"
            if n == 0:
                return f"No force loaded chunks were found in {where}"
            if n == 1:
                return f"A force loaded chunk was found in {where} at: {chunks}"
            return f"{n} force loaded chunks were found in {where} at: {chunks}"
        if args[:2] == ["remove", "all"]:
            self.forceloaded.clear()
            return "Unmarked all force loaded chunks in minecraft:overworld"
        if args[0] not in ("add", "remove") or len(args) not in (3, 5):
            return ""
        x1, z1 = int(args[1]), int(args[2])
        x2, z2 = (int(args[3]), int(args[4])) if len(args) == 5 else (x1, z1)
        chunks = {
            (cx, cz)
            for cx in range(min(x1, x2) // 16, max(x1, x2) // 16 + 1)
            for cz in range(min(z1, z2) // 16, max(z1, z2) // 16 + 1)
        }
        if len(chunks) > FORCELOAD_LIMIT:
            return (
                "Too many chunks in the specified area "
                f"(maximum {FORCELOAD_LIMIT}, specified {len(chunks)})"
            )
        if args[0] == "add":
            self.forceloaded |= chunks
            return (
                f"Marked {len(chunks)} chunks in minecraft:overworld to be force loaded"
            )
        self.forceloaded -= chunks
        return f"Unmarked {len(chunks)} chunks in minecraft:overworld for force loading"


@contextmanager
def offline(client: FakeClient) -> Iterator[FakeClient]:
    """
    Make a fake client the client of the current thread, for a while.

    Inside the ``with`` block, :func:`~mciwb.get_client` returns *client*,
    so everything in mciwb that sends a command sends it there. Afterwards
    the thread has the client it had before, or none if it had none, even
    if the block raised an exception.

    Only the current thread is changed. A thread started with
    :func:`~mciwb.new_thread` makes a client of its own.

    Args:
        client: The fake client to use.

    Yields:
        *client*.

    Example::

        from mciwb.builders import Placer
        from mciwb.fake import FakeClient, FakeWorld, offline
        from mciwb.geometry import Vec3

        world = FakeWorld((0, 60, 0), (15, 80, 15))
        with offline(FakeClient(world, everything_loaded=True)) as fake:
            Placer().setblock(Vec3(1, 64, 1), "minecraft:lantern")
        assert fake.commands == ["setblock 1 64 1 minecraft:lantern"]
    """
    missing = object()
    previous = getattr(thread_local, "client", missing)
    thread_local.client = client
    try:
        yield client
    finally:
        if previous is missing:
            del thread_local.client
        else:
            thread_local.client = previous
