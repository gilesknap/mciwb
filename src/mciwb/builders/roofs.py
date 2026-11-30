"""
Roofs over a rectangular footprint: gable, hip and flat.

Each roof covers the rectangle between two opposite corners, *start* and
*end*, which are usually two opposite corners of the tops of the walls. The
roof's lowest course is at ``start.y + 1``, directly on top of walls whose
top blocks are at ``start.y``. Only the x and z of *end* are used.

*overhang* widens the roof past the footprint on every side, so that the
eaves stick out beyond the walls. The lowest course stays at
``start.y + 1``, so a sloping roof with an overhang is that many blocks
higher where it crosses the walls.

The sloping roofs, :func:`~mciwb.builders.gable_roof` and
:func:`~mciwb.builders.hip_roof`, are built from stairs that rise one block
for each block in from the eaves, so a roof over a footprint *n* blocks
across is about *n* / 2 blocks high. Where the two slopes leave a gap one
block wide at the top, the *ridge* block closes it: by default the slab that
matches the stairs. :func:`~mciwb.builders.flat_roof` is one layer of
blocks, with an optional parapet.

Each function returns the bounding box of the blocks it placed, as a
:class:`~mciwb.geometry.Volume`.
"""

from __future__ import annotations

from math import floor

from mciwb.builders.blockstate import Block, BlockState, slab_of, stair_shapes
from mciwb.builders.placer import Placer
from mciwb.geometry import Vec3, Volume
from mciwb.item import Item

__all__ = ["flat_roof", "gable_roof", "hip_roof"]


def _footprint(start: Vec3, end: Vec3, overhang: int) -> tuple[int, int, int, int]:
    """(x1, z1, x2, z2) with x1 <= x2 and z1 <= z2, expanded by overhang"""
    x1, x2 = sorted((floor(start.x), floor(end.x)))
    z1, z2 = sorted((floor(start.z), floor(end.z)))
    if overhang < 0:
        raise ValueError("overhang must not be negative")
    return x1 - overhang, z1 - overhang, x2 + overhang, z2 + overhang


def _ridge_state(stairs: Block, ridge: Block | None) -> BlockState:
    state = BlockState.parse(slab_of(stairs) if ridge is None else ridge)
    if state.name.endswith("_slab") and "type" not in state.props:
        state = state.with_props(type="bottom")
    return state


def _ridge_core(ridge: BlockState) -> BlockState:
    """
    The block under a ridge, between the stairs of the course below it: the
    ridge as a full block (a double slab) so that there is no hole under it
    """
    if ridge.name.endswith("_slab"):
        # a double slab fills its block, so it cannot hold water
        props = {"waterlogged": False} if "waterlogged" in ridge.props else {}
        return ridge.with_props(type="double", **props)
    return ridge


