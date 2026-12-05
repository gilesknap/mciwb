"""Tests for mciwb.entity: Iwb.entities and the replies it reads"""

import pytest

from mciwb.entity import Entity, entities
from mciwb.imports import Vec3
from tests.mockclient import MockClient

# replies of a Minecraft 26.3 server to
# 'execute as <selector> run data get entity @s': one description for each
# entity, with nothing between them (shortened: a real one has more fields)
SNOWBALL = (
    "Snowball has the following entity data: {Air: 300s, Item: {count: 1, "
    'id: "minecraft:snowball"}, Motion: [0.0d, -0.5d, 0.0d], '
    "Pos: [5.5d, 3.25d, -7.5d], UUID: [I; 1, -2, 3, 4], fall_distance: 0.0d}"
)
STAND = (
    "Armor Stand has the following entity data: {CustomNameVisible: 0b, "
    "Pos: [-4.0d, 70.0d, 1.0E-5d], Rotation: [0.0f, 0.0f], "
    "UUID: [I; -1836504081, 1234, -5, 2147483647], fall_distance: 0.0d}"
)


def test_no_entities(mock_client: MockClient):
    assert entities("@e[type=snowball]") == []
    command = "execute as @e[type=snowball] run data get entity @s"
    assert mock_client.commands == [command]


def test_one_entity(mock_client: MockClient):
    mock_client.garble("type=snowball", SNOWBALL)

    (snowball,) = entities("@e[type=snowball]")

    assert snowball == Entity(
        "Snowball", "00000001-ffff-fffe-0000-000300000004", Vec3(5.5, 3.25, -7.5)
    )
    assert snowball.pos.with_ints() == Vec3(5, 3, -8)


def test_several_entities(mock_client: MockClient):
    """One reply describes every entity, with no separator"""
    mock_client.garble("@e", SNOWBALL + STAND + SNOWBALL)

    found = entities("@e[distance=..10]")

    assert [e.name for e in found] == ["Snowball", "Armor Stand", "Snowball"]
    assert found[1].uuid == "92892bef-0000-04d2-ffff-fffb7fffffff"
    assert found[1].pos == Vec3(-4.0, 70.0, 1.0e-5)


def test_error_reply(mock_client: MockClient):
    """A selector that the server rejects is an error, not an empty list"""
    error = "Unknown entity type: minecraft:snowbal...ype=snowbal<--[HERE]"
    mock_client.garble("snowbal", error)

    with pytest.raises(ValueError, match="Unknown entity type"):
        entities("@e[type=snowbal]")


def test_passenger_is_not_the_entity(mock_client: MockClient):
    """The data of a rider is nested in its vehicle's, and comes first"""
    chicken = (
        "Chicken has the following entity data: {Air: 300s, "
        'CustomName: "Pos: [8.0d, 8.0d, 8.0d] UUID: [I; 8, 8, 8, 8]", Passengers: '
        '[{Pos: [9.0d, 9.0d, 9.0d], UUID: [I; 9, 9, 9, 9], id: "minecraft:zombie", '
        'CustomName: "a } [ \' name"}], Pos: [1.5d, 64.0d, 2.5d], '
        "UUID: [I; 1, 1, 1, 1], fall_distance: 0.0d}"
    )
    mock_client.garble("@e", chicken + SNOWBALL)

    found = entities("@e[distance=..10]")

    assert found[0] == Entity(
        "Chicken", "00000001-0000-0001-0000-000100000001", Vec3(1.5, 64.0, 2.5)
    )
    assert found[1].name == "Snowball"


def test_player_in_a_vehicle(mock_client: MockClient):
    """A player's RootVehicle has the vehicle's UUID, before the player's"""
    player = (
        "Steve has the following entity data: {Pos: [1.5d, 64.0d, 2.5d], "
        "RootVehicle: {Attach: [I; 7, 7, 7, 7], Entity: {Pos: [1.5d, 63.5d, 2.5d], "
        'UUID: [I; 7, 7, 7, 7], id: "minecraft:oak_boat"}}, '
        "UUID: [I; 2, 2, 2, 2], foodLevel: 20}"
    )
    mock_client.garble("@a", player)

    assert entities("@a") == [
        Entity("Steve", "00000002-0000-0002-0000-000200000002", Vec3(1.5, 64.0, 2.5))
    ]
