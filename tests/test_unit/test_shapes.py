"""Tests for mciwb.shapes: the profile helpers, polygon and its extruder."""

from pathlib import Path
from unittest import TestCase

import numpy as np
import pytest
from mcipc.rcon.enumerations import FillMode

from mciwb.cuboids import grab, load_items
from mciwb.geometry import Anchor3, Direction, Vec3, Volume
from mciwb.item import Item
from mciwb.shapes import _extrude, poly_profile, polygon, validate
from tests.mockclient import MockClient

cubes_dir = Path(__file__).parent / "cubes"


class TestPoly(TestCase):
    @pytest.fixture(autouse=True)
    def _use_mock_client(self, mock_client: MockClient):
        self.client = mock_client

    def test_poly(self):
        client = self.client

        # the mock world's compare() does not wrap around to negative positions
        center = Vec3(x=10, y=0, z=10)
        corner = Vec3(x=8, y=0, z=8)

        polygon(
            client,  # type: ignore
            center=center,
            sides=4,
            height=2,
            diameter=5,
            item=Item.BLUE_CONCRETE,
            offset=None,
            direction=Direction.UP,
        )

        # test against a saved cube
        cube_path = cubes_dir / "poly.cube"
        expected = load_items(cube_path)

        # also test using the grab function
        vol = Volume.from_anchor(center, Vec3(5, 5, 5), Anchor3.BOTTOM_CENTER)
        cuboid = grab(
            client,  # type: ignore
            vol,
        )

        assert client.compare(corner, expected)

        assert cuboid == expected

    def test_filled_poly(self):
        client = self.client

        # the mock world's compare() does not wrap around to negative positions
        center = Vec3(x=10, y=0, z=10)
        corner = Vec3(x=8, y=0, z=8)

        polygon(
            client,  # type: ignore
            center=center,
            sides=4,
            height=2,
            diameter=5,
            item=Item.BLUE_CONCRETE,
            offset=None,
            direction=Direction.UP,
            fill_item=Item.RED_CONCRETE,
        )

        # test against a saved cube
        cube_path = cubes_dir / "polyfill.cube"
        expected = load_items(cube_path)

        assert client.compare(corner, expected)


def test_polygon_with_an_odd_number_of_sides_is_centred(mock_client: MockClient):
    """
    A triangle's corners are not symmetrical about its centre, so the
    centre is not the middle cell of its profile.
    """
    center = Vec3(20, 0, 20)

    polygon(mock_client, center, height=1, diameter=15, sides=3)  # type: ignore

    # poly_points gives corners at (4, 7), (-8, 0) and (4, -7) from the centre
    for corner in (Vec3(7, 0, -4), Vec3(0, 0, 8), Vec3(-7, 0, -4)):
        assert mock_client.getblock(center + corner) == Item.STONE
    # and the whole triangle is inside them
    stone = np.argwhere(mock_client.world == Item.STONE)
    assert stone.min(axis=0).tolist() == [13, 0, 16]
    assert stone.max(axis=0).tolist() == [27, 0, 28]


class FillRecorder:
    """A stand-in client that only notes the fill calls it is sent."""

    def __init__(self):
        self.fills = []

    def fill(self, start, end, block, **kwargs):
        self.fills.append((start, end, block, kwargs))


# a 3 x 3 profile with a different block in every cell, top row first
GRID = np.array(
    [
        [Item.OAK_LOG, Item.BIRCH_LOG, Item.SPRUCE_LOG],
        [Item.COAL_ORE, Item.IRON_ORE, Item.GOLD_ORE],
        [Item.RED_WOOL, Item.LIME_WOOL, Item.BLUE_WOOL],
    ],
    dtype=object,
)
ORIGIN = Vec3(20, 70, -5)


def _offset(direction: Vec3, right: int, above: int) -> Vec3:
    """Where a cell ``right`` of and ``above`` the middle cell should go."""
    table = {
        Direction.NORTH: Vec3(right, above, 0),
        Direction.SOUTH: Vec3(-right, above, 0),
        Direction.EAST: Vec3(0, above, right),
        Direction.WEST: Vec3(0, above, -right),
        Direction.UP: Vec3(right, 0, above),
        Direction.DOWN: Vec3(right, 0, -above),
    }
    return table[direction]


