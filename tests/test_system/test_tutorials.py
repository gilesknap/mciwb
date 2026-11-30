"""
Run the scripts of the tutorials (docs/tutorials/scripts) against the test
server with ``mciwb run``, as a reader of the tutorials would.

No player is in the game, so the tests of the "Python integration"
tutorials do what a player would with commands: they summon a snowball,
flick a lever with setblock, and move an armour stand that stands in for
the player.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from mciwb.blockgrid import grab_blocks
from mciwb.imports import Direction, Item, Player, Vec3, Volume
from mciwb.player import PlayerNotInWorldError
from mciwb.threads import Client
from tests.test_system.helpers import SERVER, is_block, run_script, wait_until
from tests.tutorial_checks import (
    SCRIPTS,
    TUTORIALS,
    Check,
    LiveScript,
    edit_script,
    move_script,
)

# the north west corner of the builds: a patch of the flat world that no
# other test uses (x -46..-6, z 6..46), inside the chunks that the test
# server keeps loaded
SITE = Vec3(-40, -60, 12)
# the patch that the tests clear: the largest build is 13 x 13 x 22
LOW, HIGH = SITE + Vec3(-2, 0, -2), SITE + Vec3(14, 20, 24)


@pytest.fixture()
def site(minecraft_client: Client) -> Iterator[Vec3]:
    """
    A clear site in the flat world: grass at y -61 with nothing above it, on
    the world's two layers of dirt (an explosion can reach them)
    """

    def clear():
        ground = SITE.y - 1
        minecraft_client.fill(
            Vec3(LOW.x, ground - 2, LOW.z), Vec3(HIGH.x, ground - 1, HIGH.z), Item.DIRT
        )
        minecraft_client.fill(
            Vec3(LOW.x, ground, LOW.z), Vec3(HIGH.x, ground, HIGH.z), Item.GRASS_BLOCK
        )
        minecraft_client.fill(LOW, HIGH, Item.AIR)

    clear()
    yield SITE
    clear()


@pytest.mark.parametrize("name, size, check", TUTORIALS, ids=[t[0] for t in TUTORIALS])
def test_tutorial(
    name: str,
    size: Vec3,
    check: Check,
    site: Vec3,
    minecraft_client: Client,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.chdir(tmp_path)
    script = move_script(SCRIPTS / name, site, tmp_path / name)

    out = run_script(script)

    # the site, the ground under it, and a block beyond it on every side
    volume = Volume.from_corners(site - 1, site + size)
    check(site, out, grab_blocks(minecraft_client, volume), tmp_path)


# the "Python integration" tutorials: their scripts run until they are
# stopped, so each runs in a background thread while the test plays the game


def test_snowballs(site: Vec3, minecraft_client: Client):
    # the middle of the cleared patch: the crater stays well inside it
    centre = site + Vec3(6, 0, 11)
    ground = centre + Direction.DOWN
    assert is_block(ground, Item.GRASS_BLOCK)

    with LiveScript(SCRIPTS / "snowballs.py", *SERVER, monitor="snowballs") as live:
        # a snowball with nobody to throw it: it falls 8 blocks in about a
        # second, and the script looks for snowballs 10 times a second
        reply = minecraft_client.summon("snowball", centre + Vec3(0.5, 8, 0.5))
        assert "Summoned" in reply

        def crater() -> bool:
            # the test server keeps ticking with no players online. In case
            # one ever pauses, move the game on a tick: the snowball only
            # falls, and the TNT only explodes, when the game ticks
            minecraft_client.run_raw("tick sprint 1")
            return is_block(ground, Item.AIR)

        # the explosion where it lands breaks the ground under it
        assert wait_until(crater, timeout=30)
        out = live.stop()

    assert "boom at" in out


def test_lever(site: Vec3, minecraft_client: Client, tmp_path: Path):
    script = move_script(SCRIPTS / "lever.py", site, tmp_path / "lever.py")
    lever = site + Vec3(3, 1, 7)
    # a corner of the tower's first and second rings
    rings = [site + Vec3(1, 0, 1), site + Vec3(1, 1, 1)]

    def flick(powered: str) -> None:
        state = f"[face=floor,facing=north,powered={powered}]"
        reply = minecraft_client.setblock(lever, f"minecraft:lever{state}")
        assert "Changed the block" in reply

    with LiveScript(script, *SERVER, monitor="tower") as live:
        assert is_block(lever, "minecraft:lever[powered=false]")
        assert is_block(lever + Direction.DOWN, Item.STONE_BRICKS)
        assert is_block(rings[0], Item.AIR)

        # each flick of the lever, on or off, adds a ring
        flick("true")
        assert wait_until(lambda: not is_block(rings[0], Item.AIR), timeout=30)
        assert is_block(rings[1], Item.AIR)
        flick("false")
        assert wait_until(lambda: not is_block(rings[1], Item.AIR), timeout=30)
        out = live.stop()

    assert "lever on: ring 1 is minecraft:" in out
    assert "lever off: ring 2 is minecraft:" in out
    assert "The tower has 2 rings." in out
    # the rings are hollow, and the script took its lever away
    assert is_block(site + Vec3(3, 0, 3), Item.AIR)
    assert is_block(lever, Item.AIR)


def test_bridge(site: Vec3, minecraft_client: Client, tmp_path: Path):
    name = "bridgeTest"
    script = edit_script(
        SCRIPTS / "bridge.py",
        tmp_path / "bridge.py",
        'PLAYER = "YOUR_NAME"',
        f'PLAYER = "{name}"',
    )
    stand = f"@e[name={name}]"
    # the blocks that the "player" stands in, one after another: a line going
    # east, 6 blocks above the ground
    steps = [site + Vec3(2 + i, 6, 2) for i in range(11)]

    def under(step: Vec3, block: Item) -> bool:
        return is_block(step + Direction.DOWN, block)

    def player_found() -> bool:
        try:
            return Player(name).pos == steps[0]
        except PlayerNotInWorldError:
            return False

    minecraft_client.kill(stand)
    try:
        # an armour stand stands in for the player, as in the other system
        # tests. With no gravity it stays in the air, like a flying player
        minecraft_client.summon(
            "armor_stand",
            steps[0] + Vec3(0.5, 0, 0.5),
            {"CustomName": name, "NoGravity": True},
        )
        assert wait_until(player_found, timeout=30)

        with LiveScript(script, *SERVER, monitor="bridge") as live:
            for step in steps:
                x, y, z = step + Vec3(0.5, 0, 0.5)
                minecraft_client.run(f"tp {stand} {x} {y} {z}")
                # glass appears under the player's feet
                assert wait_until(lambda s=step: under(s, Item.GLASS), timeout=30)
            # the bridge is 8 blocks long: the first 3 of the 11 have gone
            assert wait_until(lambda: under(steps[2], Item.AIR))
            assert under(steps[0], Item.AIR) and under(steps[1], Item.AIR)
            assert under(steps[3], Item.GLASS)
            out = live.stop()

        assert f"A bridge follows {name}" in out
        assert "The bridge has gone." in out
        assert all(under(step, Item.AIR) for step in steps)
    finally:
        minecraft_client.kill(stand)
