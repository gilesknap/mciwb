"""
Arches that stand in a wall, and columns.

:func:`~mciwb.builders.arch` builds a round or a pointed arch between two
blocks at its feet, and can cut its opening through a wall that is already
there. :func:`~mciwb.builders.column` builds a square column, with an
optional plinth and capital. Both return the bounding box of the blocks
they placed, as a :class:`~mciwb.geometry.Volume`.

An arch has short legs, so a tall archway is an arch on top of walls or
columns: start the arch at the height where the curve should begin (the
springing line). :func:`~mciwb.builders.arch_profile` works out the shape of
an arch without building it, for example to find its height first.
"""

from __future__ import annotations

from math import ceil

from mciwb.builders.blockstate import Block
from mciwb.builders.placer import Placer
from mciwb.geometry import Vec3, Volume
from mciwb.item import Item

__all__ = ["arch", "arch_profile", "column"]

ROUND = "round"
POINTED = "pointed"


def arch_profile(
    span: int, thickness: int = 1, style: str = ROUND
) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """
    Work out the shape of an arch, without building it.

    The shape is given as ``(u, v)`` cells, where u counts across the span
    from 0 to ``span - 1`` and v counts up from the springing line, the row
    of the feet of the arch (v = 0). Nothing is sent to the server.

    Args:
        span: The outside width of the arch, in blocks.
        thickness: The thickness of the ring of the arch, in blocks.
        style: ``"round"`` (a semicircle) or ``"pointed"`` (a gothic,
            equilateral arch: two arcs whose radius is the width of the
            opening).

    Returns:
        A tuple ``(ring, opening)``: the cells of the ring of the arch, and
        the cells of the opening under it.

    Raises:
        ValueError: If *style* is not ``"round"`` or ``"pointed"``,
            *thickness* is less than 1, or *span* is less than
            ``2 * thickness + 1`` (which leaves no opening).

    Example:
        >>> ring, opening = arch_profile(7)
        >>> max(v for u, v in ring) + 1  # the height of the arch
        4
        >>> sorted(u for u, v in opening if v == 0)
        [1, 2, 3, 4, 5]
    """
    if style not in (ROUND, POINTED):
        raise ValueError(f"style must be '{ROUND}' or '{POINTED}'")
    if thickness < 1:
        raise ValueError("thickness must be at least 1")
    if span < 2 * thickness + 1:
        raise ValueError(f"span must be at least {2 * thickness + 1}")

    # the opening, measured from the middle of the span at the springing line
    half = span / 2 - thickness
    top = ceil(half * 2) + 1

    def in_opening(u: int, v: int) -> bool:
        x, y = u + 0.5 - span / 2, v + 0.5
        if style == ROUND:
            return x * x + y * y <= half * half
        radius = 2 * half
        return (x - half) ** 2 + y * y <= radius**2 and (
            x + half
        ) ** 2 + y * y <= radius**2

    opening = {(u, v) for u in range(span) for v in range(top) if in_opening(u, v)}
    ring = set()
    for u, v in opening:
        for du in range(-thickness, thickness + 1):
            for dv in range(-thickness, thickness + 1):
                cell = (u + du, v + dv)
                if 0 <= cell[0] < span and cell[1] >= 0 and cell not in opening:
                    ring.add(cell)
    return ring, opening


def _runs(values: list[int]) -> list[tuple[int, int]]:
    """consecutive runs in a sorted list of ints, as (first, last)"""
    runs: list[tuple[int, int]] = []
    for value in values:
        if runs and runs[-1][1] == value - 1:
            runs[-1] = (runs[-1][0], value)
        else:
            runs.append((value, value))
    return runs


