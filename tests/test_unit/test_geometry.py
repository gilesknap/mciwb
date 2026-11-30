"""Tests for mciwb.geometry: Vec3, Volume and Direction."""

import math
from itertools import product
from unittest import TestCase

import numpy as np
import pytest
from mcipc.rcon.enumerations import FillMode

from mciwb.geometry import MAX_MINECRAFT_FILL_COMMAND, Anchor3, Direction, Vec3, Volume
from mciwb.item import Item
from tests.mockclient import MockClient


class TestVolume(TestCase):
    """Tests the Volume constructor."""

    def test_anchors_odd_size(self):
        size = Vec3(3, 3, 3)
        position = Vec3(0, 0, 0)

        v = Volume.from_anchor(position, size, anchor=Anchor3.MIDDLE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-1, -1, -1))
        self.assertTrue(v.end == Vec3(1, 1, 1))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.BOTTOM_NW)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(0, 0, 0))
        self.assertTrue(v.end == Vec3(2, 2, 2))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.BOTTOM_NE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-2, 0, 0))
        self.assertTrue(v.end == Vec3(0, 2, 2))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.BOTTOM_SE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-2, 0, -2))
        self.assertTrue(v.end == Vec3(0, 2, 0))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.BOTTOM_SW)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(0, 0, -2))
        self.assertTrue(v.end == Vec3(2, 2, 0))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.BOTTOM_MIDDLE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-1, 0, -1))
        self.assertTrue(v.end == Vec3(1, 2, 1))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.TOP_NW)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(0, -2, 0))
        self.assertTrue(v.end == Vec3(2, 0, 2))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.TOP_NE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-2, -2, 0))
        self.assertTrue(v.end == Vec3(0, 0, 2))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.TOP_SE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-2, -2, -2))
        self.assertTrue(v.end == Vec3(0, 0, 0))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.TOP_SW)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(0, -2, -2))
        self.assertTrue(v.end == Vec3(2, 0, 0))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.TOP_MIDDLE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-1, -2, -1))
        self.assertTrue(v.end == Vec3(1, 0, 1))
        self.assertTrue(v.size == size)

    def test_anchors_even_size(self):
        size = Vec3(4, 4, 4)
        position = Vec3(0, 0, 0)

        v = Volume.from_anchor(position, size, anchor=Anchor3.MIDDLE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-2, -2, -2))
        self.assertTrue(v.end == Vec3(1, 1, 1))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.BOTTOM_NW)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(0, 0, 0))
        self.assertTrue(v.end == Vec3(3, 3, 3))
        self.assertTrue(v.size == size)

        v = Volume.from_anchor(position, size, anchor=Anchor3.BOTTOM_NE)
        self.assertTrue(v.position == position)
        self.assertTrue(v.start == Vec3(-3, 0, 0))
        self.assertTrue(v.end == Vec3(0, 3, 3))
        self.assertTrue(v.size == size)

    def test_bounds_odd_size(self):
        size = Vec3(3, 3, 3)
        position = Vec3(-1, -1, -1)

        for x, y, z in product([1, -1], [1, -1], [1, -1]):
            start = Vec3(x, y, z)
            opposite = Vec3(-x, -y, -z)
            print(start, opposite)
            v = Volume.from_corners(start, end=opposite)
            print(v.start, v.end, v.position, v.size)
            self.assertTrue(v.position == position)
            self.assertTrue(v.size == size)


