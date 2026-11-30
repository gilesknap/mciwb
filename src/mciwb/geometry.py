"""
Positions, directions and boxes: the types that everything else is built on.

:class:`~mciwb.geometry.Vec3` is a position or an offset,
:class:`~mciwb.geometry.Direction` holds the six unit vectors, and
:class:`~mciwb.geometry.Volume` is a box of blocks.
:class:`~mciwb.geometry.Anchor3` says which point of a box a position
refers to.

Scripts import these names from :mod:`mciwb.imports`.
"""

from __future__ import annotations

from enum import Enum
from math import atan2, ceil, floor, pi, sqrt
from typing import NamedTuple

import numpy as np
from mcipc.rcon.enumerations import FillMode
from mcipc.rcon.je import Client

from mciwb.item import Item

__all__ = [
    "Anchor3",
    "Anchor3Face",
    "Cuboid",
    "Direction",
    "Items",
    "Planes3d",
    "Profile",
    "Row",
    "Vec3",
    "Volume",
]


#: The type of each coordinate of a :class:`Vec3`.
Number = float | int


class Anchor3(Enum):
    """
    Which point of a box a position refers to: one of its eight corners, the
    middle of its top or bottom face, or its centre.

    The corners are named for the compass: ``BOTTOM_NW`` is the corner with
    the lowest x, y and z. ``CENTER`` and ``CENTRE`` are other names for
    ``MIDDLE``, here and in ``BOTTOM_MIDDLE`` and ``TOP_MIDDLE``.

    Example::

        from mciwb.imports import Anchor3, Vec3, Volume

        # a 5 x 4 x 5 box that stands on the block at (0, 64, 0)
        box = Volume.from_anchor(Vec3(0, 64, 0), Vec3(5, 4, 5), Anchor3.BOTTOM_MIDDLE)
    """

    MIDDLE = CENTER = CENTRE = "middle"
    BOTTOM_MIDDLE = BOTTOM_CENTER = BOTTOM_CENTRE = "bottom_middle"
    TOP_MIDDLE = TOP_CENTER = TOP_CENTRE = "top_middle"

    BOTTOM_SW = "bottom_sw"
    BOTTOM_NW = "bottom_nw"
    BOTTOM_NE = "bottom_ne"
    BOTTOM_SE = "bottom_se"

    TOP_SW = "top_sw"
    TOP_NW = "top_nw"
    TOP_NE = "top_ne"
    TOP_SE = "top_se"

    def __str__(self):
        return f"{self.value}"


class Anchor3Face:
    """
    Sets of :class:`Anchor3`, grouped by the face of the box that they are
    on. :meth:`Volume.from_anchor` uses them.
    """

    TOP = {
        Anchor3.TOP_SW,
        Anchor3.TOP_NW,
        Anchor3.TOP_NE,
        Anchor3.TOP_SE,
        Anchor3.TOP_MIDDLE,
    }
    BOTTOM = {
        Anchor3.BOTTOM_SW,
        Anchor3.BOTTOM_NW,
        Anchor3.BOTTOM_NE,
        Anchor3.BOTTOM_SE,
    }
    # middle of top or bottom face
    MIDDLE_FACE = CENTER_FACE = CENTRE_FACE = {
        Anchor3.BOTTOM_MIDDLE,
        Anchor3.TOP_MIDDLE,
    }
    NORTH = {Anchor3.TOP_NW, Anchor3.TOP_NE, Anchor3.BOTTOM_NW, Anchor3.BOTTOM_NE}
    SOUTH = {Anchor3.TOP_SW, Anchor3.TOP_SE, Anchor3.BOTTOM_SW, Anchor3.BOTTOM_SE}
    EAST = {Anchor3.TOP_NE, Anchor3.TOP_SE, Anchor3.BOTTOM_NE, Anchor3.BOTTOM_SE}
    WEST = {Anchor3.TOP_SW, Anchor3.TOP_NW, Anchor3.BOTTOM_SW, Anchor3.BOTTOM_NW}