def arch(
    start: Vec3,
    end: Vec3,
    block: Block = Item.STONE_BRICKS,
    *,
    style: str = ROUND,
    thickness: int = 1,
    depth: int = 1,
    clear: bool = False,
) -> Volume:
    """
    Build an arch standing in a vertical wall plane.

    *start* and *end* are the two outermost blocks at the foot of the arch,
    on the same y and in a line along x or along z. The arch rises from
    there: a 7 block span with the default thickness of 1 looks like this
    (``#`` is the arch, ``.`` the opening)::

          ###          y = start.y + 3
        ###.###
        #.....#
        #.....#        y = start.y: start and end are the # at each end

    Its legs are short: build walls or a :func:`~mciwb.builders.column`
    under it for a taller opening (or start it higher up).
    :func:`~mciwb.builders.arch_profile` gives the shape of any arch without
    building it.

    Args:
        start: The block at one foot of the arch.
        end: The block at the other foot, in line with *start* along x or z.
        block: The block to build the arch from.
        style: ``"round"`` (semicircular) or ``"pointed"`` (gothic).
        thickness: The thickness of the ring of the arch, in blocks.
        depth: How many blocks thick the arch is through the wall. The
            extra blocks go south of *start* and *end* (for an arch along
            x) or east of them (for an arch along z).
        clear: Also set the opening under the arch to air, for example to
            cut an arched doorway through an existing wall.

    Returns:
        The bounding box of the arch. The opening is inside it.

    Raises:
        ValueError: If *start* and *end* are at different heights, are not
            in a line along x or z, or are the same block, if *depth* is
            less than 1, or if :func:`~mciwb.builders.arch_profile` rejects
            the span, *thickness* or *style*.
        ~mciwb.builders.BuildError: If the server rejects a command, for
            example for an unknown block or an unloaded chunk.

    Example::

        from mciwb.imports import Item, Vec3, Volume, arch, get_client

        # a wall 9 wide and 6 high, with a pointed doorway cut through it
        wall = Volume.from_corners(Vec3(0, 70, 0), Vec3(8, 75, 0))
        wall.fill(get_client(), Item.STONE_BRICKS)
        arch(Vec3(2, 70, 0), Vec3(6, 70, 0), Item.CHISELED_STONE_BRICKS,
             style="pointed", clear=True)
    """
    start, end = Vec3(*start).with_ints(), Vec3(*end).with_ints()
    if start.y != end.y:
        raise ValueError("start and end must be at the same height")
    if start.x != end.x and start.z != end.z:
        raise ValueError("start and end must be in a line along x or along z")
    if start == end:
        raise ValueError("start and end must be different blocks")
    if depth < 1:
        raise ValueError("depth must be at least 1")

    along_x = start.x != end.x
    first = Vec3(min(start.x, end.x), start.y, min(start.z, end.z))
    span = int(abs(end.x - start.x) + abs(end.z - start.z)) + 1
    across = Vec3(1, 0, 0) if along_x else Vec3(0, 0, 1)
    through = Vec3(0, 0, depth - 1) if along_x else Vec3(depth - 1, 0, 0)

    ring, opening = arch_profile(span, thickness, style)
    placer = Placer()
    parts: list[tuple[set[tuple[int, int]], Block]] = [(ring, block)]
    if clear:
        parts.append((opening, Item.AIR))
    for cells, item in parts:
        for u in range(span):
            column_v = sorted(v for cu, v in cells if cu == u)
            for v1, v2 in _runs(column_v):
                bottom = first + across * u + Vec3(0, v1, 0)
                top = first + across * u + Vec3(0, v2, 0) + through
                placer.fill(bottom, top, item)

    return placer.volume


def column(
    base: Vec3,
    height: int,
    block: Block = Item.QUARTZ_PILLAR,
    *,
    width: int = 1,
    plinth: Block | None = None,
    capital: Block | None = None,
) -> Volume:
    """
    Build a square column standing at *base*.

    Args:
        base: The bottom block in the middle of the column.
        height: The total height of the column in blocks, including any
            plinth and capital.
        block: The block for the shaft.
        width: The width of the shaft, in blocks. An odd width is centred
            on *base*, an even width has its extra block to the east and
            south.
        plinth: If given, the bottom layer is this block, one block wider
            than the shaft on every side.
        capital: If given, the top layer is this block, one block wider
            than the shaft on every side.

    Returns:
        The bounding box of the column, including its plinth and capital.

    Raises:
        ValueError: If *width* is less than 1, or *height* is too small to
            hold one block of shaft as well as the plinth and capital asked
            for.
        ~mciwb.builders.BuildError: If the server rejects a command, for
            example for an unknown block or an unloaded chunk.

    Example::

        from mciwb.imports import Item, Vec3, column

        column(Vec3(0, 70, 0), 6, plinth=Item.QUARTZ_BRICKS,
               capital=Item.CHISELED_QUARTZ_BLOCK)
    """
    base = Vec3(*base).with_ints()
    if width < 1:
        raise ValueError("width must be at least 1")
    needed = 1 + (plinth is not None) + (capital is not None)
    if height < needed:
        raise ValueError(f"height must be at least {needed}")

    lo = base - Vec3((width - 1) // 2, 0, (width - 1) // 2)
    hi = lo + Vec3(width - 1, 0, width - 1)
    placer = Placer()
    bottom, top = 0, height - 1
    if plinth is not None:
        placer.fill(lo - Vec3(1, 0, 1), hi + Vec3(1, 0, 1), plinth)
        bottom += 1
    if capital is not None:
        placer.fill(lo + Vec3(-1, top, -1), hi + Vec3(1, top, 1), capital)
        top -= 1
    placer.fill(lo + Vec3(0, bottom, 0), hi + Vec3(0, top, 0), block)
    return placer.volume