class TestVolumeFill(TestCase):
    """Volume.fill replaces every block, whatever the volume's size."""

    @pytest.fixture(autouse=True)
    def _use_mock_client(self, mock_client: MockClient):
        self.client = mock_client

    def check_fill(self, size: Vec3):
        client = self.client
        # the mock world's compare() does not wrap around to negative positions
        start = Vec3(5, 5, 5)
        vol = Volume.from_anchor(start, size, anchor=Anchor3.BOTTOM_NW)
        # existing terrain, with an air pocket, overlapping the volume
        client.fill(start, start + Vec3(size.x, 5, size.z), Item.STONE)
        client.setblock(start + Vec3(1, 1, 1), Item.AIR)

        vol.fill(client, Item.GOLD_BLOCK)  # type: ignore
        x, y, z = int(size.x), int(size.y), int(size.z)
        self.assertTrue(client.compare(start, np.full((x, y, z), Item.GOLD_BLOCK)))
        # nothing outside the volume changed
        self.assertEqual(client.getblock(start + Vec3(x, 0, 0)), Item.STONE)
        self.assertEqual(client.getblock(start + Vec3(0, y, 0)), Item.AIR)

        vol.fill(client, Item.AIR)  # type: ignore
        self.assertTrue(client.compare(start, np.full((x, y, z), Item.AIR)))
        self.assertEqual(client.getblock(start + Vec3(x, 0, 0)), Item.STONE)

    def test_small_fill_replaces(self):
        self.check_fill(Vec3(5, 6, 7))

    def test_large_fill_replaces(self):
        size = Vec3(40, 25, 35)
        self.assertGreaterEqual(size.x * size.y * size.z, MAX_MINECRAFT_FILL_COMMAND)
        self.check_fill(size)

    def test_huge_fill_splits_into_legal_commands(self):
        """every /fill is under the server's limit and the boxes tile the volume"""

        class Recorder:
            def __init__(self):
                self.boxes = []

            def fill(self, start, end, block, mode=None, filter=None):
                self.boxes.append((start, end, mode))

        for size in (Vec3(300, 5, 300), Vec3(40000, 1, 1), Vec3(181, 181, 3)):
            client = Recorder()
            start = Vec3(-7, 3, 11)
            Volume.from_anchor(start, size, anchor=Anchor3.BOTTOM_NW).fill(
                client,  # type: ignore
                Item.STONE,
            )
            covered = set()
            for a, b, mode in client.boxes:
                self.assertEqual(mode, FillMode.REPLACE)
                box = Volume.from_corners(a, b)
                self.assertLess(box.size.volume, MAX_MINECRAFT_FILL_COMMAND)
                for c in product(
                    *(range(lo, hi + 1) for lo, hi in zip(a, b, strict=True))
                ):
                    self.assertNotIn(c, covered)
                    covered.add(c)
            self.assertEqual(len(covered), size.volume)
            self.assertEqual(min(covered), tuple(start))
            self.assertEqual(max(covered), tuple(start + size - 1))

    def test_fill_of_a_volume_with_no_blocks_does_nothing(self):
        for size in (Vec3(0, 0, 0), Vec3(0, 2, 2), Vec3(2, 0, 2), Vec3(2, 2, 0)):
            vol = Volume.from_anchor(Vec3(5, 5, 5), size, anchor=Anchor3.BOTTOM_NW)
            vol.fill(self.client, Item.STONE)  # type: ignore
        Volume().fill(self.client, Item.STONE)  # type: ignore

        self.assertEqual(self.client.block_commands, [])


class TestDirection(TestCase):
    """Tests the Direction class methods."""

    def test_facing(self):
        p1 = Vec3(100, 0, 100)

        p2s = [
            Vec3(100, 0, 100),
            Vec3(205, 0, 100),
            Vec3(-150, 0, 120),
            Vec3(106, 0, -105),
            Vec3(199, 0, 200),
            Vec3(100, 0, 101),
        ]
        dirs = [
            Direction.EAST,
            Direction.EAST,
            Direction.WEST,
            Direction.NORTH,
            Direction.SOUTH,
            Direction.SOUTH,
        ]

        for p2, direction in zip(p2s, dirs, strict=True):
            assert Direction.facing(p1, p2) == direction

    def test_direction_methods(self):
        # classmethod properties were removed in Python 3.13, these are methods now
        assert Direction.cardinals() == [
            Direction.SOUTH,
            Direction.WEST,
            Direction.NORTH,
            Direction.EAST,
        ]
        assert len(Direction.all()) == 6
        assert Direction.values()[4] == Direction.UP
        assert Direction.name(Direction.NORTH) == "north"


class Point(Vec3):
    """A subclass, to check that arithmetic keeps the class of its receiver."""


def test_vec3_defaults_to_zero_and_is_a_tuple():
    assert Vec3() == (0, 0, 0)
    assert Vec3(7) == Vec3(7, 0, 0)
    x, y, z = Vec3(4, 5, 6)
    assert (x, y, z) == (4, 5, 6)


def test_vec3_arithmetic_with_a_vec3_pairs_the_coordinates():
    a, b = Vec3(9, 8, 6), Vec3(2, 4, -3)
    assert a + b == Vec3(11, 12, 3)
    assert a - b == Vec3(7, 4, 9)
    assert a * b == Vec3(18, 32, -18)
    assert a @ b == Vec3(18, 32, -18)
    assert a / b == Vec3(4.5, 2.0, -2.0)
    assert a // b == Vec3(4, 2, -2)


def test_vec3_arithmetic_with_a_number_applies_to_every_coordinate():
    v = Vec3(9, -8, 6.5)
    assert v + 1 == Vec3(10, -7, 7.5)
    assert v - 1 == Vec3(8, -9, 5.5)
    assert v * 2 == Vec3(18, -16, 13.0)
    assert v / 2 == Vec3(4.5, -4.0, 3.25)
    assert v // 2 == Vec3(4, -4, 3.0)


