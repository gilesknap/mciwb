from time import monotonic, sleep

import pytest

from mciwb.imports import Direction, Item, Switch, Vec3
from tests.mockclient import MockClient


@pytest.fixture(autouse=True)
def no_switches(mock_client: MockClient):
    yield
    for switch in list(Switch.switches):
        switch.remove()


def test_switch(mock_client: MockClient):
    pos = Vec3(1, 0, 1)
    changes = []
    switch = Switch(pos, Item.LEVER, lambda s: changes.append(s.powered))

    assert mock_client.getblock(pos) == Item.LEVER
    assert not switch.check_state(switch.on)
    assert switch.check_state(switch.off)

    # flick the lever and wait for the monitor thread to notice
    mock_client.setblock(pos, "minecraft:lever[face=floor,powered=true]")
    deadline = monotonic() + 5
    while not changes and monotonic() < deadline:
        sleep(0.01)
    assert changes == [True]

    Switch.remove_named(switch.name)
    assert switch not in Switch.switches
    assert mock_client.getblock(pos) == Item.AIR


def test_default_orientation(mock_client: MockClient):
    """A lever or button sits on the floor facing north, as it always has"""
    pos = Vec3(1, 0, 1)
    Switch(pos, Item.LEVER, lambda s: None)
    assert mock_client.state_at(pos) == "minecraft:lever[face=floor, facing=north]"


def test_orientation(mock_client: MockClient):
    """gilesknap/mciwb#207: face and facing orient the block"""
    button, hook, plate = Vec3(1, 0, 1), Vec3(2, 0, 1), Vec3(3, 0, 1)
    Switch(
        button, Item.STONE_BUTTON, lambda s: None, face="wall", facing=Direction.EAST
    )
    Switch(hook, Item.TRIPWIRE_HOOK, lambda s: None, facing=Direction.SOUTH)
    # a pressure plate has no orientation: the arguments are ignored
    Switch(plate, Item.STONE_PRESSURE_PLATE, lambda s: None, facing=Direction.WEST)

    state = mock_client.state_at
    assert state(button) == "minecraft:stone_button[face=wall, facing=east]"
    assert state(hook) == "minecraft:tripwire_hook[facing=south]"
    assert state(plate) == "minecraft:stone_pressure_plate"


def test_unsupported_switch(mock_client: MockClient):
    with pytest.raises(ValueError):
        Switch(Vec3(0, 0, 0), Item.STONE, lambda s: None)


def test_stop(mock_client: MockClient):
    switch = Switch(Vec3(0, 0, 0), Item.STONE_BUTTON, lambda s: None)
    Switch.stop()
    assert not switch.monitor._polling
