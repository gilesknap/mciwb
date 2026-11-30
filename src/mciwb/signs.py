"""
Command signs: signs that a player places in the world to run a Python
function at that spot.
"""

import re
from collections.abc import Callable
from time import sleep

from mciwb.copier import CopyPaste
from mciwb.geometry import Vec3
from mciwb.item import Item
from mciwb.logging import log
from mciwb.player import Player
from mciwb.threads import get_client

CallbackPosFunction = Callable[[Vec3], None]


class Signs:
    """
    Watch for command signs placed by one player, and call a function for each.

    A command sign is a sign whose first line of text is the name of a
    command. When the player places one in front of themselves, the sign is
    removed and the function registered for its text is called with the
    position of the block that the sign points at: the block behind a wall
    sign, or the block below a standing sign.

    A new Signs object knows the four signs of its own
    :class:`~mciwb.CopyPaste` (see
    :meth:`~mciwb.CopyPaste.get_commands`): ``select``, ``paste``,
    ``expand`` and ``clear``. Add more with :meth:`~mciwb.Signs.add_sign`.
    For best results, use the bound methods of an object as the callback
    functions, so that the object can keep state between signs.

    Nothing happens until :meth:`~mciwb.Signs.poll` is called repeatedly,
    which is a job for a :class:`~mciwb.Monitor`.
    :meth:`~mciwb.Iwb.add_player` does all of this: it makes the Signs
    object for the player (``world.signs`` for the first player), starts a
    Monitor that polls it and gives the player the signs.

    Args:
        player: The player whose signs are watched for.

    Example::

        from mciwb.imports import Item, Vec3, get_world

        world = get_world()  # connected with a player, see Iwb.add_player

        def pillar(pos: Vec3) -> None:
            for height in range(1, 6):
                world.set_block(pos + Vec3(0, height, 0), Item.QUARTZ_PILLAR)

        world.signs.add_sign("pillar", pillar)
        world.signs.give_signs()
    """

    # The NBT path of the first line of text on the front of a sign
    _sign_text_path = "front_text.messages[0]"
    # Extract the text from the response to 'data get block <pos> <path>'.
    # Sign text is stored as an SNBT text component: either a plain string
    # e.g. "select" or a compound e.g. {text: "select"} (Minecraft 1.21.5+)
    _re_sign_text = re.compile(r'block data: (?:\{.*\btext: )?"([^"]*)"')
    # An oak sign item that places a sign with the text already written on it
    # (the block entity type of all wooden signs is minecraft:sign)
    _sign_item = (
        "minecraft:oak_sign["
        "block_entity_data={{"
        'id:"minecraft:sign",front_text:{{messages:["{0}","","",""]}}'
        "}},"
        'minecraft:item_name="{0}"]'
    )
    # A standing oak sign block with text, for use with setblock
    _sign_block = 'minecraft:oak_sign{{front_text:{{messages:["{0}","","",""]}}}}'

    # the block tag that matches wall signs of every wood type
    _wall_sign = "#minecraft:wall_signs"

    def __init__(self, player: Player):
        #: The player whose signs are watched for.
        self.player = player
        #: The :class:`~mciwb.CopyPaste` that the ``select``, ``paste``,
        #: ``expand`` and ``clear`` signs work on.
        self.copy = CopyPaste()
        #: The known command signs. Each sign's text is mapped to the
        #: function that is called, with the position the sign points at,
        #: when the player places it.
        self.signs: dict[str, CallbackPosFunction] = self.copy.get_commands()

    def _get_target_block(self, pos: Vec3, facing: Vec3) -> Vec3:
        """
        determine the target block that the sign at pos indicates
        """
        # use 'execute if' with a benign command like seed
        result = get_client().execute.if_.block(pos, self._wall_sign).run("seed")

        if "Seed" in result:
            # wall signs target the block behind them
            pos += facing
        else:
            # standing signs target the block below them
            pos += Vec3(0, -1, 0)

        return pos

    def poll(self):
        """
        Look for a sign in front of the player and act on its text.

        Call this repeatedly, for example from a :class:`~mciwb.Monitor`.
        Each call reads twelve blocks: those 1, 2 and 3 blocks away from
        the player in the compass direction that they are facing, from one
        block below the player's feet to two blocks above them. For each
        one that is a sign with text on the first line of its front,
        :meth:`~mciwb.Signs.do_action` is called.

        Raises:
            ~mciwb.PlayerNotInWorldError: If the player is not found in the
                world.
        """
        client = get_client()

        facing = self.player.facing
        player_pos = self.player.pos
        for height in range(-1, 3):
            for distance in range(1, 4):
                sleep(0)  # don't hog the connection
                pos = player_pos + facing * distance
                block_pos = pos.with_ints() + Vec3(0, height, 0)
                data = client.data.get(block=block_pos, path=self._sign_text_path)
                match = self._re_sign_text.search(data)
                if match:
                    text = match.group(1)
                    log.debug(f"Sign at {pos} has text {text}")
                    target = self._get_target_block(block_pos, facing)
                    self.do_action(text, target, block_pos)

    def do_action(self, command: str, target: Vec3, block_pos: Vec3):
        """
        Call the function registered for the text of a sign.

        If *command* is one of the known signs, the sign is removed from
        the world (its block is set to air) and the function is called
        with *target*. Any other text is taken to be an ordinary sign: it
        is left alone and nothing is called.

        Args:
            command: The text of the first line of the sign.
            target: The position of the block that the sign points at,
                which is passed to the function.
            block_pos: The position of the sign itself.
        """
        # if the command is not found then this is just an ordinary sign (I assume!)
        if command in self.signs:
            get_client().setblock(block_pos, str(Item.AIR))
            log.info(f"{command} at {target}")
            self.signs[command](target)

    def add_sign(self, name: str, function: CallbackPosFunction):
        """
        Add a new command sign and the function that it calls.

        A sign that is already known by this name is replaced. The player
        gets the new sign at the next call of
        :meth:`~mciwb.Signs.give_signs`.

        Args:
            name: The text of the sign.
            function: The function to call when the player places the
                sign. It is called, in the thread that polls, with one
                argument: the position (a :class:`~mciwb.geometry.Vec3`) of the block
                that the sign points at.
        """
        # don't allow multiple signs with the same name
        self.remove_sign(name)
        self.signs[name] = function

    def remove_sign(self, name: str):
        """
        Stop responding to the sign with the given name.

        Does nothing if there is no such sign. Signs that the player
        already holds stay in their inventory, as ordinary signs.

        Args:
            name: The text of the sign.
        """
        if name in self.signs:
            del self.signs[name]

    # how a command sign item appears in the player's Inventory data
    _sign_match = '"minecraft:item_name": "{}"'

    @classmethod
    def sign_block(cls, text: str) -> str:
        """
        Make the block string for a standing oak sign with the given text.

        For use with the ``setblock`` command, for example to place a
        command sign from code.

        Args:
            text: The text for the first line of the sign.

        Returns:
            The block name with the NBT data that holds the text, such as
            ``minecraft:oak_sign{front_text:{messages:["select","","",""]}}``.

        Example::

            from mciwb.imports import Signs, Vec3, get_client

            get_client().setblock(Vec3(10, 64, 10), Signs.sign_block("select"))
        """
        return cls._sign_block.format(text)

    @classmethod
    def sign_item(cls, text: str) -> str:
        """
        Make the item string for an oak sign with the text already on it.

        For use with the ``give`` command. The item is also named *text*,
        so the player can tell their command signs apart, and a sign placed
        from it has *text* as its first line.

        Args:
            text: The text for the first line of the sign.

        Returns:
            The item name with its components, for the ``give`` command.
        """
        return cls._sign_item.format(text)

    def give_signs(self):
        """
        Give the player one of each command sign that they do not have.

        The player's inventory is read first, and a sign is given for each
        entry of :attr:`~mciwb.Signs.signs` that is not in it. Since a
        placed sign is used up, call this again to hand out replacements.
        """
        client = get_client()
        inventory = self.player.inventory
        for command in self.signs:
            if self._sign_match.format(command) not in inventory:
                client.give(self.player.name, self.sign_item(command))
