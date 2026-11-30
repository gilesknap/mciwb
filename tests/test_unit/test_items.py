"""Unit tests for Item, Direction and the names that mciwb exports."""

import pytest
from mcipc.rcon.enumerations import Item as McipcItem

from mciwb.imports import Direction, Item
from mciwb.wall import Wall


def test_modern_items():
    # Item covers blocks added after mcipc's enum (Minecraft 1.16)
    assert Item("deepslate") is Item.DEEPSLATE
    assert Item.PALE_OAK_LOG == "minecraft:pale_oak_log"
    assert str(Item.CHERRY_PLANKS) == "minecraft:cherry_planks"


@pytest.mark.parametrize(
    "name",
    ["deepslate", "cherry_planks", "mangrove_log", "pale_oak_log", "resin_block"],
)
def test_modern_blocks(name: str):
    assert Item(name) == f"minecraft:{name}"
    assert Item(f"minecraft:{name}") is Item(name)


def test_mcipc_compatibility():
    # members are interchangeable with mcipc's enum and plain strings
    assert Item.STONE == McipcItem.STONE
    assert hash(Item.STONE) == hash(McipcItem.STONE)  # usable as dict keys
    assert Item.STONE == "minecraft:stone"
    assert str(Item.STONE) == "minecraft:stone"


def test_unknown_item():
    with pytest.raises(ValueError):
        Item("not_a_real_block")


def test_wall_rotation():
    # Direction.cardinals became a method (classmethod properties were removed
    # in Python 3.13)
    wall = Wall(profile=[Item.STONE])
    assert wall._rot_left(Direction.NORTH) == Direction.WEST
    assert wall._rot_right(Direction.NORTH) == Direction.EAST
    assert wall._rot_right(Direction.EAST) == Direction.SOUTH


def test_public_api():
    """the API reference docs are generated from these __all__ lists"""
    import mciwb
    import mciwb.imports

    for module in (mciwb, mciwb.imports):
        assert all(hasattr(module, name) for name in module.__all__)
    assert {"Iwb", "Player", "Wall", "Monitor", "Switch"} <= set(mciwb.__all__)
    assert {"Vec3", "Item", "Direction", "polygon"} <= set(mciwb.imports.__all__)