@pytest.mark.parametrize("direction", Direction.values(), ids=Direction.name)
def test_extrude_places_profile_around_its_middle(direction):
    client = FillRecorder()
    length = 4

    _extrude(
        client,  # type: ignore
        GRID,
        ORIGIN,
        length=length,
        direction=direction,
        mode=FillMode.REPLACE,
    )

    far_end = ORIGIN + direction * (length - 1)
    # one fill per cell, the top row first and each row from left to right
    expected = []
    for row in range(3):
        for col in range(3):
            shift = _offset(direction, right=col - 1, above=1 - row)
            expected.append(
                (
                    ORIGIN + shift,
                    far_end + shift,
                    GRID[row][col],
                    {"mode": FillMode.REPLACE, "filter": None},
                )
            )
    assert client.fills == expected
    # the middle cell runs along the line from the start
    assert client.fills[4][:3] == (ORIGIN, far_end, Item.IRON_ORE)


def test_extrude_defaults_to_one_layer_upwards_keeping_blocks():
    client = FillRecorder()
    _extrude(client, np.array([[Item.BRICKS]], dtype=object), (3, 4, 5))  # type: ignore
    assert client.fills == [
        (
            Vec3(3, 4, 5),
            Vec3(3, 4, 5),
            Item.BRICKS,
            {"mode": FillMode.KEEP, "filter": None},
        )
    ]


def test_extrude_converts_none_and_names_to_items():
    client = FillRecorder()
    profile = np.array(
        [[None, "cobblestone"], ["minecraft:sand", Item.CLAY]], dtype=object
    )

    _extrude(client, profile, ORIGIN, direction=Direction.EAST)  # type: ignore

    blocks = [fill[2] for fill in client.fills]
    assert blocks == [Item.AIR, Item.COBBLESTONE, Item.SAND, Item.CLAY]
    assert all(isinstance(block, Item) for block in blocks)


def test_extrude_bad_name_sends_nothing():
    client = FillRecorder()
    # the bad name is in the last cell: the cells before it must not be sent
    profile = np.array(
        [[Item.SAND, Item.CLAY], [Item.DIRT, "not_a_block"]], dtype=object
    )

    with pytest.raises(ValueError, match="not a valid Item"):
        _extrude(client, profile, ORIGIN)  # type: ignore

    assert client.fills == []


@pytest.mark.parametrize(
    "direction, message",
    [
        (Vec3(0, 0, 0), "Cannot determine offset."),
        (0, "Not one direction given."),
        (False, "Not one direction given."),
    ],
)
def test_extrude_rejects_no_direction(direction, message):
    client = FillRecorder()

    with pytest.raises(ValueError) as error:
        _extrude(client, GRID, ORIGIN, length=3, direction=direction)  # type: ignore

    assert str(error.value) == message
    assert client.fills == []


def test_extrude_rejects_a_profile_that_is_not_2d():
    client = FillRecorder()
    with pytest.raises(ValueError, match="Invalid matrix"):
        _extrude(client, [Item.SAND, Item.CLAY], ORIGIN)  # type: ignore
    assert client.fills == []


S, G = Item.SANDSTONE, Item.GRAVEL
RAGGED = [[S, G, S], [G, S]]


@pytest.mark.parametrize(
    "items, dimensions",
    [
        ([S, G, G, S], 1),
        ([[S, G], [G, S], [S, S]], 2),
        ([[[S, G], [G, S]], [[G, G], [S, S]]], 3),
        (np.full((2, 3), S, dtype=object), 2),
        # rows of different lengths
        (RAGGED, 0),
        ([[], [S, G]], 0),
        # a cuboid with such a profile in it
        ([[[S, G, S], [G, S, G]], RAGGED], 0),
        # a row that mixes items with a list
        ([S, [G, S], G], 0),
    ],
)
def test_validate_counts_dimensions(items, dimensions):
    assert validate(items) == dimensions


def test_poly_profile_of_a_shape_that_is_not_symmetrical():
    """a triangle's corners are at x = -5 and x = 2: no row wraps round"""
    profile = poly_profile(sides=3, diameter=9, item=Item.STONE)

    drawn = ["".join("#" if c == Item.STONE else "." for c in r) for r in profile]
    assert drawn == [
        "....#....",
        "...#.#...",
        "...#.#...",
        "..#...#..",
        "..#...#..",
        ".#.....#.",
        ".#.....#.",
        "#########",
    ]