def gable_roof(
    start: Vec3,
    end: Vec3,
    stairs: Block = Item.OAK_STAIRS,
    *,
    ridge: Block | None = None,
    gable: Block | None = None,
    axis: str | None = None,
    overhang: int = 0,
) -> Volume:
    """
    Build a gable (pitched) roof: two slopes of stairs that meet at a ridge.

    For a footprint 7 wide across the ridge, seen from the gable end
    (``#`` is the *gable*, if one is given)::

              ▄            <- ridge slab, y = start.y + 4
            ◢ # ◣
          ◢ # # # ◣
        ◢ # # # # # ◣      <- stairs, y = start.y + 1
        W . . . . . W      <- walls, top at start.y

    A footprint that is an even number of blocks across has no ridge
    blocks: the two slopes meet at the top.

    Args:
        start: A corner of the footprint, usually the top of a corner of
            the walls. The roof starts at ``start.y + 1``.
        end: The opposite corner of the footprint. Only x and z are used.
        stairs: The stairs to build the slopes from.
        ridge: The block along the ridge when the footprint is an odd
            number of blocks across. Defaults to the slab matching
            *stairs*, placed as a bottom slab. The gap under it, between
            the stairs of the course below, is filled with the same block
            as a double slab (or with *ridge* itself if it is not a slab).
        gable: If given, fill the triangular gable ends under the roof
            with this block, above the footprint's end walls. By default
            the ends are left open.
        axis: ``"x"`` or ``"z"``, the direction that the ridge runs.
            Defaults to the longer side of the footprint (``"x"`` for a
            square).
        overhang: Extend the roof this many blocks past the footprint on
            every side, so that the eaves overhang the walls. The lowest
            course stays at ``start.y + 1``, so the slopes cross the walls
            *overhang* blocks higher. The gables stay above the footprint's
            end walls.

    Returns:
        The bounding box of the roof and its gables.

    Raises:
        ValueError: If *axis* is not ``"x"`` or ``"z"``, if *overhang* is
            negative, or if *ridge* is not given and *stairs* is not a
            stairs block with a matching slab.
        ~mciwb.builders.BuildError: If the server rejects a command, for
            example for an unknown block or an unloaded chunk.

    Example::

        from mciwb.imports import Item, Vec3, gable_roof

        # over walls whose top blocks are at y = 74, with the ridge along z
        roof = gable_roof(Vec3(0, 74, 0), Vec3(6, 74, 8), Item.SPRUCE_STAIRS,
                          gable=Item.SPRUCE_PLANKS, axis="z", overhang=1)
    """
    x1, z1, x2, z2 = _footprint(start, end, overhang)
    if axis is None:
        axis = "x" if x2 - x1 >= z2 - z1 else "z"
    if axis not in ("x", "z"):
        raise ValueError("axis must be 'x' or 'z'")

    # work in (along, across) the ridge; to_world maps back to (x, z)
    if axis == "x":
        a1, a2, c1, c2 = x1, x2, z1, z2
        rising, falling = "south", "north"  # facing of the low and high sides

        def to_world(a: int, c: int) -> tuple[int, int]:
            return a, c
    else:
        a1, a2, c1, c2 = z1, z2, x1, x2
        rising, falling = "east", "west"

        def to_world(a: int, c: int) -> tuple[int, int]:
            return c, a

    placer = Placer()
    base_y = floor(start.y) + 1
    slope = BlockState.of(stairs, half="bottom", shape="straight")
    ridge_state = _ridge_state(stairs, ridge)
    core_state = _ridge_core(ridge_state)
    gable_ends = (a1 + overhang, a2 - overhang)

    course = 0
    while c1 + course <= c2 - course:
        y = base_y + course
        lo, hi = c1 + course, c2 - course
        cells: dict[tuple[int, int], BlockState] = {}
        for a in range(a1, a2 + 1):
            if lo == hi:
                cells[to_world(a, lo)] = ridge_state
            else:
                cells[to_world(a, lo)] = slope.with_props(facing=rising)
                cells[to_world(a, hi)] = slope.with_props(facing=falling)
            if hi - lo == 2 and not (gable is not None and a in gable_ends):
                # the ridge goes on the next course: fill the gap under it
                cells[to_world(a, lo + 1)] = core_state
        placer.layer(y, cells)

        # the gable ends: inside the slopes, above the footprint's ends
        g_lo, g_hi = max(lo + 1, c1 + overhang), min(hi - 1, c2 - overhang)
        if gable is not None and g_lo <= g_hi:
            for a in gable_ends:
                wx1, wz1 = to_world(a, g_lo)
                wx2, wz2 = to_world(a, g_hi)
                placer.fill(Vec3(wx1, y, wz1), Vec3(wx2, y, wz2), gable)
        course += 1

    return placer.volume


