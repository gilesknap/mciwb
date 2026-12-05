"""
List the entities in the world: mobs, projectiles, items, players and so on.
"""

import re
from typing import NamedTuple
from uuid import UUID

from mciwb.geometry import Vec3
from mciwb.threads import get_client

# what the server says between an entity's name and its data
_DATA = " has the following entity data: "
_POS = re.compile(r"Pos: \[(\S+)d, (\S+)d, (\S+)d\]")
_UUID = re.compile(r"UUID: \[I; (-?\d+), (-?\d+), (-?\d+), (-?\d+)\]")


class Entity(NamedTuple):
    """
    One entity that :meth:`~mciwb.Iwb.entities` found, as it was at that
    moment. It is a tuple, so ``name, uuid, pos = entity`` works too.
    """

    #: The name that the server shows for the entity. That is its custom
    #: name if it has one, the name of a player, and otherwise the name of
    #: its type in the server's language, such as ``Snowball`` or ``Armor
    #: Stand``.
    name: str
    #: The entity's UUID, such as ``0e1f2a3b-0000-04d2-ffff-fffb7fffffff``,
    #: which no other entity has. A command takes it in place of a
    #: selector: ``world.cmd(f"kill {entity.uuid}")``.
    uuid: str
    #: The exact position of the entity, with fractional coordinates.
    pos: Vec3


def entities(selector: str) -> list[Entity]:
    """
    List the entities that match a selector: see :meth:`~mciwb.Iwb.entities`,
    which calls this.
    """
    command = f"execute as {selector} run data get entity @s"
    reply = get_client().run_raw(command)
    # the reply is one description for each entity, run together:
    # "<name> has the following entity data: {...}<name> has the ..."
    name, *rest = reply.split(_DATA)
    if reply and not rest:
        raise ValueError(f"{command}: {reply}")

    found = []
    for part in rest:
        # the name of the next entity follows the end of this one's data
        data, _, next_name = part.rpartition("}")
        pos, uuid = _POS.search(data), _UUID.search(data)
        if pos and uuid:
            # the UUID is four signed 32 bit integers: join them as hex
            hex_uuid = "".join(f"{int(i) & 0xFFFFFFFF:08x}" for i in uuid.groups())
            xyz = Vec3(*map(float, pos.groups()))
            found.append(Entity(name, str(UUID(hex_uuid)), xyz))
        name = next_name
    return found
