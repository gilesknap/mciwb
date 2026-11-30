"""
Tutorial 4: a lever that runs Python. Each flick adds a ring to a tower.

Run it with::

    mciwb run lever.py

then flick the lever in the game. Ctrl-C stops it.
"""

import random
from time import sleep

from mciwb.imports import (
    Direction,
    Item,
    Switch,
    Vec3,
    Volume,
    get_client,
    get_world,
    polygon,
)

# the north west corner of the site, one block above the ground
ORIGIN = Vec3(632, 73, -1658)
COLOURS = [
    Item.RED_CONCRETE,
    Item.ORANGE_CONCRETE,
    Item.YELLOW_CONCRETE,
    Item.LIME_CONCRETE,
    Item.LIGHT_BLUE_CONCRETE,
    Item.PURPLE_CONCRETE,
]

world = get_world()

# -- site --
# clear the site: 7 blocks east, 9 south and 30 up from ORIGIN
site = Volume.from_corners(ORIGIN, ORIGIN + Vec3(6, 29, 8))
site.fill(get_client(), Item.AIR)
# the middle of the tower's bottom ring, and a block for the lever to sit on
base = ORIGIN + Vec3(3, 0, 3)
stand = ORIGIN + Vec3(3, 0, 7)
world.set_block(stand, Item.STONE_BRICKS)

# -- callback --
# the colour of each ring so far, bottom first
tower: list[Item] = []


def add_ring(switch: Switch) -> None:
    """Called when the lever is flicked, on or off: add a ring to the tower"""
    colour = random.choice(COLOURS)
    centre = base + Direction.UP * len(tower)
    # this runs in the switch's own thread, so ask for that thread's client
    polygon(get_client(), centre, height=1, diameter=5, sides=4, item=colour)
    tower.append(colour)
    state = "on" if switch.powered else "off"
    print(f"lever {state}: ring {len(tower)} is {colour}")


# -- run --
# place the lever, and watch it in a background thread
lever = Switch(stand + Direction.UP, Item.LEVER, add_ring, name="tower")
print("Flick the lever. Ctrl-C stops it.")
try:
    # the script must stay alive for as long as the lever is to work
    while lever.monitor.poll_thread:
        sleep(1)
except KeyboardInterrupt:
    pass
# with no Python behind it the lever does nothing, so take it away
lever.remove()
print(f"The tower has {len(tower)} rings.")
