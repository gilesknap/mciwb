"""
The block placer that every builder is made with.

:class:`~mciwb.builders.Placer` sends ``setblock`` and ``fill`` commands,
checks the server's reply to each one and records the bounding box of the
blocks it was asked to place. Each builder makes a
:class:`~mciwb.builders.Placer`, places its blocks through it and returns
its :attr:`~mciwb.builders.Placer.volume`. A builder of your own can do the
same.

A reply that does not report success raises
:exc:`~mciwb.builders.BuildError`. A command that had nothing to change,
because the blocks were already there, counts as success, so building the
same thing twice is not an error.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from mcipc.rcon.enumerations import FillMode

from mciwb.builders.blockstate import Block, BlockState
from mciwb.geometry import Vec3, Volume
from mciwb.logging import log
from mciwb.threads import Client, get_client

__all__ = ["BuildError", "Placer"]

# server responses that mean the command worked, or had nothing to change
_OK = (
    "Changed the block",
    "Could not set the block",
    "Successfully filled",
    "No blocks were filled",
)


# the most blocks one fill command may change (the server's default limit)
MAX_FILL = 32768


class BuildError(RuntimeError):
    """
    The server rejected a building command.

    Raised by :class:`~mciwb.builders.Placer`, and so by every builder, when
    the reply to a ``setblock`` or ``fill`` command is not one that reports
    success. The usual causes are an unknown block or block state property,
    and a position in a chunk that is not loaded or outside the world. The
    message holds the command and the server's reply.
    :func:`~mciwb.builders.ground_heights` raises it too, when it cannot
    read the ground in a column.

    Blocks placed before the command that failed stay in the world.
    """


def _ints(pos: Vec3) -> Vec3:
    return Vec3(*pos).with_ints()


class Placer:
    """
    Place blocks, recording the bounding box of every block placed.

    Positions are rounded down to whole blocks. Blocks are given as any
    :data:`~mciwb.builders.Block`, and are sent to the server as the text
    of a :class:`~mciwb.builders.BlockState`.

    Args:
        client: The RCON client to send the commands with. Defaults to the
            client of the current thread, from :func:`~mciwb.get_client`.

    Example::

        from mciwb.imports import Item, Placer, Vec3, Volume

        def table(pos: Vec3) -> Volume:
            placer = Placer()
            placer.setblock(pos, Item.OAK_FENCE)
            placer.fill(
                pos + Vec3(-1, 1, -1), pos + Vec3(1, 1, 1), "oak_slab[type=top]"
            )
            return placer.volume
    """

    def __init__(self, client: Client | None = None) -> None:
        #: The RCON client that the commands are sent with.
        self.client = client or get_client()
        self._lo: Vec3 | None = None
        self._hi: Vec3 | None = None

    @property
    def volume(self) -> Volume:
        """
        The bounding box of everything placed so far.

        This covers every position given to
        :meth:`~mciwb.builders.Placer.setblock`,
        :meth:`~mciwb.builders.Placer.fill`,
        :meth:`~mciwb.builders.Placer.layer` and
        :meth:`~mciwb.builders.Placer.include`, including blocks that a
        command left as they were.

        Raises:
            ValueError: If nothing has been placed.
        """
        if self._lo is None or self._hi is None:
            raise ValueError("nothing has been placed")
        return Volume.from_corners(self._lo, self._hi)

    def include(self, start: Vec3, end: Vec3 | None = None) -> None:
        """
        Extend the bounding box to include a block, or a box of blocks.

        Use this for blocks placed by other means, such as
        :meth:`~mciwb.Iwb.place_door` or a command sent with the client, so
        that :attr:`~mciwb.builders.Placer.volume` covers them too. Nothing
        is sent to the server.

        Args:
            start: The block to include, or one corner of a box. Give whole
                numbers: unlike the other methods, this one does not round.
            end: The opposite corner of the box. Defaults to *start*, for a
                single block.

        Example::

            from mciwb.imports import Direction, Item, Placer, Vec3, get_world

            placer = Placer()
            pos = Vec3(0, 70, 0)
            # a door is two blocks high
            get_world().place_door(pos, Item.OAK_DOOR, Direction.SOUTH)
            placer.include(pos, pos + Direction.UP)
        """
        end = start if end is None else end
        lo = Vec3(*(min(a, b) for a, b in zip(start, end, strict=True)))
        hi = Vec3(*(max(a, b) for a, b in zip(start, end, strict=True)))
        if self._lo is None or self._hi is None:
            self._lo, self._hi = lo, hi
        else:
            self._lo = Vec3(*(min(a, b) for a, b in zip(self._lo, lo, strict=True)))
            self._hi = Vec3(*(max(a, b) for a, b in zip(self._hi, hi, strict=True)))

    def _check(self, command: str, result: str) -> str:
        log.debug(f"{command}: {result}")
        if not result.startswith(_OK):
            raise BuildError(f"{command} failed: {result}")
        return result

    def setblock(self, pos: Vec3, block: Block) -> str:
        """
        Set one block.

        Args:
            pos: The position of the block.
            block: The block to place. It may carry block state properties
                and block entity data, such as the text of a sign.

        Returns:
            The server's reply.

        Raises:
            ValueError: If *block* is a string that is not a valid block
                state.
            ~mciwb.builders.BuildError: If the server rejects the command.

        Example::

            placer.setblock(pos, "oak_stairs[half=top]")
            text = '{front_text:{messages:["Hi","","",""]}}'
            placer.setblock(pos + Vec3(0, 1, 0), "oak_sign[rotation=4]" + text)
        """
        pos = _ints(pos)
        state = str(BlockState.parse(block))
        self.include(pos)
        return self._check(f"setblock {pos} {state}", self.client.setblock(pos, state))

    def fill(
        self,
        start: Vec3,
        end: Vec3,
        block: Block,
        mode: FillMode | None = None,
        filter: str | None = None,
    ) -> str:
        """
        Fill the box between two opposite corners, inclusive.

        The server changes at most 32768 blocks in one ``fill`` command, so
        a bigger box is split in two across its longest side, again and
        again until every part is small enough, and sent as several
        commands.

        Args:
            start: One corner of the box.
            end: The opposite corner of the box.
            block: The block to fill with. Block entity data in it, as in
                ``"chest{Items:[...]}"``, is given to every block.
            mode: How to treat the blocks already in the box, a
                :class:`~mcipc.rcon.enumerations.FillMode`: for example
                ``FillMode.KEEP`` to replace only air, or
                ``FillMode.HOLLOW`` to fill only the outside of the box and
                set the inside to air. By default every block is replaced.
            filter: Only replace these blocks: a block such as
                ``"minecraft:stone"``, or a tag such as
                ``"#minecraft:logs"``. Implies ``FillMode.REPLACE``.

        Returns:
            The server's reply. For a box that was split, this is the reply
            for the last part only.

        Raises:
            ValueError: If *filter* is given with a *mode* other than
                ``FillMode.REPLACE``, or *block* is a string that is not a
                valid block state.
            ~mciwb.builders.BuildError: If the server rejects a command.
                Parts of a split box that were already filled stay filled.

        Example::

            from mciwb.imports import FillMode, Item, Placer, Vec3

            placer = Placer()
            start, end = Vec3(0, 70, 0), Vec3(6, 74, 6)
            placer.fill(start, end, Item.STONE_BRICKS, FillMode.HOLLOW)
            placer.fill(start, end, Item.MOSSY_STONE_BRICKS,
                        filter="minecraft:stone_bricks")
        """
        if filter is not None:
            if mode not in (None, FillMode.REPLACE):
                raise ValueError(f"a fill filter needs FillMode.REPLACE, not {mode}")
            mode = FillMode.REPLACE
        start, end = _ints(start), _ints(end)
        state = str(BlockState.parse(block))
        size = Volume.from_corners(start, end).size
        if size.volume > MAX_FILL:
            # split the box in two across its longest side
            axis = max(range(3), key=lambda i: size[i])
            lo, hi = Vec3(*map(min, start, end)), Vec3(*map(max, start, end))
            middle = lo[axis] + size[axis] // 2
            first_end = Vec3(*(middle - 1 if i == axis else hi[i] for i in range(3)))
            second = Vec3(*(middle if i == axis else lo[i] for i in range(3)))
            self.fill(lo, first_end, state, mode, filter)
            return self.fill(second, hi, state, mode, filter)

        self.include(start, end)
        if mode is None:
            result = self.client.fill(start, end, state)
        else:
            result = self.client.fill(start, end, state, mode=mode, filter=filter)
        return self._check(f"fill {start} {end} {state}", result)

    def layer(self, y: int, cells: Mapping[tuple[int, int], Block]):
        """
        Place one horizontal layer of blocks, given cell by cell.

        The cells of each block are grouped into rectangles, to send as few
        commands as possible: one ``fill`` for each rectangle, or one
        ``setblock`` for a rectangle that is a single cell. An empty mapping
        places nothing.

        Args:
            y: The height of the layer.
            cells: The block for each cell of the layer, keyed by
                ``(x, z)``. Cells that are not in the mapping are left as
                they are.

        Raises:
            ValueError: If a block is a string that is not a valid block
                state.
            ~mciwb.builders.BuildError: If the server rejects a command.

        Example::

            from mciwb.imports import Item, Placer

            placer = Placer()
            # a 5 by 5 chequerboard at y = 70
            placer.layer(70, {
                (x, z): Item.QUARTZ_BLOCK if (x + z) % 2 else Item.COAL_BLOCK
                for x in range(5) for z in range(5)
            })
        """
        by_state: dict[str, list[tuple[int, int]]] = {}
        for (x, z), block in cells.items():
            by_state.setdefault(str(BlockState.parse(block)), []).append((x, z))

        for state, positions in by_state.items():
            for x1, z1, x2, z2 in rectangles(positions):
                if (x1, z1) == (x2, z2):
                    self.setblock(Vec3(x1, y, z1), state)
                else:
                    self.fill(Vec3(x1, y, z1), Vec3(x2, y, z2), state)


def rectangles(cells: Iterable[tuple[int, int]]) -> list[tuple[int, int, int, int]]:
    """
    Cover a set of ``(a, b)`` grid cells with rectangles ``(a1, b1, a2, b2)``
    (inclusive). Joins runs along *a*, then stacks runs that span the same
    *a* in consecutive rows of *b*. Tries both axes and returns the shorter
    list.
    """
    cell_set = set(cells)

    def cover(swap: bool) -> list[tuple[int, int, int, int]]:
        rows: dict[int, list[int]] = {}
        for a, b in cell_set:
            if swap:
                a, b = b, a
            rows.setdefault(b, []).append(a)
        # runs along a in each row, as (a1, a2) keyed by row b
        runs: dict[int, list[tuple[int, int]]] = {}
        for b, values in rows.items():
            values.sort()
            start = prev = values[0]
            for a in values[1:] + [None]:
                if a is None or a != prev + 1:
                    runs.setdefault(b, []).append((start, prev))
                    if a is not None:
                        start = a
                if a is not None:
                    prev = a
        # stack identical runs in consecutive rows
        open_rects: dict[tuple[int, int], int] = {}  # (a1, a2) -> first row
        result = []
        for b in sorted(runs):
            current = set(runs[b])
            for span in list(open_rects):
                if span not in current or b - 1 not in runs:
                    result.append((span[0], open_rects.pop(span), span[1], b - 1))
            for span in current:
                open_rects.setdefault(span, b)
            # close spans in this row that will not continue
            if b + 1 not in runs:
                for span in list(open_rects):
                    result.append((span[0], open_rects.pop(span), span[1], b))
        if swap:
            result = [(b1, a1, b2, a2) for a1, b1, a2, b2 in result]
        return result

    if not cell_set:
        return []
    return min(cover(False), cover(True), key=len)
