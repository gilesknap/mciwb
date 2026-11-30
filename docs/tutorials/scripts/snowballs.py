"""
Tutorial 3: snowballs that explode where they land.

Run it with::

    mciwb run snowballs.py

then throw snowballs in the game. Ctrl-C stops it.
"""

import re
from time import sleep

from mciwb.imports import Item, Monitor, Vec3, get_client

# -- find --
# the two parts of the server's description of a snowball that matter here:
# where it is, and the id that tells it from every other snowball
POS = re.compile(r"Pos: \[(\S+)d, (\S+)d, (\S+)d\]")
UUID = re.compile(r"UUID: \[I;[^]]+\]")


def find_snowballs() -> dict[str, Vec3]:
    """The position of every snowball in flight, by the snowball's id"""
    reply = get_client().run("execute as @e[type=snowball] run data get entity @s")
    found = {}
    # the reply has one description for each snowball, and is empty with none
    for data in reply.split("has the following entity data")[1:]:
        pos, uuid = POS.search(data), UUID.search(data)
        if pos and uuid:
            found[uuid.group()] = Vec3(*map(float, pos.groups()))
    return found


# -- watch --
# where each snowball was, the last time that the monitor looked
flying: dict[str, Vec3] = {}


def watch_snowballs() -> None:
    """Explode the snowballs that have landed since the last call"""
    now = find_snowballs()
    for uuid, pos in flying.items():
        if uuid not in now:
            # a snowball vanishes when it lands: TNT with no fuse goes off
            # at once, at the last place that the snowball was seen
            get_client().summon(str(Item.TNT), pos, {"fuse": 0})
            print(f"boom at {tuple(pos.with_ints())}")
    flying.clear()
    flying.update(now)


# -- run --
# call watch_snowballs ten times a second, in a background thread
monitor = Monitor(watch_snowballs, name="snowballs", poll_rate=0.1)
print("Throw a snowball. Ctrl-C stops the explosions.")
try:
    # the script must stay alive for as long as the monitor is to run
    while monitor.poll_thread:
        sleep(1)
except KeyboardInterrupt:
    print("No more explosions.")
