"""
Read the height of the ground, and build foundations that follow it.

:func:`~mciwb.builders.ground_height` and
:func:`~mciwb.builders.ground_heights` give the y of the top ground block
of a column, and :func:`~mciwb.builders.foundation` fills from the ground
up to a level platform to build on. :func:`~mciwb.builders.road` reads the
ground in the same way.

The ground height comes from the server's heightmaps, with
``execute positioned over <heightmap>``: one RCON command per column, which
is much cheaper than reading blocks one at a time. A
:class:`~mciwb.builders.Heightmap` chooses what counts as the ground, for
example whether water or leaves do. The columns must be in loaded chunks
(near a player, or loaded with the ``forceload`` command): otherwise
:exc:`~mciwb.builders.BuildError` is raised.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import Enum
from math import floor
from uuid import uuid4

from mciwb.builders.blockstate import Block
from mciwb.builders.placer import BuildError, Placer, rectangles
from mciwb.geometry import Vec3, Volume
from mciwb.item import Item
from mciwb.threads import ReplyCheck, get_client, reply_matches, retry_command

__all__ = ["Heightmap", "foundation", "ground_height", "ground_heights"]


class Heightmap(str, Enum):  # noqa: UP042 - str, like Item
    """
    The Minecraft heightmaps: what counts as the ground.

    Each value is the name that Minecraft uses for the heightmap, and the
    functions that take a heightmap accept that name as a plain string too,
    for example ``"ocean_floor"``.
    """

    #: The highest block that is not air (includes plants and snow layers).
    WORLD_SURFACE = "world_surface"
    #: The highest block that blocks movement, or holds water or lava.
    MOTION_BLOCKING = "motion_blocking"
    #: As ``MOTION_BLOCKING``, but ignoring leaves.
    MOTION_BLOCKING_NO_LEAVES = "motion_blocking_no_leaves"
    #: The highest block that blocks movement, ignoring water and lava. This
    #: is the bed of a lake or the sea.
    OCEAN_FLOOR = "ocean_floor"


_teleported = re.compile(
    r"Teleported \S+ to (-?[\d.]+), (-?[\d.]+), (-?[\d.]+)(?![\d.])"
)


def ground_heights(
    columns: Iterable[tuple[float, float]],
    heightmap: Heightmap | str = Heightmap.MOTION_BLOCKING_NO_LEAVES,
) -> dict[tuple[int, int], int]:
    """
    Find the y of the top ground block of each of a set of columns.

    Teleports a temporary marker entity to the top of each column, which
    costs one RCON command per column (plus two to make and remove the
    marker). Uses the RCON client of the current thread, from
    :func:`~mciwb.get_client`. No blocks are changed.

    Args:
        columns: The columns, as ``(x, z)`` pairs. Coordinates are rounded
            down to whole blocks.
        heightmap: What counts as the ground: a
            :class:`~mciwb.builders.Heightmap` or its name. The default
            ignores leaves, and counts the surface of water as the ground.

    Returns:
        The y of the top ground block of each column, keyed by its
        ``(x, z)`` as whole numbers. In a column with no ground at all,
        such as the void in the End, this is one below the bottom of the
        world. No columns give an empty dictionary.

    Raises:
        ValueError: If *heightmap* is not the name of a heightmap.
        ~mciwb.builders.BuildError: If a column is not in a loaded chunk,
            or the server's reply cannot be understood.

    Example::

        from mciwb.imports import Heightmap, ground_heights

        corners = [(0, 0), (8, 0), (0, 6), (8, 6)]
        heights = ground_heights(corners, Heightmap.OCEAN_FLOOR)
        top = max(heights.values())
    """
    columns = [(floor(x), floor(z)) for x, z in columns]
    if not columns:
        return {}
    heightmap = Heightmap(heightmap).value
    client = get_client()
    tag = f"mciwb_{uuid4().hex[:8]}"
    entity = f"@e[type=minecraft:marker,tag={tag},limit=1]"

    # Every reply is checked and the command sent again if another RCON
    # client garbled it (see mciwb.threads.retry_command). Summoning is not
    # usually safe to repeat, but here a second marker does no harm: tp picks
    # one of them, and kill removes them all (even if summoning fails).
    x, z = columns[0]
    summon = f'summon minecraft:marker {x} 0 {z} {{Tags:["{tag}"]}}'
    heights = {}
    try:
        result = retry_command(
            lambda: client.run(summon), reply_matches(r"Summoned new \S+"), summon
        )
        if not result.startswith("Summoned"):
            raise BuildError(f"could not summon a marker at {x} 0 {z}: {result!r}")
        for x, z in columns:
            command = (
                f"execute positioned {x} 0 {z} positioned over {heightmap} "
                f"run tp {entity} ~ ~ ~"
            )
            result = retry_command(
                lambda command=command: client.run(command),
                _teleported_to(x, z),
                command,
            )
            match = _teleported.match(result)
            if not match:
                raise BuildError(f"could not read the ground at {x}, {z}: {result!r}")
            # the heightmap is the first block above the ground
            heights[(x, z)] = round(float(match.group(2))) - 1
    finally:
        client.run(f"kill @e[type=minecraft:marker,tag={tag}]")
    return heights


def _teleported_to(x: int, z: int) -> ReplyCheck:
    """
    A check for the reply to teleporting the marker to column x, z. It must
    name the column, so that another client's tp reply is not taken for ours
    """

    def check(reply: str) -> str | None:
        for match in _teleported.finditer(reply):
            if (floor(float(match.group(1))), floor(float(match.group(3)))) == (x, z):
                return match.group(0)
        return None

    return check


def ground_height(
    x: float, z: float, heightmap: Heightmap | str = Heightmap.MOTION_BLOCKING_NO_LEAVES
) -> int:
    """
    Find the y of the top ground block of one column.

    This is :func:`~mciwb.builders.ground_heights` for a single column. For
    many columns, call that once: it is quicker than calling this for each
    one.

    Args:
        x: The x of the column. Rounded down to a whole block.
        z: The z of the column. Rounded down to a whole block.
        heightmap: What counts as the ground: a
            :class:`~mciwb.builders.Heightmap` or its name. The default
            ignores leaves, and counts the surface of water as the ground.

    Returns:
        The y of the top ground block. In a column with no ground at all,
        such as the void in the End, this is one below the bottom of the
        world.

    Raises:
        ValueError: If *heightmap* is not the name of a heightmap.
        ~mciwb.builders.BuildError: If the column is not in a loaded chunk,
            or the server's reply cannot be understood.

    Example::

        from mciwb.imports import Item, Vec3, get_world, ground_height

        # put a gold block on the ground at x = 10, z = 20
        y = ground_height(10, 20)
        get_world().set_block(Vec3(10, y + 1, 20), Item.GOLD_BLOCK)
    """
    return ground_heights([(x, z)], heightmap)[(floor(x), floor(z))]


def foundation(
    start: Vec3,
    end: Vec3,
    block: Block = Item.COBBLESTONE,
    *,
    heightmap: Heightmap | str = Heightmap.OCEAN_FLOOR,
    max_depth: int = 64,
) -> Volume:
    """
    Build a foundation that follows the terrain, with a level top.

    Fills each column of a rectangular footprint from the ground up to
    ``start.y``, giving a level platform at ``start.y`` to build on (at
    ``start.y + 1``).

    Build the foundation before anything above it: the ground height is the
    top of the highest block in each column, so a building already standing
    there would count as the ground. Columns where the ground is at or
    above ``start.y`` just get the top layer (replacing the ground there):
    higher ground is not dug away.

    The ground is read with :func:`~mciwb.builders.ground_heights`, so
    every column of the footprint must be in a loaded chunk.

    Args:
        start: A corner of the footprint, at the height of the top of the
            foundation.
        end: The opposite corner of the footprint. Only x and z are used.
        block: The block to build the foundation from.
        heightmap: What counts as the ground: a
            :class:`~mciwb.builders.Heightmap` or its name. The default
            ignores water, so the foundation goes down to the bed of a lake
            or the sea.
        max_depth: The deepest any column may go, in blocks below
            ``start.y`` (a guard against building down into a ravine or the
            void). 0 gives just the top layer.

    Returns:
        The bounding box of the foundation.

    Raises:
        ValueError: If *max_depth* is negative, or *heightmap* is not the
            name of a heightmap.
        ~mciwb.builders.BuildError: If a column of the footprint is not in
            a loaded chunk, or the server rejects a command, for example
            for an unknown block.

    Example::

        from mciwb.imports import Item, Vec3, foundation, ground_height

        # a platform 9 by 7, one block above the ground at its first corner
        top = ground_height(0, 0) + 1
        base = foundation(Vec3(0, top, 0), Vec3(8, top, 6), Item.STONE_BRICKS)
        floor_y = base.end.y + 1    # the first layer of the building
    """
    if max_depth < 0:
        raise ValueError(f"max_depth must not be negative, not {max_depth}")
    top = floor(start.y)
    x1, x2 = sorted((floor(start.x), floor(end.x)))
    z1, z2 = sorted((floor(start.z), floor(end.z)))
    columns = [(x, z) for z in range(z1, z2 + 1) for x in range(x1, x2 + 1)]
    ground = ground_heights(columns, heightmap)

    # the bottom of the foundation in each column, then group the columns
    # with the same bottom into rectangles
    lowest = top - max_depth
    bottoms: dict[int, list[tuple[int, int]]] = {}
    for column, y in ground.items():
        bottom = min(max(y + 1, lowest), top)
        bottoms.setdefault(bottom, []).append(column)

    placer = Placer()
    for bottom, cells in sorted(bottoms.items()):
        for ax, az, bx, bz in rectangles(cells):
            placer.fill(Vec3(ax, bottom, az), Vec3(bx, top, bz), block)
    return placer.volume
