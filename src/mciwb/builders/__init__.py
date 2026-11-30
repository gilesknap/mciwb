"""
Builders: functions that place whole parts of a structure in one call.

The builders are grouped by what they make:

- roofs: :func:`~mciwb.builders.gable_roof`,
  :func:`~mciwb.builders.hip_roof` and :func:`~mciwb.builders.flat_roof`
  (:mod:`mciwb.builders.roofs`)
- arches and columns: :func:`~mciwb.builders.arch` and
  :func:`~mciwb.builders.column` (:mod:`mciwb.builders.arches`)
- stairways and roads along a path: :func:`~mciwb.builders.stairway` and
  :func:`~mciwb.builders.road` (:mod:`mciwb.builders.paths`)
- foundations that follow the terrain: :func:`~mciwb.builders.foundation`
  (:mod:`mciwb.builders.terrain`)
- structures copied from the world or from Sponge schematic files:
  :class:`~mciwb.builders.Schematic` (:mod:`mciwb.builders.schematic`, with
  the NBT file format in :mod:`mciwb.builders.nbtfile`)
- :class:`~mciwb.builders.Placer`, which all of them place their blocks
  with, for writing builders of your own (:mod:`mciwb.builders.placer`)
- :class:`~mciwb.builders.BlockState`, for blocks with block state
  properties such as the facing of stairs (:mod:`mciwb.builders.blockstate`)

They share these conventions:

- They send their commands with the RCON client of the current thread
  (:func:`~mciwb.get_client`), so they work as soon as an
  :class:`~mciwb.Iwb` has connected.
- Positions are :class:`~mciwb.geometry.Vec3`. Coordinates follow Minecraft: y is up,
  north is -z and east is +x.
- Blocks are :data:`~mciwb.builders.Block`: an :class:`~mciwb.item.Item`, a block
  state string such as ``"oak_stairs[facing=east]"``, or a
  :class:`~mciwb.builders.BlockState`.
- Every function that places blocks returns the bounding box of those
  blocks as a :class:`~mciwb.geometry.Volume`, ready to ``grab``, render or clear.
  (:meth:`Schematic.paste <mciwb.builders.Schematic.paste>` returns the box
  that the schematic covers.)
- A command that the server rejects, for example for an unknown block or a
  position in an unloaded chunk, raises
  :exc:`~mciwb.builders.BuildError`. Arguments that make no sense raise
  :exc:`ValueError`.

The other names work something out and place nothing, so they return their
answer and not a :class:`~mciwb.geometry.Volume`:
:func:`~mciwb.builders.ground_height` and
:func:`~mciwb.builders.ground_heights` (which ask the server),
:func:`~mciwb.builders.trace_path`, :func:`~mciwb.builders.arch_profile`,
:func:`~mciwb.builders.stair_shapes`, :func:`~mciwb.builders.slab_of`,
:func:`~mciwb.builders.full_block_of` and
:func:`~mciwb.builders.facing_name`, and the methods of
:class:`~mciwb.builders.Schematic` that convert, transform, load and save.

Example::

    from mciwb.imports import Item, Vec3, column, foundation, gable_roof

    corner1, corner2 = Vec3(0, 70, 0), Vec3(8, 70, 6)
    base = foundation(corner1, corner2, Item.COBBLESTONE)
    for x, z in ((0, 0), (8, 0), (0, 6), (8, 6)):
        column(Vec3(x, 71, z), 4, Item.STRIPPED_OAK_LOG)
    roof = gable_roof(
        corner1 + Vec3(0, 4, 0), corner2 + Vec3(0, 4, 0), Item.SPRUCE_STAIRS
    )
"""

from mciwb.builders.arches import arch, arch_profile, column
from mciwb.builders.blockstate import (
    Block,
    BlockState,
    facing_name,
    full_block_of,
    slab_of,
    stair_shapes,
)
from mciwb.builders.paths import PathStep, road, stairway, trace_path
from mciwb.builders.placer import BuildError, Placer
from mciwb.builders.roofs import flat_roof, gable_roof, hip_roof
from mciwb.builders.schematic import DATA_VERSION, Schematic
from mciwb.builders.terrain import (
    Heightmap,
    foundation,
    ground_height,
    ground_heights,
)

__all__ = [
    "DATA_VERSION",
    "Block",
    "BlockState",
    "BuildError",
    "Heightmap",
    "PathStep",
    "Placer",
    "Schematic",
    "arch",
    "arch_profile",
    "column",
    "facing_name",
    "flat_roof",
    "foundation",
    "full_block_of",
    "gable_roof",
    "ground_height",
    "ground_heights",
    "hip_roof",
    "road",
    "slab_of",
    "stair_shapes",
    "stairway",
    "trace_path",
]
