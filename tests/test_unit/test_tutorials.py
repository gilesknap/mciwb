"""
Run the scripts of the tutorials (docs/tutorials/scripts) against the mock
world with ``mciwb run``. tests/test_system/test_tutorials.py runs them
against a real server
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from mciwb.__main__ import cli
from mciwb.blockgrid import grab_blocks
from mciwb.imports import Item, Vec3, Volume
from tests.mockclient import MockClient
from tests.test_unit.test_monitor import wait_until
from tests.tutorial_checks import (
    SCRIPTS,
    TUTORIALS,
    Check,
    LiveScript,
    edit_script,
    move_script,
)

SITE = Vec3(20, 1, 20)
# the mock server that mciwb run connects to
SERVER = ["--server", "localhost", "--port", "20400"]


@pytest.mark.parametrize("name, size, check", TUTORIALS, ids=[t[0] for t in TUTORIALS])
def test_tutorial(
    name: str,
    size: Vec3,
    check: Check,
    mock_client: MockClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    # a mock server for mciwb run, with no world folder
    monkeypatch.setattr("mciwb.iwb.Client", MockClient)
    monkeypatch.setattr("mciwb.iwb.default_server_folder", tmp_path / "no-server")
    monkeypatch.chdir(tmp_path)
    # flat ground under the site, with something on it for the script to clear
    mock_client.fill(Vec3(0, -3, 0), Vec3(60, 0, 60), Item.GRASS_BLOCK)
    mock_client.fill(SITE, SITE + Vec3(3, 3, 3), Item.STONE)
    script = move_script(SCRIPTS / name, SITE, tmp_path / name)

    result = CliRunner().invoke(
        cli, ["run", str(script), "--server", "localhost", "--port", "20400"]
    )

    assert result.exit_code == 0, (result.output, result.exception)
    volume = Volume.from_corners(SITE - 1, SITE + size)
    check(SITE, result.output, grab_blocks(mock_client, volume), tmp_path)  # type: ignore


# the "Python integration" tutorials: their scripts run until they are stopped


@pytest.fixture()
def mock_server(
    mock_client: MockClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> MockClient:
    """A mock server for mciwb run, with no world folder"""
    monkeypatch.setattr("mciwb.iwb.Client", MockClient)
    monkeypatch.setattr("mciwb.iwb.default_server_folder", tmp_path / "no-server")
    return mock_client


def test_snowballs(mock_server: MockClient):
    snowball = (
        "Snowball has the following entity data: {Air: 300s, Item: {count: 1, "
        'id: "minecraft:snowball"}, Motion: [0.0d, -0.5d, 0.0d], '
        "Pos: [5.5d, 3.25d, -7.5d], UUID: [I; 1, -2, 3, 4]}"
    )
    with LiveScript(SCRIPTS / "snowballs.py", *SERVER, monitor="snowballs") as live:
        # a snowball in flight for the next 3 polls, then none
        mock_server.garble("type=snowball", snowball, times=3)
        assert wait_until(lambda: "summon" in str(mock_server.commands))
        out = live.stop()

    # one explosion, where the snowball was last seen
    booms = [c for c in mock_server.commands if c.startswith("summon")]
    assert booms == ['summon minecraft:tnt 5.5 3.25 -7.5 {"fuse": 0}']
    assert "boom at (5, 3, -8)" in out
    assert "No more explosions" not in out


def test_two_snowballs(mock_server: MockClient):
    """Snowballs are told apart by their UUIDs, and each one explodes"""
    one = "Snowball has the following entity data: {Pos: [1.5d, 2.0d, 3.5d], "
    two = "Snowball has the following entity data: {Pos: [-4.0d, 70.25d, 6.0d], "
    one, two = one + "UUID: [I; 1, 1, 1, 1]}", two + "UUID: [I; 2, 2, 2, 2]}"
    with LiveScript(SCRIPTS / "snowballs.py", *SERVER, monitor="snowballs") as live:
        mock_server.garble("type=snowball", one + two)
        # the first lands while the second flies on
        mock_server.garble("type=snowball", two, times=2)
        assert wait_until(lambda: str(mock_server.commands).count("summon") == 2)
        live.stop()

    booms = [c for c in mock_server.commands if c.startswith("summon")]
    assert booms == [
        'summon minecraft:tnt 1.5 2.0 3.5 {"fuse": 0}',
        'summon minecraft:tnt -4.0 70.25 6.0 {"fuse": 0}',
    ]


def test_lever(mock_server: MockClient, tmp_path: Path):
    mock_server.fill(SITE, SITE + Vec3(3, 3, 3), Item.STONE)
    script = move_script(SCRIPTS / "lever.py", SITE, tmp_path / "lever.py")
    lever = SITE + Vec3(3, 1, 7)

    def ring(y: int) -> Item:
        return mock_server.getblock(SITE + Vec3(1, y, 1))

    with LiveScript(script, *SERVER, monitor="tower") as live:
        assert mock_server.getblock(lever) == Item.LEVER
        assert mock_server.getblock(lever + Vec3(0, -1, 0)) == Item.STONE_BRICKS
        assert ring(0) == Item.AIR

        # each flick of the lever, on or off, adds a ring of concrete
        mock_server.setblock(lever, "minecraft:lever[face=floor,powered=true]")
        assert wait_until(lambda: ring(0) != Item.AIR)
        assert ring(1) == Item.AIR
        mock_server.setblock(lever, "minecraft:lever[face=floor,powered=false]")
        assert wait_until(lambda: ring(1) != Item.AIR)
        out = live.stop()

    assert ring(0).name.endswith("_CONCRETE") and ring(1).name.endswith("_CONCRETE")
    # the rings are hollow squares, 5 blocks across
    assert mock_server.getblock(SITE + Vec3(5, 0, 5)) == ring(0)
    assert mock_server.getblock(SITE + Vec3(3, 0, 3)) == Item.AIR
    assert f"lever on: ring 1 is {ring(0)}" in out
    assert f"lever off: ring 2 is {ring(1)}" in out
    assert "The tower has 2 rings." in out
    # the script takes its lever away when it stops
    assert mock_server.getblock(lever) == Item.AIR


def test_bridge(mock_server: MockClient, tmp_path: Path):
    # the mock world's only entity is 'georgeTest', in the block at 0, -60, 0
    script = edit_script(
        SCRIPTS / "bridge.py",
        tmp_path / "bridge.py",
        'PLAYER = "YOUR_NAME"',
        'PLAYER = "georgeTest"',
    )
    below = Vec3(0, -61, 0)

    def glass() -> list[str]:
        return [c for c in mock_server.block_commands if c.endswith("glass")]

    with LiveScript(script, *SERVER, monitor="bridge") as live:
        assert wait_until(lambda: len(glass()) > 3)
        # glass is only laid in air, so once, however often the script tries
        assert set(glass()) == {"setblock 0 -61 0 minecraft:glass"}
        assert mock_server.getblock(below) == Item.GLASS
        out = live.stop()

    assert "A bridge follows georgeTest" in out
    # the script takes away the one block of its bridge when it stops
    assert mock_server.getblock(below) == Item.AIR
    assert "The bridge has gone." in out
