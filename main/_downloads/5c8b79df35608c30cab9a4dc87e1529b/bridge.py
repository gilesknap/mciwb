"""
Tutorial 5: a glass bridge that follows a player, and melts behind them.

Put your player name in PLAYER, then run it with::

    mciwb run bridge.py

and walk off a cliff. Ctrl-C stops it.
"""

from collections import deque
from time import sleep

from mciwb.imports import (
    Direction,
    Item,
    Monitor,
    Player,
    SetblockMode,
    Vec3,
    get_client,
)

# the player to follow, who must be in the game
PLAYER = "YOUR_NAME"
# how many blocks of the bridge to keep
LENGTH = 8

# -- follow --
player = Player(PLAYER)
# the blocks of the bridge, oldest first
bridge: deque[Vec3] = deque()


def lay_bridge() -> None:
    """Put glass under the player's feet, and take the oldest glass away"""
    client = get_client()
    below = player.pos + Direction.DOWN
    # keep mode only replaces air, so the ground is left alone
    reply = client.setblock(below, Item.GLASS, mode=SetblockMode.KEEP)
    if "Changed the block" in reply:
        bridge.append(below)
        if len(bridge) > LENGTH:
            client.setblock(bridge.popleft(), Item.AIR)


# -- run --
monitor = Monitor(lay_bridge, name="bridge", poll_rate=0.1)
print(f"A bridge follows {PLAYER}. Ctrl-C stops it.")
try:
    # the script must stay alive for as long as the monitor is to run
    while monitor.poll_thread:
        sleep(1)
except KeyboardInterrupt:
    pass
# stop laying glass, then take away what is left of the bridge
Monitor.stop_all()
for block in bridge:
    get_client().setblock(block, Item.AIR)
print("The bridge has gone.")
