from collections.abc import Iterator

import pytest

from mciwb.imports import Item, Vec3
from mciwb.threads import Client, get_client, set_client
from tests.mockclient import MockClient


@pytest.fixture(autouse=True)
def system_client(minecraft_client: Client):
    """
    Every system test talks to the real test server: attach its client to the
    test thread, in case a unit test left a MockClient there
    """
    set_client(minecraft_client)
    yield
    assert not isinstance(get_client(), MockClient)


# the north west corner of what the tutorials and the demos build: a patch
# of the flat world that no other test uses (x -46..-6, z 6..46), inside the
# chunks that the test server keeps loaded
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
