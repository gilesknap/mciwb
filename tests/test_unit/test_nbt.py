"""Tests for mciwb.nbt.parse_nbt"""

from mciwb.nbt import parse_nbt


def test_parse_nbt_numbers():
    text = "{a: -5, b: -1b, c: 1.5, d: -0.25, e: [I; -3, 4], f: -2.5d, g: 7s, h: 2f}"
    assert parse_nbt(text) == {
        "a": -5,
        "b": -1,
        "c": 1.5,
        "d": -0.25,
        "e": [-3, 4],
        "f": -2.5,
        "g": 7,
        "h": 2.0,
    }


def test_parse_nbt_booleans():
    nbt = parse_nbt("{on: true, off: false, name: untrue}")

    assert nbt == {"on": True, "off": False, "name": "untrue"}
    assert isinstance(nbt, dict) and nbt["on"] is True and nbt["off"] is False


def test_parse_nbt_entity():
    """
    An entity's data on Minecraft 26.3 (shortened): since 1.21.5 some of its
    names have an underscore, such as fall_distance
    """
    text = (
        "Snowball has the following entity data: {Air: 300s, Item: {count: 1, "
        'id: "minecraft:snowball"}, Motion: [0.0d, -0.5d, 0.0d], OnGround: 0b, '
        "Pos: [5.5d, 3.25d, -7.5d], UUID: [I; 1, -2, 3, 4], fall_distance: 0.0d}"
    )
    assert parse_nbt(text) == {
        "Air": 300,
        "Item": {"count": 1, "id": "minecraft:snowball"},
        "Motion": [0.0, -0.5, 0.0],
        "OnGround": 0,
        "Pos": [5.5, 3.25, -7.5],
        "UUID": [1, -2, 3, 4],
        "fall_distance": 0.0,
    }
