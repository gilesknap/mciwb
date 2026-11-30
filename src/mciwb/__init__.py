"""
Minecraft Interactive World Builder: build in a Minecraft world from Python.

The main entry point is :class:`~mciwb.Iwb`, which connects to a Minecraft
server. The building blocks are :class:`~mciwb.geometry.Vec3`,
:class:`~mciwb.geometry.Direction` and :class:`~mciwb.geometry.Volume` in
:mod:`mciwb.geometry`, :class:`~mciwb.item.Item` in :mod:`mciwb.item`, and
:func:`~mciwb.shapes.polygon` in :mod:`mciwb.shapes`.
:mod:`mciwb.builders` has higher level building blocks: roofs, arches,
stairways, foundations and schematic files.

Scripts import all of these, and most of the names below, from
:mod:`mciwb.imports`. Six of the names below are not in ``mciwb.imports``
and are imported from ``mciwb`` itself: :class:`~mciwb.Backup`,
:class:`~mciwb.MinecraftServer`, :class:`~mciwb.Palette`,
:exc:`~mciwb.PlayerNotInWorldError`, :func:`~mciwb.set_client` and
:func:`~mciwb.new_thread`.

Read and draw regions with :func:`~mciwb.render.scan` and
:func:`~mciwb.render.render` from the :mod:`mciwb.render` module (or from
``mciwb.imports``). They are not imported here, where a function called
``render`` would hide the ``mciwb.render`` module.

.. data:: __version__
    :type: str

    Version number as calculated by https://github.com/pypa/setuptools_scm
"""

from . import builders, render
from ._version import __version__
from .backup import Backup
from .blockgrid import BlockGrid
from .copier import CopyPaste
from .iwb import Iwb, get_world
from .monitor import Monitor
from .nbt import parse_nbt
from .palette import Palette
from .player import Player, PlayerNotInWorldError
from .server import MinecraftServer
from .signs import Signs
from .switch import Switch
from .threads import Client, get_client, new_thread, set_client
from .wall import Wall, WallMaker

__all__ = [
    "__version__",
    "Iwb",
    "get_world",
    "Player",
    "PlayerNotInWorldError",
    "CopyPaste",
    "Signs",
    "Wall",
    "WallMaker",
    "Switch",
    "Monitor",
    "Client",
    "get_client",
    "set_client",
    "new_thread",
    "parse_nbt",
    "Backup",
    "MinecraftServer",
    "BlockGrid",
    "Palette",
    "render",
    "builders",
]