def test_vec3_arithmetic_keeps_the_subclass():
    p = Point(1, -2, 3)
    results = [p + 1, p - Vec3(1, 1, 1), p * 2, p @ p, p // 2, -p, abs(p), round(p)]
    assert all(type(result) is Point for result in results)


def test_vec3_has_no_reflected_operators():
    v = Vec3(1, 2, 3)
    with pytest.raises(TypeError):
        1 + v  # type: ignore
    # this is the tuple's own multiply, which repeats it
    result = 2 * v
    assert type(result) is tuple
    assert result == (1, 2, 3, 1, 2, 3)


def test_vec3_treats_a_plain_tuple_as_a_scalar():
    with pytest.raises(TypeError, match="'int' and 'tuple'"):
        _ = Vec3(4, 4, 4) - (1, 1, 1)
    with pytest.raises(TypeError, match="'int' and 'tuple'"):
        _ = Vec3(4, 4, 4) // (1, 1, 1)


def test_vec3_matmul_reads_the_other_coordinates_by_name():
    with pytest.raises(AttributeError, match="'int' object has no attribute 'x'"):
        Vec3(1, 2, 3) @ 2  # type: ignore


def test_vec3_multiply_by_a_vec3_goes_through_matmul():
    class Marked(Vec3):
        def __matmul__(self, other):  # type: ignore
            return "matmul"

    assert Marked(1, 2, 3) * Vec3(1, 1, 1) == "matmul"
    assert Marked(1, 2, 3) * 2 == Vec3(2, 4, 6)


def test_vec3_unary_operators_and_rounding():
    v = Vec3(-1.5, 2.25, -3)
    assert -v == Vec3(1.5, -2.25, 3)
    assert +v is v
    assert abs(v) == Vec3(1.5, 2.25, 3)
    assert math.floor(v) == Vec3(-2, 2, -3)
    assert math.ceil(v) == Vec3(-1, 3, -3)
    assert v.with_ints() == Vec3(-2, 2, -3)
    assert (v.dx, v.dy, v.dz) == (1.5, 2.25, 3)


def test_vec3_lookup_by_index_and_by_name():
    v = Vec3(7, 8, 9)
    assert (v[0], v[-1]) == (7, 9)
    assert (v["x"], v["y"], v["z"]) == (7, 8, 9)
    assert v[1:] == (8, 9)
    assert v.keys() is Vec3._fields
    assert dict(v) == {"x": 7, "y": 8, "z": 9}
    with pytest.raises(TypeError, match="tuple indices must be integers"):
        v["w"]
    with pytest.raises(IndexError):
        v[3]  # type: ignore


@pytest.mark.parametrize(
    "vector, expected",
    [
        (Vec3(0, -4, 0), True),
        (Vec3(0, 0, 0), False),
        (Vec3(2, 0, 2), False),
        # NaN is not equal to zero
        (Vec3(0, 0, float("nan")), True),
    ],
)
def test_vec3_is_direction(vector, expected):
    assert vector.is_direction is expected


def test_vec3_length():
    assert Vec3(2, -3, 6).length == 7.0
    assert Vec3(0, 0, 0).length == 0.0
    assert isinstance(Vec3(3, 4, 0).length, float)
    # the squares are powers, which overflow with an error and not to infinity
    with pytest.raises(OverflowError):
        _ = Vec3(1e200, 0, 0).length


@pytest.mark.parametrize(
    "vector, names",
    [
        (Vec3(-2, 0, 0), {"west"}),
        (Vec3(2, 0, 0), {"east"}),
        (Vec3(0, 0, -2), {"north"}),
        (Vec3(0, 0, 2), {"south"}),
        (Vec3(0, -2, 0), {"down"}),
        (Vec3(0, 2, 0), {"up"}),
        (Vec3(0, 0, 0), set()),
        (Vec3(3, 1, -4), {"east", "up", "north"}),
        (Vec3(float("nan"), 0, 0), set()),
    ],
)
def test_vec3_compass_properties(vector, names):
    compass = ["west", "east", "north", "south", "down", "up"]
    assert {name for name in compass if getattr(vector, name)} == names


def test_direction_all_lists_the_six_in_order():
    assert Direction.all() == Direction.values()
    assert Direction.all() == [
        (0, 0, 1),
        (-1, 0, 0),
        (0, 0, -1),
        (1, 0, 0),
        (0, 1, 0),
        (0, -1, 0),
    ]
    # a new list each time
    Direction.cardinals().clear()
    assert len(Direction.cardinals()) == 4


def test_direction_all_reads_only_the_class_itself():
    class Bare(Direction):
        pass

    class Three(Direction):
        A = Vec3(5, 5, 5)
        B = Vec3(1, 0, 0)
        C = Vec3(0, 0, 9)

    assert Bare.all() == []
    assert Bare.cardinals() == []
    assert Three.all() == [Three.A, Three.B, Three.C]
    assert Three.cardinals() == [Three.A]


def test_direction_name():
    names = [Direction.name(direction) for direction in Direction.values()]
    assert names == ["south", "west", "north", "east", "up", "down"]
    # anything equal to a direction will do
    assert Direction.name((0, 0, -1)) == "north"  # type: ignore
    assert Direction.name(Vec3(1.0, 0, 0)) == "east"
    # the message is list.index's own, which differs between Python versions
    with pytest.raises(ValueError, match="not in list"):
        Direction.name(Vec3(1, 1, 0))


def test_direction_facing_returns_the_constants():
    here = Vec3(0, 64, 0)
    assert Direction.facing(here, Vec3(9, 70, 2)) is Direction.EAST
    assert Direction.facing(here, Vec3(-1, 64, -1)) is Direction.NORTH
    assert Direction.facing(here, Vec3(1, 64, 1)) is Direction.SOUTH
    assert Direction.facing(here, Vec3(-9, 64, 2)) is Direction.WEST
