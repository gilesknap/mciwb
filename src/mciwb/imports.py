"""
The names that a build script needs, in one place: import them from here.

A script, or a module that a script uses, imports what it needs with::

    from mciwb.imports import Direction, Item, Vec3, get_world

A script run with ``mciwb run``, and the ``mciwb shell`` session, already
have every one of these names, plus ``world``: the :class:`~mciwb.Iwb` that
is connected to the server. (A module that the script imports does not: it
uses the import above, and :func:`~mciwb.get_world` for ``world``.)

The names come from three places:

- mciwb itself: :class:`~mciwb.Iwb`, :func:`~mciwb.get_world`,
  :func:`~mciwb.get_client`, :func:`~mciwb.render.scan`,
  :func:`~mciwb.render.render`, :class:`~mciwb.BlockGrid`, the interactive
  classes, and everything in :mod:`mciwb.builders`. Note that ``render``
  here is the function, not the :mod:`mciwb.render` module.
- mcwb: :class:`~mcwb.Vec3`, :class:`~mcwb.Item`, :class:`~mcwb.Direction`,
  :class:`~mcwb.Volume`, :class:`~mcwb.Anchor3`, :class:`~mcwb.Blocks`,
  :class:`~mcwb.Planes3d`, ``Cuboid``, :func:`~mcwb.polygon`,
  :func:`~mcwb.make_tunnel`, ``grab``, ``load_items`` and ``save_items``.
- mcipc: :class:`~mcipc.rcon.enumerations.FillMode` and
  :class:`~mcipc.rcon.enumerations.SetblockMode`.

A few names are not here. Import :class:`~mciwb.Backup`,
:class:`~mciwb.MinecraftServer`, :class:`~mciwb.Palette`,
:exc:`~mciwb.PlayerNotInWorldError`, :func:`~mciwb.set_client` and
:func:`~mciwb.new_thread` from ``mciwb``, and
:func:`~mciwb.palette.set_colour` from ``mciwb.palette``.
"""

from mcipc.rcon.enumerations import FillMode, SetblockMode
from mcwb import Anchor3, Blocks, Cuboid, Item, Vec3, Volume
from mcwb.api import make_tunnel, polygon
from mcwb.itemlists import grab, load_items, save_items
from mcwb.types import Direction, Planes3d

from mciwb.blockgrid import BlockGrid
from mciwb.builders import (
    DATA_VERSION,
    Block,
    BlockState,
    BuildError,
    Heightmap,
    PathStep,
    Placer,
    Schematic,
    arch,
    arch_profile,
    column,
    facing_name,
    flat_roof,
    foundation,
    full_block_of,
    gable_roof,
    ground_height,
    ground_heights,
    hip_roof,
    road,
    slab_of,
    stair_shapes,
    stairway,
    trace_path,
)
from mciwb.copier import CopyPaste
from mciwb.iwb import Iwb, get_world
from mciwb.monitor import Monitor
from mciwb.nbt import parse_nbt
from mciwb.player import Player
from mciwb.render import render, scan
from mciwb.signs import Signs
from mciwb.switch import Switch
from mciwb.threads import Client, get_client
from mciwb.wall import Wall, WallMaker

__all__ = [
    "Anchor3",
    "Block",
    "BlockGrid",
    "BlockState",
    "Blocks",
    "BuildError",
    "Client",
    "CopyPaste",
    "Cuboid",
    "DATA_VERSION",
    "Direction",
    "FillMode",
    "Heightmap",
    "Item",
    "Iwb",
    "Monitor",
    "PathStep",
    "Placer",
    "Planes3d",
    "Player",
    "Schematic",
    "SetblockMode",
    "Signs",
    "Switch",
    "Vec3",
    "Volume",
    "Wall",
    "WallMaker",
    "arch",
    "arch_profile",
    "column",
    "facing_name",
    "flat_roof",
    "foundation",
    "full_block_of",
    "gable_roof",
    "get_client",
    "get_world",
    "grab",
    "ground_height",
    "ground_heights",
    "hip_roof",
    "load_items",
    "make_tunnel",
    "parse_nbt",
    "polygon",
    "render",
    "road",
    "save_items",
    "scan",
    "slab_of",
    "stair_shapes",
    "stairway",
    "trace_path",
]
