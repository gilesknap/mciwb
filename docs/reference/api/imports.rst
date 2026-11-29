``mciwb.imports``
=================

.. automodule:: mciwb.imports
    :no-members:

The tables below list every name in ``mciwb.imports``. Each name links to
where it is documented: in this reference, or in the documentation of
`mcwb <https://gilesknap.github.io/mcwb/main/>`_ or
`mcipc <https://mcipc.readthedocs.io/en/latest/>`_ for the names that come
from those libraries.

World
-----

.. autosummary::
    :nosignatures:

    ~mciwb.Iwb
    ~mciwb.get_world
    ~mciwb.Client
    ~mciwb.get_client

See :doc:`world`.

Positions, blocks and shapes
----------------------------

These come from mcwb, and their documentation is on its site.

.. autosummary::
    :nosignatures:

    ~mcwb.Vec3
    ~mcwb.Direction
    ~mcwb.Item
    ~mcwb.Volume
    ~mcwb.Anchor3
    ~mcwb.Planes3d
    ~mcwb.Blocks
    ~mcwb.polygon
    ~mcwb.make_tunnel

mcwb's documentation is brief, so in short:

- ``Vec3(x, y, z)`` is a position or an offset. Y is up. It supports ``+``,
  ``-`` and ``* number``.
- ``Direction`` holds the unit vectors ``NORTH`` (0, 0, -1), ``SOUTH``
  (0, 0, 1), ``EAST`` (1, 0, 0), ``WEST`` (-1, 0, 0), ``UP`` and ``DOWN``.
  ``Direction.cardinals()`` lists the four compass directions.
- ``Item`` has a member for every block and item of the Minecraft release
  that mciwb supports, for example ``Item.STONE_BRICKS``.
- ``Volume.from_corners(a, b)`` is a box of blocks, and its ``fill(client,
  item)`` fills it. ``Anchor3`` says which corner or face of a box a
  position refers to, for example ``Anchor3.BOTTOM_NW``.
- ``Blocks(client, position, cuboid)`` places a 3D array of items in the
  world.
- ``polygon(client, center, height, diameter, sides=4, direction=UP,
  item=..., mode=FillMode.KEEP)`` builds a hollow prism, and
  ``make_tunnel(client, profile, start, direction=..., length=...)``
  extrudes a 2D profile.

Four more names from mcwb have no entry in its documentation:

.. py:currentmodule:: mciwb.imports

.. py:data:: Cuboid

    The type of a 3D array of :class:`~mcwb.Item`, indexed
    ``cuboid[x][y][z]``: nested lists, or a :class:`numpy.ndarray`. It is
    what :func:`grab` returns and what :class:`~mcwb.Blocks` places.

.. py:function:: grab(client, vol)

    Read the blocks of a region of the world, one block at a time.

    :param client: The RCON client, from :func:`~mciwb.get_client`.
    :param vol: The :class:`~mcwb.Volume` to read.
    :returns: A :data:`Cuboid` of :class:`~mcwb.Item`. Block states such
        as the facing of stairs are not read: for those use
        :meth:`Schematic.from_world() <mciwb.builders.Schematic.from_world>`.

.. py:function:: save_items(items, filename)

    Save a cuboid, a profile (a 2D list) or a row (a list) of
    :class:`~mcwb.Item` to a JSON file.

    :param items: The items to save.
    :param filename: The file to write.
    :raises ValueError: If *items* is not a regular 1D, 2D or 3D array of
        items.

.. py:function:: load_items(filename, dimensions=None)

    Load the items that :func:`save_items` saved.

    :param filename: The file to read.
    :param dimensions: If given, the number of dimensions (1, 2 or 3) that
        the file must hold.
    :returns: The row, profile or cuboid of :class:`~mcwb.Item`.
    :raises ValueError: If the file does not hold items, or holds a
        different number of dimensions from *dimensions*.

Command modes
-------------

These come from mcipc. :class:`~mcipc.rcon.enumerations.FillMode` is the
*mode* of :func:`~mcwb.polygon` and of
:meth:`Placer.fill() <mciwb.builders.Placer.fill>`.

.. autosummary::
    :nosignatures:

    ~mcipc.rcon.enumerations.FillMode
    ~mcipc.rcon.enumerations.SetblockMode

Builders
--------

.. autosummary::
    :nosignatures:

    ~mciwb.builders.Placer
    ~mciwb.builders.BuildError
    ~mciwb.builders.gable_roof
    ~mciwb.builders.hip_roof
    ~mciwb.builders.flat_roof
    ~mciwb.builders.arch
    ~mciwb.builders.arch_profile
    ~mciwb.builders.column
    ~mciwb.builders.stairway
    ~mciwb.builders.road
    ~mciwb.builders.trace_path
    ~mciwb.builders.PathStep
    ~mciwb.builders.foundation
    ~mciwb.builders.ground_height
    ~mciwb.builders.ground_heights
    ~mciwb.builders.Heightmap
    ~mciwb.builders.BlockState
    ~mciwb.builders.facing_name
    ~mciwb.builders.stair_shapes
    ~mciwb.builders.slab_of
    ~mciwb.builders.full_block_of
    ~mciwb.builders.Schematic

and two that are not functions or classes: :data:`~mciwb.builders.Block`,
the type of every argument that takes a block, and
:data:`~mciwb.builders.DATA_VERSION`, the Minecraft data version written in
saved schematics.

See :doc:`builders`.

Scan and render
---------------

.. autosummary::
    :nosignatures:

    mciwb.render.scan
    mciwb.render.render
    ~mciwb.BlockGrid

See :doc:`render`.

Interactive (frozen)
--------------------

.. autosummary::
    :nosignatures:

    ~mciwb.Player
    ~mciwb.Monitor
    ~mciwb.Switch
    ~mciwb.Signs
    ~mciwb.CopyPaste
    ~mciwb.Wall
    ~mciwb.WallMaker
    ~mciwb.parse_nbt

See :doc:`interactive`.

Not in ``mciwb.imports``
------------------------

A few names that scripts sometimes need are imported from elsewhere:

- from ``mciwb``: :class:`~mciwb.Backup`, :class:`~mciwb.MinecraftServer`,
  :class:`~mciwb.Palette`, :func:`~mciwb.set_client`,
  :func:`~mciwb.new_thread` and :exc:`~mciwb.PlayerNotInWorldError`;
- from ``mciwb.palette``: :func:`~mciwb.palette.set_colour`;
- from ``mciwb.render``: :func:`~mciwb.render.render_view` and
  :func:`~mciwb.render.auto_scale`.
