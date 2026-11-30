"""
System tests for mciwb.commands: the commands that a long build relies on,
sent to the test server

The chunks used here are far from those of the other system tests, which
the server keeps forceloaded (MinecraftServer._settings).
"""

import re

import pytest

from mciwb import commands
from mciwb.threads import Client

# two chunks by two, at chunks (100, 100) to (101, 101)
BOX = (1600, 1600, 1631, 1631)
CHUNKS = {(100, 100), (100, 101), (101, 100), (101, 101)}
GLASS = "minecraft:glass"


def test_cmd_and_players_online(minecraft_client: Client):
    # the whole reply comes back, and it is the command's own
    reply = commands.cmd("time query gametime", r"\d+ tick")
    assert re.search(r"\d+ tick", reply), reply
    assert commands.cmd("seed", r"Seed: \[-?\d+\]").startswith("Seed: [")
    assert isinstance(commands.world_seed(), int)

    # nobody plays on the test server: the tests' armour stand is no player
    assert commands.players_online() == []

    # a command too long for RCON is refused, and the connection lives on
    with pytest.raises(ValueError, match="RCON takes"):
        commands.cmd("say " + "x" * commands.MAX_RCON_COMMAND)
    assert commands.gametime() is not None


def test_forceload_and_release(minecraft_client: Client):
    x1, z1, x2, z2 = BOX
    before = commands.forceloaded()
    assert not CHUNKS & before, "an earlier run left the test's chunks forceloaded"
    try:
        replies = commands.forceload(*BOX)
        assert len(replies) == 1 and "4 chunks" in replies[0], replies
        assert commands.forceloaded() == before | CHUNKS
        assert commands.unloaded([(x1, z1), (x2, z2)]) == []

        # the chunks have their blocks: a block set there is read back
        pos = (x1 + 8, 200, z1 + 8)
        assert "Changed the block" in commands.setblock(pos, GLASS)
        assert commands.is_block(pos, GLASS)
        assert commands.test(f"execute unless block {x2} 200 {z2} {GLASS}")
        assert "filled 1 block" in commands.fill(pos, pos, "minecraft:air")
        assert not commands.is_block(pos, GLASS)

        # the game's clock moves when asked to, with nobody online
        start = commands.gametime()
        assert start is not None
        commands.advance(40)
        assert (commands.gametime() or 0) >= start + 40
    finally:
        replies = commands.unforceload(*BOX)
    assert len(replies) == 1
    assert commands.forceloaded() == before


def test_forceloaded_while(minecraft_client: Client):
    x1, z1, _, _ = BOX
    before = commands.forceloaded()
    assert not CHUNKS & before
    one = (100, 100)
    try:
        commands.cmd(f"forceload add {x1} {z1}")
        # the chunk that was loaded before stays loaded afterwards
        with commands.forceloaded_while(CHUNKS):
            assert commands.forceloaded() == before | CHUNKS
            assert commands.unloaded([(cx * 16, cz * 16) for cx, cz in CHUNKS]) == []
        assert commands.forceloaded() == before | {one}
    finally:
        commands.unforceload(*BOX)
    assert commands.forceloaded() == before
