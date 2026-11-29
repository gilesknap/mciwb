"""
Run the scripts of the Claude Code skill in .claude/skills/minecraft-build
against the test server, as an agent following the skill would
"""

from pathlib import Path

import pytest

from mciwb.blockgrid import grab_blocks
from mciwb.imports import Item, Vec3, Volume
from mciwb.threads import Client
from tests.test_system.helpers import run_script
from tests.tutorial_checks import move_script

SCRIPTS = Path(__file__).parents[2] / ".claude" / "skills" / "minecraft-build"
SCRIPTS = SCRIPTS / "scripts"
# a clear patch of the flat world, inside the chunks the test server keeps
# loaded and away from the other tests
SITE = Vec3(33, -60, -32)


def test_survey_then_build(
    minecraft_client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    client = minecraft_client
    # the flat world: grass at y -61 with nothing above it
    client.fill(SITE + Vec3(-13, -1, -13), SITE + Vec3(13, -1, 13), Item.GRASS_BLOCK)
    client.fill(SITE + Vec3(-13, 0, -13), SITE + Vec3(13, 20, 13), Item.AIR)
    monkeypatch.chdir(tmp_path)

    # survey over RCON (the test server's world is not where Iwb looks), with
    # a Y range
    monkeypatch.setenv("SURVEY", f"{SITE.x} {SITE.z} 6 -64 -45")
    out = run_script(SCRIPTS / "survey.py")

    assert "min -61, median -61, max -61" in out
    assert "ground blocks: minecraft:grass_block 169" in out
    assert (tmp_path / "survey.png").is_file()

    # and without: it finds the ground from the heightmap, and reads only
    # the blocks near it
    monkeypatch.setenv("SURVEY", f"{SITE.x} {SITE.z} 6")
    out = run_script(SCRIPTS / "survey.py")

    assert "(y -61..-61), reading y -64..-55" in out
    assert "min -61, median -61, max -61" in out

    # build the template's hut on the surveyed ground
    script = move_script(SCRIPTS / "build_template.py", SITE, tmp_path / "hut.py")
    out = run_script(script)

    assert (tmp_path / "hut.png").is_file()
    # the template checked the roof's stairs: they face up the slopes
    assert "facing=south" in out
    door = SITE + Vec3(4, 1, 6)
    grid = grab_blocks(client, Volume.from_corners(SITE, door + Vec3(0, 1, 0)))
    assert grid[SITE] == "minecraft:cobblestone"
    assert grid[door] == "minecraft:oak_door"
    assert grid[door + Vec3(0, 1, 0)] == "minecraft:oak_door"
