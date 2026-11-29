.. _coordinates:

Coordinates
===========

Every block in a Minecraft world has a position: three whole numbers x, y
and z.

- **x** grows to the **east**
- **y** grows **upwards**
- **z** grows to the **south**, so north is towards negative z

.. image:: ../images/compass.png
    :alt: a compass: north at the top, east on the right
    :width: 250px
    :align: center

In a normal world y runs from -64 to 319, and sea level is y = 63. In a
flat world the top of the ground is at y = -61. The `Minecraft wiki
<https://minecraft.wiki/w/Coordinates>`_ has more.

Finding a position in the game
------------------------------

Press F3 in the Minecraft client. The debug screen shows the position of
your player's feet, the direction you face, and the position of the block
that you are looking at, as "Targeted Block":

.. image:: ../images/coords.excalidraw.png
    :alt: the F3 debug screen, with the player's position and facing on the
          left and the targeted block on the right
    :width: 700px
    :align: center

Here the player stands at x 653, y 72, z -1640 facing north, and looks at
the block at 653, 74, -1643: 2 blocks up and 3 to the north.

Vec3 and Direction
------------------

In mciwb a position is a ``Vec3(x, y, z)``. A ``Vec3`` is also used for the
difference between two positions, and they add, subtract and multiply by a
number::

    from mciwb.imports import Direction, Vec3

    feet = Vec3(653, 72, -1640)
    target = Vec3(653, 74, -1643)
    target - feet                   # Vec3(x=0, y=2, z=-3)
    feet + Vec3(0, 2, -3)           # the target again

``Direction`` names the six unit vectors: ``Direction.NORTH`` is ``Vec3(0,
0, -1)``, ``SOUTH`` (0, 0, 1), ``EAST`` (1, 0, 0), ``WEST`` (-1, 0, 0),
``UP`` (0, 1, 0) and ``DOWN`` (0, -1, 0). They make positions easy to read::

    feet + Direction.DOWN               # the block that the player stands on
    feet + Direction.NORTH * 5          # 5 blocks to the north
    feet + Direction.EAST * 3 + Direction.UP * 2

Build scripts usually name one position, the origin of the build, and work
out every other position from it, so that changing one line moves the
whole build.

Boxes
-----

A ``Volume`` is a box of blocks, given by two opposite corners. Both corners
are part of the box, so a box from x = 0 to x = 10 is 11 blocks wide::

    from mciwb.imports import Vec3, Volume

    box = Volume.from_corners(Vec3(10, 70, 5), Vec3(0, 64, 0))
    box.start                       # Vec3(x=0, y=64, z=0): the lowest corner
    box.end                         # Vec3(x=10, y=70, z=5): the highest
    box.size                        # Vec3(x=11, y=7, z=6)

The corners can be given in either order. ``start`` is always the bottom
north west corner and ``end`` the top south east one. The builders return
the box that they built in as a ``Volume``.

The builders that cover a rectangle of ground (roofs and foundations) also
take two opposite corners, and use the y of the first one only.

Arrays of blocks
----------------

Functions that read or write many blocks at once use 3D arrays, indexed
``[x][y][z]`` from the bottom north west corner: the cuboids that ``grab``
returns and ``Blocks`` places, and the ``blocks`` of a
:py:class:`~mciwb.builders.Schematic`. A :py:class:`~mciwb.BlockGrid`, which
:py:meth:`world.scan <mciwb.Iwb.scan>` and :py:meth:`world.render
<mciwb.Iwb.render>` return, is indexed with a world position instead:
``grid[Vec3(653, 74, -1643)]`` is the name of the block there.