def hip_roof(
    start: Vec3,
    end: Vec3,
    stairs: Block = Item.OAK_STAIRS,
    *,
    ridge: Block | None = None,
    overhang: int = 0,
) -> Volume:
    """
    Build a hip roof: four slopes of stairs, one from each side.

    Each course is a ring of stairs one block in and one block up from the
    course below, with outer corner stairs where two slopes meet. Where the
    slopes meet along a line one block wide (the ridge) the roof is finished
    with *ridge* blocks, on a line of full blocks (the ridge slab doubled)
    that fills the middle of the course below.

    A footprint 7 by 5, seen from above, where each number is the course
    that the block is in (course 1 is at ``start.y + 1``)::

        1 1 1 1 1 1 1
        1 2 2 2 2 2 1
        1 2 3 3 3 2 1      <- 3 is the ridge, on full blocks in course 2
        1 2 2 2 2 2 1
        1 1 1 1 1 1 1

    A footprint whose shorter side is an even number of blocks has no ridge
    blocks: the slopes meet at the top. A square footprint gives a pyramid.

    Args:
        start: A corner of the footprint, usually the top of a corner of
            the walls. The roof starts at ``start.y + 1``.
        end: The opposite corner of the footprint. Only x and z are used.
        stairs: The stairs to build the slopes from.
        ridge: The block for a ridge one block wide. Defaults to the slab
            matching *stairs*, placed as a bottom slab. The middle of the
            course below it is filled with the same block as a double slab
            (or with *ridge* itself if it is not a slab).
        overhang: Extend the roof this many blocks past the footprint on
            every side, so that the eaves overhang the walls. The lowest
            course stays at ``start.y + 1``, so the slopes cross the walls
            *overhang* blocks higher.

    Returns:
        The bounding box of the roof.

    Raises:
        ValueError: If *overhang* is negative, or if *ridge* is not given
            and *stairs* is not a stairs block with a matching slab.
        ~mciwb.builders.BuildError: If the server rejects a command, for
            example for an unknown block or an unloaded chunk.

    Example::

        from mciwb.imports import Item, Vec3, hip_roof

        roof = hip_roof(Vec3(0, 74, 0), Vec3(6, 74, 4), Item.BRICK_STAIRS,
                        ridge=Item.STONE_BRICK_SLAB)
    """
    x1, z1, x2, z2 = _footprint(start, end, overhang)
    placer = Placer()
    base_y = floor(start.y) + 1
    slope = BlockState.of(stairs, half="bottom")
    ridge_state = _ridge_state(stairs, ridge)
    core_state = _ridge_core(ridge_state)

    course = 0
    while x1 + course <= x2 - course and z1 + course <= z2 - course:
        y = base_y + course
        lx, hx = x1 + course, x2 - course
        lz, hz = z1 + course, z2 - course

        if lx == hx or lz == hz:
            # the slopes meet in a line: finish with the ridge
            placer.fill(Vec3(lx, y, lz), Vec3(hx, y, hz), ridge_state)
            break

        # a ring of stairs facing inwards, the corners belong to the north
        # and south sides and the server makes them outer corners
        facings: dict[tuple[int, int], str] = {}
        for x in range(lx, hx + 1):
            facings[(x, lz)] = "south"
            facings[(x, hz)] = "north"
        for z in range(lz + 1, hz):
            facings[(lx, z)] = "east"
            facings[(hx, z)] = "west"
        shapes = stair_shapes(facings)
        cells = {
            pos: slope.with_props(facing=facing, shape=shapes[pos])
            for pos, facing in facings.items()
        }
        if hx - lx == 2 or hz - lz == 2:
            # the ridge goes on the next course, over the middle of this
            # ring: fill the middle so that there is no hole under it
            for x in range(lx + 1, hx):
                for z in range(lz + 1, hz):
                    cells[(x, z)] = core_state
        placer.layer(y, cells)
        course += 1

    return placer.volume


def flat_roof(
    start: Vec3,
    end: Vec3,
    block: Block = Item.SMOOTH_STONE,
    *,
    parapet: Block | None = None,
    parapet_height: int = 1,
    overhang: int = 0,
) -> Volume:
    """
    Build a flat roof: one layer of blocks, with an optional parapet.

    Args:
        start: A corner of the footprint, usually the top of a corner of
            the walls. The roof is at ``start.y + 1``.
        end: The opposite corner of the footprint. Only x and z are used.
        block: The roof block: a full block, or a slab for a thinner roof.
        parapet: If given, build a low wall of this block around the edge
            of the roof, on top of it. Walls, fences and panes join up
            automatically.
        parapet_height: The height of the parapet, in blocks. 0 or less
            gives no parapet.
        overhang: Extend the roof, and its parapet, this many blocks past
            the footprint on every side.

    Returns:
        The bounding box of the roof and its parapet.

    Raises:
        ValueError: If *overhang* is negative.
        ~mciwb.builders.BuildError: If the server rejects a command, for
            example for an unknown block or an unloaded chunk.

    Example::

        from mciwb.imports import Item, Vec3, flat_roof

        roof = flat_roof(Vec3(0, 74, 0), Vec3(6, 74, 8), Item.SMOOTH_STONE,
                         parapet=Item.STONE_BRICK_WALL)
    """
    x1, z1, x2, z2 = _footprint(start, end, overhang)
    placer = Placer()
    y = floor(start.y) + 1
    placer.fill(Vec3(x1, y, z1), Vec3(x2, y, z2), block)

    if parapet is not None and parapet_height > 0:
        top = y + parapet_height
        corners = [(x1, z1, x2, z1), (x1, z2, x2, z2), (x1, z1, x1, z2)]
        corners.append((x2, z1, x2, z2))
        for ax, az, bx, bz in corners:
            placer.fill(Vec3(ax, y + 1, az), Vec3(bx, top, bz), parapet)

    return placer.volume
