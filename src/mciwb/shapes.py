"""
Shapes made by extruding a 2D profile of blocks along a line.

:func:`~mciwb.shapes.polygon` extrudes a regular polygon, which makes
towers, floors and clearings. It sends one ``/fill`` command for each
block of the profile.

Scripts import it from :mod:`mciwb.imports`.
"""

import math

import numpy as np
from mcipc.rcon.enumerations import FillMode
from mcipc.rcon.je import Client

from mciwb.geometry import (
    Direction,
    Items,
    Vec3,
)
from mciwb.item import Item

__all__ = ["polygon"]


def validate(items: Items):
    """
    Count the dimensions of a row, profile or cuboid.

    Args:
        items: The items to check.

    Returns:
        1 for a row, 2 for a profile, 3 for a cuboid, or 0 if the rows are
        not all the same length.
    """
    try:
        dims = np.array(items).ndim
    except ValueError:
        dims = 0

    return dims


def poly_points(diameter: int, sides: int, offset: float | None = None):
    """
    Work out the corners of a regular polygon centred on (0, 0).

    Args:
        diameter: The length of each side: about this many blocks. For a
            square, an odd diameter is its width. A polygon with more
            sides is wider than its diameter.
        sides: The number of sides.
        offset: The angle of the first corner in radians. The default is
            half the angle between two corners, which puts a side, not a
            corner, on the positive x axis.

    Returns:
        The x coordinates of the corners, and their z coordinates.

    Raises:
        ValueError: If *sides* is less than 3.
    """

    x_points: list[int] = []
    z_points: list[int] = []

    if sides < 3:
        raise ValueError("Number of sides must be at least 3.")

    # calc the radius to the corners
    radius = diameter // 2 / math.sin(math.pi / sides)

    angle = 2 * math.pi / sides
    offset = angle / 2 if offset is None else offset

    for i in range(sides):
        x_points.append(round(radius * math.cos(i * angle + offset)))
        z_points.append(round(radius * math.sin(i * angle + offset)))

    return x_points, z_points


def poly_profile(
    sides=4,
    diameter=15,
    item: Item = Item.STONE,
    offset=None,
    fill_item: Item = Item.AIR,
) -> np.ndarray:
    """
    Make a profile that holds the outline of a regular polygon. The profile
    is just large enough for the polygon.

    Args:
        sides: The number of sides.
        diameter: The length of each side, in blocks (see
            :func:`poly_points`).
        item: The item to draw the outline in.
        offset: The angle of the first corner in radians (see
            :func:`poly_points`).
        fill_item: The item to fill the inside with. The default, air,
            leaves it empty.

    Returns:
        The profile, a 2D array of :class:`~mciwb.item.Item` with air
        outside the polygon.

    Raises:
        ValueError: If *sides* is less than 3.
    """

    x_points, z_points = poly_points(diameter=diameter, sides=sides, offset=offset)
    x_size = max(x_points) - min(x_points) + 1
    z_size = max(z_points) - min(z_points) + 1
    vertices = list(zip(x_points, z_points, strict=True))

    profile = np.full(shape=(x_size, z_size), fill_value=Item.AIR, dtype=Item)
    # the cell of (0, 0), which is not the middle if the corners are not
    # symmetrical about it: a triangle's are not
    center = -min(x_points), -min(z_points)

    return poly_draw(profile, vertices, center, item, fill_item=fill_item)


def poly_draw(
    profile: np.ndarray,
    vertices: list[tuple[int, int]],
    center: tuple[int, int],
    item: Item,
    fill_item: Item = Item.AIR,
) -> np.ndarray:
    """
    Draw a polygon in a profile, as lines between its corners.

    Args:
        profile: The 2D array of :class:`~mciwb.item.Item` to draw in. It
            is changed in place.
        vertices: The corners, as (x, z) relative to *center*.
        center: The indices in *profile* of the polygon's centre.
        item: The item to draw the lines in.
        fill_item: The item to fill the inside with. The default, air,
            leaves it empty.

    Returns:
        *profile*.
    """

    def add_2d(x: tuple[int, int], z: tuple[int, int]) -> tuple[int, int]:
        return (x[0] + z[0], x[1] + z[1])

    sides = len(vertices)

    for i in range(sides):
        draw_line_xz(
            profile,
            add_2d(center, vertices[i]),
            add_2d(center, vertices[(i + 1) % sides]),
            item,
        )

    if fill_item != Item.AIR:
        for r in range(profile.shape[0]):
            row = profile[r]
            result = np.where(row != Item.AIR)
            positions = result[0]
            if len(positions) == 2:
                row[positions[0] + 1 : positions[1]] = fill_item

    return profile


def draw_line_xz(
    profile: np.ndarray,
    start: tuple[int, int],  # x, z
    end: tuple[int, int],  # x, z
    item: Item = Item.AIR,
    overlap: int = 0,
):
    """
    Draw a straight line in a profile.

    Args:
        profile: The 2D array of :class:`~mciwb.item.Item` to draw in. It
            is changed in place.
        start: The indices of one end of the line.
        end: The indices of the other end.
        item: The item to draw the line in.
        overlap: Not used.
    """

    def delta(n1, n2):
        return (-1, n1 - n2) if n1 > n2 else (1, n2 - n1)

    dir_x, delta_x = delta(start[0], end[0])
    dir_z, delta_z = delta(start[1], end[1])

    steps = max(delta_x, delta_z) or 1

    x_step = delta_x / steps * dir_x
    z_step = delta_z / steps * dir_z

    x, z = start[0], start[1]
    next_x, next_z = x, z

    profile[x][z] = item

    for _i in range(steps + 1):
        if (x, z) != (round(next_x), round(next_z)):
            x, z = round(next_x), round(next_z)
            profile[x][z] = item
        next_z += z_step
        next_x += x_step


