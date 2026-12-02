"""
Read the state of a player in the world: position, facing and inventory.
"""

import math
import re
from re import Match, Pattern
from time import sleep

from mcipc.rcon.types import Rotation

from mciwb.geometry import Direction, Vec3, Volume
from mciwb.logging import log
from mciwb.threads import get_client

regex_coord = re.compile(r"\[(-?\d+.?\d*)d, *(-?\d+.?\d*)d, *(-?\d+.?\d*)d\]")
float_reg = r"(-?\ *[0-9]+\.?[0-9]*(?:[Ee]\ *-?\ *[0-9]+)?)f"
regex_angle = re.compile(float_reg)
regex_rot = re.compile(r"\[(-?\d+.?\d*)f, *(-?\d+.?\d*)f\]")


class PlayerNotInWorldError(Exception):
    """
    The player (or named entity) could not be found in the world.

    Raised by :attr:`~mciwb.Player.pos`, :attr:`~mciwb.Player.pos_f`,
    :attr:`~mciwb.Player.facing` and :attr:`~mciwb.Player.rotation` when the
    server has returned no data for the entity in five tries, 0.1 seconds
    apart. That happens when the player has left the game, and for a while
    when they respawn or change dimension. A :class:`~mciwb.Monitor` that
    gets this error from one of its functions logs a warning and polls again
    after :attr:`~mciwb.Monitor.player_missing_backoff` seconds.
    """


