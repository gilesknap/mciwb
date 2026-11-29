"""
Run the scripts of the two tutorials (docs/tutorials/scripts) against the
test server with ``mciwb run``, as a reader of the tutorials would
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from mciwb.blockgrid import grab_blocks
from mciwb.imports import Item, Vec3, Volume
from mciwb.threads import Client
from tests.test_system.helpers import run_script
from tests.tutorial_checks import SCRIPTS, TUTORIALS, Check, move_script

# the north west corner of the builds: a patch of the flat world that no
# other test uses (x -46..-6, z 6..46), inside the chunks that the test
# server keeps loaded
SITE = Vec3(-40, -60, 12)
# the patch that the tests clear: the largest build is 13 x 13 x 22
LOW, HIGH = SITE + Vec3(-2, 0, -2), SITE + Vec3(14, 20, 24)


@pytest.fixture()
def site(minecraft_client: Client) -> Iterator[Vec3]:
    """A clear site in the flat world: grass at y -61 with nothing above it"""

    def clear():
        ground = SITE.y - 1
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
