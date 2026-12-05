"""
Run the core of each behaviour demo in mciwb.demo once against the test
server, and check what it does in the world (gilesknap/mciwb#207).

No player is in the game, so the tests do what a player would with
commands, as tests/test_system/test_tutorials.py does: they summon the
snowball and the arrow, flick the levers with setblock, and use the armour
stand of the mciwb_world fixture as the player.
"""

from pathlib import Path

from mciwb.demo import arrows, bat, follow, gate, gateway
from mciwb.imports import Direction, Item, Iwb, Switch, Vec3
from mciwb.threads import Client
from tests.test_system.helpers import SERVER, is_block, wait_until
from tests.tutorial_checks import LiveScript


def flick(client: Client, lever: Vec3) -> None:
    """Turn on a lever that a demo placed, as a player would"""
    assert is_block(lever, "minecraft:lever[powered=false]")
    on = "minecraft:lever[face=floor,facing=north,powered=true]"
    assert "Changed the block" in client.setblock(lever, on)


def test_snowball(site: Vec3, minecraft_client: Client):
    """The snowball demo, run as ``mciwb run mciwb.demo.snowball:main``"""
    # the middle of the cleared patch: the crater stays well inside it
    centre = site + Vec3(6, 0, 11)
    ground = centre + Direction.DOWN
    assert is_block(ground, Item.GRASS_BLOCK)

    demo = Path("mciwb.demo.snowball:main")
    with LiveScript(demo, *SERVER, monitor="exploding_snowballs") as live:
        # a snowball with nobody to throw it: it falls 12 blocks in about a
        # second and a half, and the demo looks for one 10 times a second
        reply = minecraft_client.summon("snowball", centre + Vec3(0.5, 12, 0.5))
        assert "Summoned" in reply
        # TNT appears where it lands, and breaks the ground 4 seconds later
        assert wait_until(lambda: is_block(ground, Item.AIR), timeout=30)
        live.stop()


def test_arrows(site: Vec3, minecraft_client: Client):
    centre = site + Vec3(6, 0, 11)
    ground = centre + Direction.DOWN
    assert is_block(ground, Item.GRASS_BLOCK)

    arrows.enable_explosions()
    # an arrow with nobody to shoot it falls, and sticks in the ground
    reply = minecraft_client.summon("arrow", centre + Vec3(0.5, 8, 0.5))
    assert "Summoned" in reply
    # TNT appears where it sticks, and breaks the ground 4 seconds later
    assert wait_until(lambda: is_block(ground, Item.AIR), timeout=30)


def test_bat(site: Vec3, mciwb_world: Iwb, minecraft_client: Client):
    # where the demo keeps the bat: over the head of the player
    overhead = mciwb_world.player.pos_f + Direction.UP * 2.5

    def bat_overhead() -> bool:
        bats = mciwb_world.entities("@e[type=bat]")
        return any((b.pos - overhead).length < 1 for b in bats)

    minecraft_client.kill("@e[type=bat]")
    try:
        # a bat that stays where it is put, 40 blocks from the player
        reply = minecraft_client.summon("bat", site, {"NoAI": True})
        assert "Summoned" in reply
        assert wait_until(lambda: len(mciwb_world.entities("@e[type=bat]")) == 1)
        assert not bat_overhead()

        bat.enable_bat()
        assert wait_until(bat_overhead, timeout=30)
    finally:
        minecraft_client.kill("@e[type=bat]")


def test_follow(site: Vec3, mciwb_world: Iwb):
    centre = site + Vec3(6, 0, 11)
    # the pyramid is 5 blocks wide: its south west corner, and its top
    corner = centre + Direction.SOUTH * 2 + Direction.WEST * 2
    pyramid = follow.SpookyPyramid(centre, size=5)

    # what the demo's monitor calls: it draws the pyramid when the way to
    # the player changes
    pyramid.draw()

    facing = Direction.name(Direction.facing(centre, mciwb_world.player.pos))
    pumpkin = f"minecraft:carved_pumpkin[facing={facing}]"
    assert is_block(corner, pumpkin)
    assert is_block(centre + Direction.UP * 2, pumpkin)


def test_gate(site: Vec3, mciwb_world: Iwb, minecraft_client: Client):
    # the west end of the portcullis, which is 5 wide and 6 high
    position = site + Vec3(6, 0, 11)
    lever = position + Direction.SOUTH + Direction.WEST * 2

    gate.make_gate(position)
    try:
        # the gate's blocks are loaded from a file, with the gateway open
        assert is_block(position + Direction.WEST, Item.STONE)
        assert is_block(position, Item.AIR)

        # the lever closes the portcullis, from the top down
        flick(minecraft_client, lever)
        assert wait_until(lambda: is_block(position, Item.ACACIA_FENCE), timeout=30)
        top = position + Direction.EAST * 4 + Direction.UP * 5
        assert is_block(top, Item.ACACIA_FENCE)
    finally:
        gate.disable_gate()


def test_gateway(site: Vec3, minecraft_client: Client):
    # a block of the ground: the gateway stands on it, and the drawbridge
    # replaces the ground to the north
    position = site + Vec3(6, -1, 11)
    lever = position + Direction.SOUTH * 2 + Direction.WEST + Direction.UP
    bridge_end = position + Direction.NORTH * 5

    gateway.make_gate(position, length=6)
    try:
        # a stone gateway with its portcullis closed
        assert is_block(position + Direction.WEST + Direction.UP, Item.STONE)
        assert is_block(position + Direction.UP, Item.ACACIA_FENCE)
        assert is_block(bridge_end, Item.GRASS_BLOCK)

        # the lever opens the portcullis and lays the drawbridge
        flick(minecraft_client, lever)
        assert wait_until(lambda: is_block(bridge_end, Item.ACACIA_LOG), timeout=30)
        assert wait_until(lambda: is_block(position + Direction.UP, Item.AIR))
    finally:
        for switch in list(Switch.switches):
            switch.remove()
