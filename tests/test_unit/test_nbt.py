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