def _cell_offset(direction: Vec3, right: int, above: int) -> Vec3:
    """
    Work out where a cell of a profile goes, relative to the profile's
    middle cell, when the profile faces along *direction*.

    Only the signs of *direction* matter. If it has more than one non-zero
    coordinate, the first of north, south, east, west, up and down that it
    points to decides.

    Args:
        direction: The way the profile is extruded.
        right: How many columns the cell is to the right of the middle.
        above: How many rows the cell is above the middle. Row 0 is the top.

    Returns:
        The offset of the cell.

    Raises:
        ValueError: If *direction* is all zeros.
    """
    if direction.north:
        return Vec3(right, above, 0)
    if direction.south:
        return Vec3(-right, above, 0)
    if direction.east:
        return Vec3(0, above, right)
    if direction.west:
        return Vec3(0, above, -right)
    if direction.up:
        return Vec3(right, 0, above)
    if direction.down:
        return Vec3(right, 0, -above)
    raise ValueError("Cannot determine offset.")


def _extrude(
    client: Client,
    profile: np.ndarray,
    start: Vec3,
    *,
    length: int = 1,
    direction: Vec3 = Direction.UP,
    mode: FillMode = FillMode.KEEP,
    origin: tuple[int, int] | None = None,
) -> None:
    """
    Extrude a 2D profile of blocks along *direction*, with one ``/fill``
    command for each block of the profile. The engine of :func:`polygon`.

    Args:
        client: The RCON client.
        profile: The 2D array of items. ``None`` means air. Its *origin*
            cell goes at *start*, and row 0 is the top.
        start: The position of the profile's *origin* cell at the start.
        length: How many blocks long to make the shape.
        direction: Which way to extrude. It is not checked for being a
            unit vector.
        mode: What to do with the blocks that are already there.
        origin: The row and column of the cell that goes at *start*. The
            default is the middle cell.

    Raises:
        ValueError: If *profile* is not 2D, if *direction* is falsy or all
            zeros, or if a cell is not an item. No command is sent.
    """
    start = Vec3(*start)  # Ensure Vec3 object.

    if validate(profile) != 2:
        raise ValueError("Invalid matrix.")

    end = start + direction * (length - 1)

    if not direction:
        raise ValueError("Not one direction given.")

    # convert every cell first, so that a bad item sends no commands
    blocks = [
        [Item.AIR if cell is None else Item(cell) for cell in row] for row in profile
    ]

    # this cell of the profile goes on the line from start to end
    mid_row, mid_col = origin or (len(profile) // 2, len(profile[0]) // 2)

    for row_idx, row in enumerate(blocks):
        for col_idx, block in enumerate(row):
            offset = _cell_offset(direction, col_idx - mid_col, mid_row - row_idx)
            client.fill(start + offset, end + offset, block, mode=mode, filter=None)


def polygon(
    client: Client,
    center: Vec3,
    height: int,
    diameter: int,
    sides=4,
    direction=Direction.UP,
    item: Item = Item.STONE,
    offset=None,
    mode=FillMode.KEEP,
    fill_item: Item = Item.AIR,
):
    """
    Build a hollow prism with a regular polygon as its cross section: a
    tower, or with *fill_item* a floor.

    Args:
        client: The RCON client, from :func:`~mciwb.get_client`.
        center: The centre of the polygon at the start of the prism.
        height: The length of the prism along *direction*, in blocks.
        diameter: The length of each side: about this many blocks. For a
            square, an odd diameter is its width. A polygon with more
            sides is wider: with 12 sides, a diameter of 3 gives a tower
            9 blocks across.
        sides: The number of sides.
        direction: Which way the prism runs. The default, up, makes a
            tower.
        item: The item to build the sides from.
        offset: The angle of the first corner in radians. The default puts
            a side, not a corner, towards positive x.
        mode: What to do with the blocks that are already there. The
            default, ``FillMode.KEEP``, fills only air.
        fill_item: The item to fill the inside with. The default is air.

    The air of the polygon's profile is placed like its other blocks. With
    the default *mode* that changes nothing. With ``FillMode.REPLACE`` it
    clears the inside, and the corners of the square that the polygon fits
    in.

    Raises:
        ValueError: If *sides* is less than 3.

    Example::

        from mciwb.imports import FillMode, Item, Vec3, get_client, polygon

        # a hexagonal tower of stone bricks, 10 high
        polygon(get_client(), Vec3(0, 64, 0), height=10, diameter=9,
                sides=6, item=Item.STONE_BRICKS)
        # clear a 21 x 21 square, 3 high
        polygon(get_client(), Vec3(0, 64, 0), height=3, diameter=21,
                item=Item.AIR, mode=FillMode.REPLACE)
    """
    # TODO - lots of arguments here - maybe should use classes for the API
    # instead? Tunnel, Polygon ...

    profile = poly_profile(
        sides=sides, diameter=diameter, item=item, offset=offset, fill_item=fill_item
    )
    # the polygon's centre is not the middle cell of the profile when its
    # corners are not symmetrical about it, as with an odd number of sides
    x_points, z_points = poly_points(diameter=diameter, sides=sides, offset=offset)
    _extrude(
        client,
        profile,
        center,
        length=height,
        direction=direction,
        mode=mode,
        origin=(-min(x_points), -min(z_points)),
    )