class Player:
    """
    A player in the world, with their position and the way they are facing.

    Each property asks the server when it is read, through the client of
    the calling thread (see :func:`~mciwb.get_client`), so the values are
    always current and nothing is cached.

    Creating a Player sends nothing to the server and does not check that
    the player exists. Call :meth:`~mciwb.Player.setup` to make the player
    an operator in creative mode (:meth:`~mciwb.Iwb.add_player` does this).

    Args:
        name: The name of the player, or the ``CustomName`` of any other
            entity, such as an armour stand. If several entities have the
            name, the server picks one. A name that contains a double
            quote or a backslash is not supported.

    Example::

        from mciwb.imports import Player

        player = Player("Steve")
        print(player.pos, player.facing)
    """

    def __init__(self, name: str) -> None:
        #: The name of the player or entity, as passed to the constructor.
        self.name = name

    def setup(self) -> None:
        """
        Make the player an operator in creative mode.

        Runs the ``op`` and ``gamemode creative`` commands for the player,
        so that they can use command signs and build freely. Only works
        for a real player, not for another kind of entity.
        """
        client = get_client()
        client.op(self.name)
        client.gamemode("creative", self.name)

    def _get_entity_data(self, path: str, regex: Pattern[str]) -> Match[str]:
        """
        Get entity data with retries - the remote function sometimes fails to find
        an entity that does exist
        """
        client = get_client()
        for _ in range(5):
            # entity=self.name would not work for the dummy stand used for testing
            # quoted, as an entity's name may be more than one word
            selector = f'@e[name="{self.name}",limit=1]'
            data = client.data.get(entity=selector, path=path)
            match = regex.search(data)
            if match:
                return match
            else:
                log.debug(f"{self.name} not found: {data}")
            sleep(0.1)

        raise PlayerNotInWorldError(f"player {self.name} left")

    @property
    def inventory(self) -> list[str]:
        """
        The player's inventory, as the server's reply to ``data get``.

        Despite the annotation, this is one string, not a list: the raw
        reply to ``data get entity <name> Inventory``, such as
        ``Steve has the following entity data: [{Slot: 0b, id:
        "minecraft:oak_sign", count: 1}]``. Pass it to
        :func:`~mciwb.parse_nbt` to get a list of dictionaries, one for each
        occupied slot.

        Only works for a real player who is in the game. For anything else
        the string is the server's error message:
        :exc:`~mciwb.PlayerNotInWorldError` is not raised.
        """
        # TODO long term this should return a list of Item objects
        # TODO and Item should be extended to allow properties
        return get_client().data.get(entity=self.name, path="Inventory")

    @property
    def pos_f(self) -> Vec3:
        """
        The player's exact position, with fractional coordinates.

        This is the position of the player's feet.

        Raises:
            ~mciwb.PlayerNotInWorldError: If the player is not found in the
                world.
        """
        match = self._get_entity_data("Pos", regex_coord)
        return Vec3(float(match.group(1)), float(match.group(2)), float(match.group(3)))

    @property
    def pos(self) -> Vec3:
        """
        The position of the block that the player's feet are in.

        This is :attr:`~mciwb.Player.pos_f` with each coordinate rounded down to a whole
        number.

        Raises:
            ~mciwb.PlayerNotInWorldError: If the player is not found in the
                world.
        """
        return self.pos_f.with_ints()

    @property
    def facing(self) -> Vec3:
        """
        The compass direction that the player is facing, as a unit vector.

        The player's yaw is rounded to the nearest of the four compass
        points, and whether they look up or down is ignored. The result is
        one of the :class:`~mciwb.geometry.Direction` constants:

        - ``Direction.NORTH``, which is ``Vec3(0, 0, -1)``
        - ``Direction.SOUTH``, which is ``Vec3(0, 0, 1)``
        - ``Direction.EAST``, which is ``Vec3(1, 0, 0)``
        - ``Direction.WEST``, which is ``Vec3(-1, 0, 0)``

        So ``player.pos + player.facing * 3`` is the block three blocks in
        front of the player.

        Raises:
            ~mciwb.PlayerNotInWorldError: If the player is not found in the
                world.
        """
        match = self._get_entity_data("Rotation", regex_angle)
        angle = float(match.group(1))

        index = int(((math.floor(angle) + 45) % 360) / 90)
        return Direction.cardinals()[index]

    @property
    def rotation(self) -> Rotation:
        """
        The way the player is looking, as ``(yaw, pitch)`` in degrees.

        Despite the annotation (an mcipc type for the arguments of
        commands), the value is always a tuple of two floats, as Minecraft
        stores them. The yaw is the compass bearing, from -180 to 180: 0 is
        south, 90 is west, -90 is east and 180 or -180 is north. The pitch
        is from -90, looking straight up, to 90, looking straight down.

        Raises:
            ~mciwb.PlayerNotInWorldError: If the player is not found in the
                world.
        """
        match = self._get_entity_data("Rotation", regex_rot)
        # TODO how to coerce this?
        return float(match.group(1)), float(match.group(2))  # type: ignore

    def player_in(self, volume: Volume) -> bool:
        """
        Check whether the player is inside a volume.

        Args:
            volume: The volume of blocks to check.

        Returns:
            True if the block that the player's feet are in
            (:attr:`~mciwb.Player.pos`) is in *volume*, counting the blocks of its
            faces.

        Raises:
            ~mciwb.PlayerNotInWorldError: If the player is not found in the
                world.
        """
        return volume.inside(self.pos)

    @classmethod
    def players_in(cls, volume: Volume) -> list[str]:
        """
        List the players who are inside a volume.

        Asks the server which players are online, then for the position of
        each. A player whose position can not be read (for example while
        they respawn) is left out, so this does not raise
        :exc:`~mciwb.PlayerNotInWorldError`.

        Unlike :meth:`~mciwb.Player.player_in`, the volume is widened by 2
        blocks on every side for this test.

        Args:
            volume: The volume of blocks to check.

        Returns:
            The names of the online players whose block position is in the
            widened *volume*.
        """

        client = get_client()
        players = []

        names = [p.name for p in client.players.players]
        for name in names:
            try:
                pos = Player(name).pos
                if volume.inside(pos, 2, 2, 2):
                    players.append(name)
            except PlayerNotInWorldError:
                pass  # players are sometimes missing temporarily
        return players