class Vec3(NamedTuple):
    """
    A position in the world, or an offset between two positions.

    It is a named tuple of ``x``, ``y`` and ``z``. Y is up. It supports
    ``+``, ``-``, ``*``, ``/`` and ``//`` with another Vec3 (each coordinate
    with its partner) or with a number (applied to every coordinate), and
    ``abs()``, ``round()``, ``math.floor()`` and ``math.ceil()``.

    Example::

        from mciwb.imports import Direction, Vec3

        pos = Vec3(10, 64, -3)
        above = pos + Direction.UP * 3       # Vec3(x=10, y=67, z=-3)
        offset = above - pos                 # Vec3(x=0, y=3, z=0)
        x, y, z = pos
    """

    x: Number = 0
    y: Number = 0
    z: Number = 0

    def __abs__(self):
        return type(self)(abs(self.x), abs(self.y), abs(self.z))

    def __add__(self, other):
        if isinstance(other, Vec3):
            return type(self)(self.x + other.x, self.y + other.y, self.z + other.z)

        return type(self)(self.x + other, self.y + other, self.z + other)

    def __ceil__(self):
        return type(self)(ceil(self.x), ceil(self.y), ceil(self.z))

    def __floor__(self):
        return type(self)(floor(self.x), floor(self.y), floor(self.z))

    def __floordiv__(self, other):
        if isinstance(other, Vec3):
            return type(self)(self.x // other.x, self.y // other.y, self.z // other.z)

        return type(self)(self.x // other, self.y // other, self.z // other)

    def __getitem__(self, index_or_key: int | str):  # type: ignore
        """
        Get a coordinate by its index (0, 1 or 2) or its name
        (``"x"``, ``"y"`` or ``"z"``).
        """
        # a coordinate's name gives its attribute, so that dict(vec) and
        # **vec work; everything else is an ordinary tuple lookup
        if isinstance(index_or_key, str) and index_or_key in self.keys():
            return getattr(self, index_or_key)

        return tuple.__getitem__(self, index_or_key)  # type: ignore

    def __mul__(self, other):
        if isinstance(other, Vec3):
            return self.__matmul__(other)

        return type(self)(self.x * other, self.y * other, self.z * other)

    def __matmul__(self, other: Vec3):
        return type(self)(self.x * other.x, self.y * other.y, self.z * other.z)

    def __neg__(self):
        return type(self)(-self.x, -self.y, -self.z)

    def __pos__(self):
        return self  # No operation necessary.

    def __round__(self, ndigits: int = 0):
        return type(self)(
            round(self.x, ndigits), round(self.y, ndigits), round(self.z, ndigits)
        )

    def __sub__(self, other):
        if isinstance(other, Vec3):
            return type(self)(self.x - other.x, self.y - other.y, self.z - other.z)

        return type(self)(self.x - other, self.y - other, self.z - other)

    def __truediv__(self, other):
        if isinstance(other, Vec3):
            return type(self)(self.x / other.x, self.y / other.y, self.z / other.z)

        return type(self)(self.x / other, self.y / other, self.z / other)

    def keys(self):
        """
        Returns:
            The names of the coordinates, ``("x", "y", "z")``.
        """
        return self._fields

    def with_ints(self):
        """
        Round every coordinate down to a whole number.

        Returns:
            The position of the block that contains this point.
        """
        # floor is consistent with minecraft's handling of negative coords
        return type(self)(floor(self.x), floor(self.y), floor(self.z))

    @property
    def volume(self):
        """The number of blocks in a box of this size (``dx * dy * dz``)."""
        return self.dx * self.dy * self.dz

    @property
    def is_direction(self):
        """True if exactly one coordinate is not zero."""
        # != and not truthiness: NaN counts as not zero
        return sum(coord != 0 for coord in self) == 1

    @property
    def dx(self):  # pylint: disable=C0103
        """The absolute value of x."""
        return abs(self.x)

    @property
    def dy(self):  # pylint: disable=C0103
        """The absolute value of y."""
        return abs(self.y)

    @property
    def dz(self):  # pylint: disable=C0103
        """The absolute value of z."""
        return abs(self.z)

    @property
    def length(self):
        """The length of the vector, in a straight line."""
        # ** and not hypot(): the rounding and the overflow errors differ
        return sqrt(self.dx**2 + self.dy**2 + self.dz**2)

    @property
    def west(self):
        """True if the vector points west (x is negative)."""
        return self.x < 0

    @property
    def east(self):
        """True if the vector points east (x is positive)."""
        return self.x > 0

    @property
    def north(self):
        """True if the vector points north (z is negative)."""
        return self.z < 0

    @property
    def south(self):
        """True if the vector points south (z is positive)."""
        return self.z > 0

    @property
    def down(self):
        """True if the vector points down (y is negative)."""
        return self.y < 0

    @property
    def up(self):  # pylint: disable=C0103
        """True if the vector points up (y is positive)."""
        return self.y > 0

    @property
    def f_tuple(self):
        """The coordinates as a plain tuple of float."""
        return (float(self.x), float(self.y), float(self.z))

    @property
    def i_tuple(self):
        """The coordinates as a plain tuple of int."""
        return (int(self.x), int(self.y), int(self.z))


class Direction:
    """
    The six unit vectors, as :class:`~mciwb.geometry.Vec3`.

    Multiply one by a number for an offset: ``pos + Direction.NORTH * 5``.

    Example::

        from mciwb.imports import Direction, Vec3

        Direction.cardinals()               # [SOUTH, WEST, NORTH, EAST]
        Direction.name(Direction.EAST)      # "east"
        Direction.facing(Vec3(0, 64, 0), Vec3(9, 64, 2))    # Direction.EAST
    """

    # the cardinals match the order of entity data 'Rotation'
    #: Towards positive z.
    SOUTH = Vec3(0, 0, +1)
    #: Towards negative x.
    WEST = Vec3(-1, 0, 0)
    #: Towards negative z.
    NORTH = Vec3(0, 0, -1)
    #: Towards positive x.
    EAST = Vec3(+1, 0, 0)
    #: Towards positive y.
    UP = Vec3(0, +1, 0)
    #: Towards negative y.
    DOWN = Vec3(0, -1, 0)

    # Direction.name() gets an NBT 'facing' field value from a Direction vector
    _names = ["south", "west", "north", "east", "up", "down"]

    # An indexed lookup like an Enum, useful for quadrant math
    @classmethod
    def values(cls) -> list[Vec3]:
        """
        Returns:
            The six directions, in the order south, west, north, east, up, down.
        """
        return [cls.SOUTH, cls.WEST, cls.NORTH, cls.EAST, cls.UP, cls.DOWN]

    @classmethod
    def all(cls) -> list[Vec3]:
        """
        Returns:
            The six directions, in the same order as :meth:`values`.
        """
        # only this class's own attributes, in the order they are defined
        return [value for value in vars(cls).values() if isinstance(value, Vec3)]

    @classmethod
    def cardinals(cls) -> list[Vec3]:
        """
        Returns:
            The four compass directions, in the order south, west, north,
            east. Each is a quarter turn clockwise (seen from above) from the
            one before.
        """
        # up and down are defined last
        return cls.all()[:-2]

    @classmethod
    def name(cls, direction: Vec3) -> str:
        """
        Get the name of a direction, as Minecraft writes it in a block state
        such as ``facing=north``.

        Args:
            direction: One of the six directions.

        Returns:
            The name in lower case, for example ``"north"``.

        Raises:
            ValueError: If *direction* is not one of the six directions.
        """
        idx = cls.all().index(direction)
        return cls._names[idx]

    @classmethod
    def facing(cls, p1: Vec3, p2: Vec3) -> Vec3:
        """
        Get the compass direction that someone at one point faces to look at
        another.

        Args:
            p1: The point to look from.
            p2: The point to look at. The heights of the points are ignored.

        Returns:
            The nearest of the four compass directions. It is east if the
            points are in the same column.
        """
        angle = atan2(p2.z - p1.z, p2.x - p1.x)
        angle += pi * 5 / 4
        angle /= pi / 2
        quarter = int(angle)
        quarter = (quarter + 1) % 4
        return cls.values()[quarter]


class Planes3d(Enum):
    """
    The three planes that :meth:`Blocks.rotate() <mciwb.cuboids.Blocks.rotate>`
    can turn blocks in.

    Each value is the pair of array axes that make the plane, where 0 is x,
    1 is y and 2 is z.
    """

    XY = (0, 1)
    XZ = (0, 2)
    YZ = (1, 2)


#: The type of a row of :class:`~mciwb.item.Item`: a list, or a 1D
#: :class:`numpy.ndarray`.
Row = list[Item] | np.ndarray
#: The type of a 2D array of :class:`~mciwb.item.Item`: a list of rows, or
#: a 2D :class:`numpy.ndarray`. :func:`~mciwb.shapes.poly_profile` makes
#: one.
Profile = list[Row] | np.ndarray
#: The type of a 3D array of :class:`~mciwb.item.Item`, indexed
#: ``cuboid[x][y][z]``: nested lists, or a 3D :class:`numpy.ndarray`. It is
#: what :func:`~mciwb.cuboids.grab` returns and what
#: :class:`~mciwb.cuboids.Blocks` places.
Cuboid = list[Profile] | np.ndarray

#: A :data:`Cuboid`, a :data:`Profile` or a :data:`Row`.
Items = Cuboid | Profile | Row

#: The most blocks that Minecraft fills with one ``/fill`` command.
MAX_MINECRAFT_FILL_COMMAND = 32768


class Volume:
    """
    A box of blocks in the world, with its sides along the axes.

    Make one with :meth:`from_corners` (two opposite corners) or
    :meth:`from_anchor` (one point, a size, and which point of the box that
    is). ``Volume()`` itself makes an empty box at the origin.

    Example::

        from mciwb.imports import Item, Vec3, Volume, get_client

        box = Volume.from_corners(Vec3(0, 64, 0), Vec3(9, 68, 9))
        box.size                            # Vec3(x=10, y=5, z=10)
        box.fill(get_client(), Item.STONE)
        box.inside(Vec3(3, 65, 3))          # True
    """

    def __init__(self):
        #: The corner with the lowest x, y and z.
        self.start = Vec3(0, 0, 0)  # lowest coordinate in the volume
        #: The corner with the highest x, y and z. It is inside the box.
        self.end = Vec3(0, 0, 0)  # highest coordinate in the volume
        #: The number of blocks along x, y and z.
        self.size = Vec3(0, 0, 0)  # the dimensions of the volume

        # NOTE: position == start when self.anchor == Anchor3.BOTTOM_NW
        #: Which point of the box :attr:`position` is.
        self.anchor = Anchor3.BOTTOM_NW  # the anchor point for position
        #: The position of the anchor point.
        self.position = Vec3(0, 0, 0)  # the positon of the anchor point

    @classmethod
    def from_anchor(cls, position: Vec3, size: Vec3, anchor: Anchor3) -> Volume:
        """
        Make a box from one point and a size.

        Args:
            position: The position of the anchor point.
            size: The number of blocks along x, y and z.
            anchor: Which point of the box is at *position*.

        Returns:
            The box.
        """
        volume = Volume()
        volume.position = Vec3(*position)
        volume.size = Vec3(*size)
        volume.anchor = anchor

        offset = Vec3(0, 0, 0)
        if anchor in Anchor3Face.TOP:
            offset += Vec3(0, 1 - size.y, 0)
        if anchor in Anchor3Face.SOUTH:
            offset += Vec3(0, 0, 1 - size.z)
        if anchor in Anchor3Face.EAST:
            offset += Vec3(1 - size.x, 0, 0)
        if anchor in Anchor3Face.MIDDLE_FACE:  # middle of top or bottom
            offset -= Vec3(int(size.x / 2), 0, int(size.z / 2))
        elif anchor is Anchor3.MIDDLE:
            offset = Vec3(-1, -1, -1) * (size / 2).with_ints()

        volume.start = position + offset
        volume.end = volume.start + (volume.size - 1)

        return volume

    @classmethod
    def from_corners(cls, start: Vec3, end: Vec3) -> Volume:
        """
        Make a box from two opposite corners. Both are inside the box.

        Args:
            start: One corner. It is rounded down to whole blocks.
            end: The opposite corner, rounded down in the same way.

        Returns:
            The box. Its ``position`` and ``start`` are the corner with the
            lowest x, y and z, whichever corners were given.
        """
        volume = Volume()
        start = Vec3(*start).with_ints()
        end = Vec3(*end).with_ints()

        # normalize start and end so all start coords are minima
        volume.position = volume.start = Vec3(
            min(start.x, end.x), min(start.y, end.y), min(start.z, end.z)
        )
        volume.end = Vec3(max(start.x, end.x), max(start.y, end.y), max(start.z, end.z))
        volume.size = (volume.end - volume.start) + 1

        return volume

    def inside(
        self, position: Vec3, xtol: int = 0, ytol: int = 0, ztol: int = 0
    ) -> bool:
        """
        Check whether a position is in the box.

        Args:
            position: The position to check.
            xtol: How far outside the box, along x, still counts as inside.
            ytol: The same, along y.
            ztol: The same, along z.

        Returns:
            True if the position is in the box, or within the tolerances
            of it.
        """
        return (
            self.start.x - xtol <= position.x <= self.end.x + xtol
            and self.start.y - ytol <= position.y <= self.end.y + ytol
            and self.start.z - ztol <= position.z <= self.end.z + ztol
        )

    def move(self, distance: Vec3) -> None:
        """
        Move the box. This changes the Volume, not the blocks in the world.

        Args:
            distance: How far to move it along x, y and z.
        """
        self.start += distance
        self.end += distance
        self.position += distance

    def move_to(self, position: Vec3) -> None:
        """
        Move the box so that its anchor point is at a new position. This
        changes the Volume, not the blocks in the world.

        Args:
            position: The new position of the anchor point.
        """
        self.start += position - self.position
        self.end += position - self.position
        self.position = position

    def fill(self, client: Client, block: Item = Item.AIR):
        """
        Fill the box with one type of block, replacing every block in it.

        A box of any size can be filled: one that is too big for a single
        ``/fill`` command is split into boxes that are small enough. A box
        with no blocks, such as ``Volume()``, sends no command.

        Args:
            client: The RCON client, from :func:`~mciwb.get_client`.
            block: The block to fill with. The default, air, clears the box.
        """
        limit = MAX_MINECRAFT_FILL_COMMAND - 1
        x, y, z = int(self.size.x), int(self.size.y), int(self.size.z)
        if 0 in (x, y, z):
            return  # no blocks to fill
        # box dimensions: whole layers of the volume where they fit, else rows
        sx = min(x, limit)
        sz = min(z, max(1, limit // sx))
        sy = min(y, max(1, limit // (sx * sz)))
        for oy in range(0, y, sy):
            for oz in range(0, z, sz):
                for ox in range(0, x, sx):
                    start = self.start + Vec3(ox, oy, oz)
                    end = self.start + Vec3(
                        min(ox + sx, x) - 1, min(oy + sy, y) - 1, min(oz + sz, z) - 1
                    )
                    client.fill(start, end, block.value, mode=FillMode.REPLACE)

    def walls(
        self,
        client: Client,
        block: Item,
        *,
        thickness: int = 1,
        top: bool = True,
        bottom: bool = True,
        north: bool = True,
        south: bool = True,
        east: bool = True,
        west: bool = True,
    ) -> None:
        """
        Build walls on the faces of the box, leaving the inside as it is.

        Args:
            client: The RCON client, from :func:`~mciwb.get_client`.
            block: The block to build the walls from.
            thickness: The thickness of the walls, in blocks. The bottom is
                always 2 blocks thick.
            top: Build the top face.
            bottom: Build the bottom face.
            north: Build the north face.
            south: Build the south face.
            east: Build the east face.
            west: Build the west face.
        """
        t = thickness - 1
        b = block.value
        if north:
            client.fill(self.start, Vec3(self.end.x, self.end.y, self.start.z + t), b)
        if south:
            client.fill(self.end, Vec3(self.start.x, self.start.y, self.end.z - t), b)
        if west:
            client.fill(self.start, Vec3(self.start.x + t, self.end.y, self.end.z), b)
        if east:
            client.fill(self.end, Vec3(self.end.x - t, self.start.y, self.start.z), b)
        if top:
            client.fill(self.end, Vec3(self.start.x, self.end.y - t, self.start.z), b)
        if bottom:
            client.fill(self.start, Vec3(self.end.x, self.start.y + 1, self.end.z), b)
