"""
Stairways and roads along a path.

A path is a polyline: a list of points, where each straight section runs
along x or along z (not diagonally). Turn corners by adding a point at the
corner. The path is the line of blocks that people walk on top of, and it is
*width* blocks wide, centred on the line (an even width has its extra block
on the right, looking along the path).

:func:`~mciwb.builders.stairway` builds at the heights of its points,
climbing between them. :func:`~mciwb.builders.road` ignores their heights
and lays its blocks in the ground, following the terrain. Both return the
bounding box of the blocks they placed, as a :class:`~mciwb.geometry.Volume`.
:func:`~mciwb.builders.trace_path` gives the blocks along the middle of a
path without building anything.

The middle and the outside of a wide path climb one block at a time round a
corner, but the inside of the corner is shorter, so it climbs too steeply
to walk up. For a wide stairway that is easy to walk all the way across,
make it level for a few blocks either side of each corner.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from mcipc.rcon.enumerations import FillMode

from mciwb.builders.blockstate import (
    Block,
    BlockState,
    facing_name,
    full_block_of,
    stair_shapes,
)
from mciwb.builders.placer import Placer, rectangles
from mciwb.builders.terrain import Heightmap, ground_heights
from mciwb.geometry import Vec3, Volume
from mciwb.item import Item

__all__ = ["PathStep", "road", "stairway", "trace_path"]


@dataclass(frozen=True)
class PathStep:
    """
    One block along the middle of a path.

    :func:`~mciwb.builders.trace_path` returns a list of these, in order
    along the path.
    """

    #: The position of the block.
    pos: Vec3
    #: The horizontal direction of travel into this block (out of it, for
    #: the first block): a unit vector along x or z, equal to one of
    #: ``Direction.NORTH``, ``EAST``, ``SOUTH`` and ``WEST``.
    direction: Vec3


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


def trace_path(points: Sequence[Vec3]) -> list[PathStep]:
    """
    List the blocks along the middle of a path through some points.

    The heights of the blocks are spread evenly between the heights of the
    points. In a section that climbs (or descends) by less than its length,
    the last block before each point (the first block after it, when
    descending) stays level, so that a corner is a landing.

    Nothing is sent to the server. :func:`~mciwb.builders.stairway` and
    :func:`~mciwb.builders.road` use this to follow their paths.

    Args:
        points: The start of the path, each corner and the end, in order.
            Each section between two points runs along x or along z, and
            climbs or descends at most one block for each block along it.
            Positions are rounded down to whole blocks, and a point that
            repeats the one before it is ignored.

    Returns:
        One :class:`~mciwb.builders.PathStep` for each block of the path,
        from the first point to the last.

    Raises:
        ValueError: If there are fewer than two points, a section is
            diagonal or vertical, a section climbs or descends more than
            one block for each block along it, or all the points are the
            same block.

    Example:
        >>> steps = trace_path([Vec3(0, 64, 0), Vec3(4, 66, 0)])
        >>> [tuple(step.pos) for step in steps]
        [(0, 64, 0), (1, 65, 0), (2, 65, 0), (3, 66, 0), (4, 66, 0)]
        >>> steps[1].direction
        Vec3(x=1, y=0, z=0)
    """
    points = [Vec3(*p).with_ints() for p in points]
    if len(points) < 2:
        raise ValueError("a path needs at least two points")
    steps = [PathStep(points[0], Vec3(0, 0, 0))]
    for p, q in zip(points, points[1:], strict=False):
        dx, dz, rise = int(q.x - p.x), int(q.z - p.z), int(q.y - p.y)
        if dx and dz:
            raise ValueError(f"{p} to {q} is diagonal: run along x or z only")
        length = abs(dx) + abs(dz)
        if length == 0:
            if rise:
                raise ValueError(f"{p} to {q} is vertical")
            continue
        if abs(rise) > length:
            raise ValueError(
                f"{p} to {q} climbs {abs(rise)} blocks in {length}: stairs "
                "climb at most one block for each block along"
            )
        direction = Vec3(_sign(dx), 0, _sign(dz))
        for k in range(1, length + 1):
            # ceil(rise * k / length): climbs start at once, descents finish
            # at the end, so there is a level block at each corner
            y = p.y - (-rise * k // length)
            steps.append(PathStep(p + direction * k + Vec3(0, y - p.y, 0), direction))
    if len(steps) < 2:
        raise ValueError("the path has no length")
    steps[0] = PathStep(steps[0].pos, steps[1].direction)
    return steps


def _offsets(width: int) -> range:
    if width < 1:
        raise ValueError("width must be at least 1")
    return range(-((width - 1) // 2), width // 2 + 1)


def _right(direction: Vec3) -> Vec3:
    """the horizontal direction to the right of *direction*"""
    return Vec3(-direction.z, 0, direction.x)


def _spread(steps: list[PathStep], width: int) -> dict[tuple[int, int], list[int]]:
    """
    Widen the path: map each (x, z) of the widened path to the indices of
    the steps whose blocks are in that column. Corners get a square of the
    corner step.

    Where the rows of nearby steps overlap at a corner, each step keeps
    its own middle block, and otherwise the earlier step wins. A path that
    comes back over a column later on (a spiral, a switchback) gets a block
    for each pass, unless the passes are at the same height.
    """
    offsets = _offsets(width)
    cells: dict[tuple[int, int], list[int]] = {}

    def claim(x: int, z: int, i: int) -> None:
        owners = cells.setdefault((x, z), [])
        y = steps[i].pos.y
        if any(abs(i - j) <= width or steps[j].pos.y == y for j in owners):
            return
        owners.append(i)

    # every step keeps its own middle block, so the middle of the path climbs
    # one block at a time round a corner, even where the row of the corner
    # step crosses the middle of the steps after it. Then the rest of each
    # row, then the corners
    for o in sorted(offsets, key=abs):
        for i, step in enumerate(steps):
            pos = step.pos + _right(step.direction) * o
            claim(int(pos.x), int(pos.z), i)
    corners = [
        i for i in range(len(steps) - 1) if steps[i + 1].direction != steps[i].direction
    ]
    for i in corners:
        # fill the gap on the outside of the corner: the square spanned by
        # the rows of the sections either side, so that an even width keeps
        # its extra block on the right of both sections
        pos = steps[i].pos
        right_in = _right(steps[i].direction)
        right_out = _right(steps[i + 1].direction)
        for a in offsets:
            for b in offsets:
                p = pos + right_in * a + right_out * b
                claim(int(p.x), int(p.z), i)
    return cells


def stairway(
    points: Sequence[Vec3],
    stairs: Block = Item.STONE_BRICK_STAIRS,
    *,
    landing: Block | None = None,
    width: int = 1,
    support: Block | None = None,
    clearance: int = 0,
) -> Volume:
    """
    Build a stairway along a path, climbing between the heights of its points.

    Each point is a block of the walkway, the block that people stand on, so
    the walkway's surface is one block above it. Each section between two
    points climbs (or descends) at most one block for each block along it.
    Where a block is higher than the one before it there is a stairs block
    (facing the way up), elsewhere a level *landing* block. So *points* at
    the same height give a level path.

    The path may pass over itself, as in a spiral staircase round a tower
    or a switchback: each pass gets its own blocks. Choose the points so
    that there is headroom between one pass and the next one above it.

    For example, from (0, 64, 0) east to (4, 66, 0)::

                      ◢ #    y = 66: stairs, then a landing at the end
                  ◢ #        y = 65: stairs, landing
                #            y = 64: a landing at the start

    Args:
        points: The walkway blocks at the start, each corner and the end.
            Each section runs along x or along z, see
            :func:`~mciwb.builders.trace_path`.
        stairs: The stairs to climb with.
        landing: The block for the level parts. Defaults to the full block
            matching *stairs*, from :func:`~mciwb.builders.full_block_of`:
            ``Item.STONE_BRICKS`` for the default stairs.
        width: The width of the stairway, in blocks. It is centred on the
            path, and an even width has its extra block on the right,
            looking along the path.
        support: If given, fill the space under the stairway with this
            block, down to the height of its lowest block (only replacing
            air). Where the stairway passes over itself, the support stops
            above the headroom of the pass below. By default nothing is
            built under the stairway.
        clearance: Set this many blocks above the walkway to air, to make
            headroom through the terrain. The default, 0, clears nothing.

    Returns:
        The bounding box of the stairway, including its support and the
        space it cleared.

    Raises:
        ValueError: If the path is not valid (see
            :func:`~mciwb.builders.trace_path`), *width* is less than 1, or
            *landing* is not given and *stairs* is not a stairs block with
            a matching full block.
        ~mciwb.builders.BuildError: If the server rejects a command, for
            example for an unknown block or an unloaded chunk.

    Example::

        from mciwb.imports import Item, Vec3, stairway

        # up 4 blocks going east, a level corner, then up 3 going south
        steps = stairway(
            [Vec3(0, 64, 0), Vec3(5, 68, 0), Vec3(7, 68, 0), Vec3(7, 71, 4)],
            Item.SANDSTONE_STAIRS,
            width=2,
            support=Item.SANDSTONE,
            clearance=3,
        )
    """
    steps = trace_path(points)
    landing_state = BlockState.parse(
        full_block_of(stairs) if landing is None else landing
    )
    stairs_state = BlockState.of(stairs, half="bottom")

    # a stairs block on the higher block of each step up or down, facing
    # away from the lower block. A block between two lower blocks stays flat
    facing: dict[int, str | None] = {}
    for i in range(1, len(steps)):
        rise = steps[i].pos.y - steps[i - 1].pos.y
        if rise > 0:
            upper, toward = i, steps[i].direction
        elif rise < 0:
            upper, toward = i - 1, -steps[i].direction
        else:
            continue
        facing[upper] = None if upper in facing else facing_name(toward)

    cells = _spread(steps, width)
    blocks: dict[int, dict[tuple[int, int], str | None]] = {}  # y -> cells
    for (x, z), owners in cells.items():
        for i in owners:
            blocks.setdefault(int(steps[i].pos.y), {})[(x, z)] = facing.get(i)

    placer = Placer()
    if clearance > 0:
        for y, layer in sorted(blocks.items()):
            for ax, az, bx, bz in rectangles(layer):
                placer.fill(Vec3(ax, y + 1, az), Vec3(bx, y + clearance, bz), Item.AIR)
    if support is not None:
        # support each block down to the lowest block of the stairway, or,
        # where the stairway passes under itself, down to just above the
        # headroom of the pass below
        headroom = max(clearance, 2)
        lowest = min(blocks)
        for y, layer in sorted(blocks.items()):
            by_bottom: dict[int, list[tuple[int, int]]] = {}
            for x, z in layer:
                below = [
                    int(steps[i].pos.y) for i in cells[(x, z)] if steps[i].pos.y < y
                ]
                bottom = max(below) + headroom + 1 if below else lowest
                by_bottom.setdefault(bottom, []).append((x, z))
            for bottom, columns in by_bottom.items():
                if bottom > y - 1:
                    continue
                for ax, az, bx, bz in rectangles(columns):
                    placer.fill(
                        Vec3(ax, bottom, az),
                        Vec3(bx, y - 1, bz),
                        support,
                        FillMode.KEEP,
                    )
    for y, layer in sorted(blocks.items()):
        stair_cells = {pos: f for pos, f in layer.items() if f is not None}
        shapes = stair_shapes(stair_cells)
        placer.layer(
            y,
            {
                pos: landing_state
                if f is None
                else stairs_state.with_props(facing=f, shape=shapes[pos])
                for pos, f in layer.items()
            },
        )
    return placer.volume


def road(
    points: Sequence[Vec3],
    block: Block = Item.DIRT_PATH,
    *,
    width: int = 3,
    border: Block | None = None,
    clearance: int = 2,
    heightmap: Heightmap | str = Heightmap.MOTION_BLOCKING_NO_LEAVES,
) -> Volume:
    """
    Build a road along a path, following the terrain.

    Each block of the road replaces the top ground block of its column, so
    the road does not smooth the terrain: it steps up and down with it. Use
    :func:`~mciwb.builders.stairway` for a path at fixed heights.

    The ground is read with :func:`~mciwb.builders.ground_heights`, so
    every column of the road must be in a loaded chunk.

    Args:
        points: The start, each corner and the end of the road, as
            :class:`~mciwb.geometry.Vec3`. Their y is ignored. Each section runs
            along x or along z, see :func:`~mciwb.builders.trace_path`.
        block: The road surface.
        width: The width of the road, in blocks. It is centred on the
            path, and an even width has its extra block on the right,
            looking along the path.
        border: If given, the block along both edges of the road, in place
            of *block*. The edges are part of the *width*, so a road less
            than 3 wide is all border.
        clearance: Set this many blocks above the road to air, clearing
            grass, flowers and snow. 0 clears nothing.
        heightmap: What counts as the ground: a
            :class:`~mciwb.builders.Heightmap` or its name. The default
            ignores leaves, but the road goes over the top of water.

    Returns:
        The bounding box of the road and the space it cleared.

    Raises:
        ValueError: If the path is not valid (see
            :func:`~mciwb.builders.trace_path`), *width* is less than 1, or
            *heightmap* is not the name of a heightmap.
        ~mciwb.builders.BuildError: If a column of the road is not in a
            loaded chunk, or the server rejects a command, for example for
            an unknown block.

    Example::

        from mciwb.imports import Item, Vec3, road

        # the y of the points does not matter
        path = [Vec3(0, 0, 0), Vec3(20, 0, 0), Vec3(20, 0, 15)]
        road(path, Item.GRAVEL, width=5, border=Item.COBBLESTONE)
    """
    steps = trace_path([Vec3(p.x, 0, p.z) for p in points])
    cells = _spread(steps, width)
    ground = ground_heights(cells, heightmap)

    # the edges are cells next to a cell that is not road, except beyond
    # the two ends of the road
    caps = set()
    for step, outward in ((steps[0], -1), (steps[-1], 1)):
        for o in _offsets(width):
            pos = step.pos + step.direction * outward + _right(step.direction) * o
            caps.add((int(pos.x), int(pos.z)))
    edges = set()
    for x, z in cells:
        for nx, nz in ((x + 1, z), (x - 1, z), (x, z + 1), (x, z - 1)):
            if (nx, nz) not in cells and (nx, nz) not in caps:
                edges.add((x, z))

    by_height: dict[int, dict[tuple[int, int], Block]] = {}
    for pos, y in ground.items():
        edge = border is not None and pos in edges
        by_height.setdefault(y, {})[pos] = border if edge else block  # type: ignore

    placer = Placer()
    for y, layer in sorted(by_height.items()):
        if clearance > 0:
            for ax, az, bx, bz in rectangles(layer):
                placer.fill(Vec3(ax, y + 1, az), Vec3(bx, y + clearance, bz), Item.AIR)
        placer.layer(y, layer)
    return placer.volume
