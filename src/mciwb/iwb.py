"""
The Interactive World Builder: the main entry point for building in a
Minecraft world.
"""

from collections.abc import Sequence
from pathlib import Path

from mcipc.rcon.exceptions import NoPlayerFound
from rcon.exceptions import SessionTimeout

from mciwb import undo as _undo
from mciwb.backup import Backup
from mciwb.blockgrid import BlockGrid
from mciwb.builders.schematic import Schematic
from mciwb.copier import CopyPaste
from mciwb.cuboids import Blocks, grab, load_items, save_items
from mciwb.entity import Entity, entities
from mciwb.geometry import Anchor3, Direction, Vec3, Volume
from mciwb.item import Item
from mciwb.logging import init_logging, log
from mciwb.monitor import Monitor
from mciwb.player import Player, PlayerNotInWorldError
from mciwb.render import render, scan
from mciwb.server import (
    HOST,
    backup_folder_default,
    def_port,
    default_password,
    default_server_folder,
)
from mciwb.signs import Signs
from mciwb.threads import (
    Client,
    get_client,
    reply_matches,
    retry_command,
    set_client,
)

_NO_PLAYER = (
    "no player has been added: call world.add_player(name) first, "
    "or give --player NAME to mciwb shell or mciwb run"
)


def _rcon_port(server_folder: Path) -> int | None:
    """The RCON port in a server folder's server.properties, if there is one"""
    try:
        lines = (server_folder / "server.properties").read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() == "rcon.port":
            try:
                return int(value)
            except ValueError:
                return None
    return None


def get_world() -> "Iwb":
    """
    Return the current world object: the most recently created one.

    In a script run by ``mciwb run``, and in ``mciwb shell``, this is the
    ``world`` that is already connected. Modules that a script imports use
    this to reach it.

    Returns:
        The most recently created :class:`~mciwb.Iwb`, or None if none has
        been created yet in this process.

    Example::

        from mciwb.imports import Item, Vec3, get_world

        def marker(pos: Vec3):
            get_world().set_block(pos, Item.GOLD_BLOCK)
    """
    return Iwb.the_world


class Iwb:
    """
    The connection to a Minecraft world, for scripts and the shell.

    Making an ``Iwb`` connects to the server's RCON port. The new object
    becomes the current world (see :func:`~mciwb.get_world`), and its
    connection becomes the client of the current thread, which
    :func:`~mciwb.get_client` returns and the builders use. ``mciwb run``
    and ``mciwb shell`` make one for you and call it ``world``.

    With it a script can place and read blocks
    (:meth:`~mciwb.Iwb.set_block`, :meth:`~mciwb.Iwb.get_block`), run any
    command (:meth:`~mciwb.Iwb.cmd`), save and load regions
    (:meth:`~mciwb.Iwb.save`, :meth:`~mciwb.Iwb.load`), and read and draw
    what was built (:meth:`~mciwb.Iwb.scan`, :meth:`~mciwb.Iwb.render`). Before
    a risky build, :meth:`~mciwb.Iwb.snapshot` saves a region, for
    :meth:`~mciwb.Iwb.undo` to put back.

    :meth:`~mciwb.Iwb.add_player` adds a player in the game, for
    :attr:`~mciwb.Iwb.player`, :meth:`~mciwb.Iwb.get_player` and
    :attr:`~mciwb.Iwb.players`. It also sets up the members for building
    by hand, :attr:`~mciwb.Iwb.copier` and :attr:`~mciwb.Iwb.signs`
    (:class:`~mciwb.CopyPaste` and :class:`~mciwb.Signs`), which are
    frozen: they still work, but are no longer developed. Call
    :meth:`~mciwb.Iwb.stop` when finished, to stop the monitoring threads.

    Connecting also turns off the ``send_command_feedback`` game rule, so
    that operators in the game are not told of every RCON command.

    If the server is the one that ``mciwb start`` runs in its default
    folder, :attr:`~mciwb.Iwb.world_folder` is set and
    :meth:`~mciwb.Iwb.backup` works.
    That is so when *server* is ``"localhost"``, *port* is 20100 or the
    ``rcon.port`` in ``~/mciwb-server/server.properties``, and
    ``~/mciwb-server/world`` holds a world.

    A wrong password raises ``rcon.exceptions.WrongPassword``.

    Args:
        server: The address of the server. Defaults to ``"localhost"``, for
            the server that ``mciwb start`` runs on this machine.
        port: The RCON port of the server (not the game port that players
            use, which is one higher for a ``mciwb start`` server).
        passwd: The RCON password of the server. Defaults to the
            ``MCIWB_PASSWORD`` environment variable, or to ``default_pass``
            if that is not set, as the ``mciwb`` commands do. It is never
            logged.

    Raises:
        ConnectionRefusedError: If nothing is listening on that port, for
            example because the server is not running or is still starting.
        OSError: For other network failures, such as an unknown host name.

    Example::

        from mciwb.imports import Item, Iwb, Vec3

        world = Iwb()  # or Iwb("localhost", 20100, "my_password")
        world.set_block(Vec3(0, 70, 0), Item.GOLD_BLOCK)
        world.stop()
    """

    the_world: "Iwb" = None  # type: ignore

    def __init__(
        self, server: str = HOST, port: int = def_port, passwd: str | None = None
    ) -> None:
        self._server: str = server
        self._port: int = port
        self._passwd: str = default_password() if passwd is None else passwd

        self.connect()
        # only a connected world becomes the current one
        Iwb.the_world = self

        self._player: Player | None = None
        self._copier: CopyPaste | None = None
        self._signs: Signs | None = None

        self._players: dict[str, Player] = {}
        # the Signs and the sign Monitor of each added player
        self._player_signs: dict[str, Signs] = {}
        self._monitors: dict[str, Monitor] = {}
        # the players that their monitors have found in the world
        self._seen: set[str] = set()

        # if we are using the server created by mciwb start (with its default
        # folder) then we know where the folders are for doing backups
        self._backup: Backup | None = None
        #: The server's world folder, if it is on this machine, otherwise
        #: None. :meth:`~mciwb.Iwb.scan` and :meth:`~mciwb.Iwb.render` read
        #: blocks from its files, which is much faster than over RCON. It is
        #: set for the server of ``mciwb start`` when that uses the default
        #: ``--folder``. For another folder, set it yourself:
        #: ``world.world_folder = Path("/my/server/world")``.
        self.world_folder: Path | None = None
        if server == HOST and (
            port == def_port or _rcon_port(default_server_folder) == port
        ):
            world_folder = default_server_folder / "world"
            if (world_folder / "level.dat").exists():
                self._backup = Backup(world_folder, backup_folder_default)
                self.world_folder = world_folder
            else:
                # e.g. the server's folder is elsewhere, or not yet saved
                log.warning(
                    f"backups disabled: {world_folder} does not look like "
                    "a minecraft world"
                )

    def debug(self, enable: bool = True):
        """
        Turn debug logging on or off.

        Debug logging adds mciwb's debug messages, and the file, line and
        function of every message. In ``mciwb shell`` it also shows the full
        traceback of an error, in place of a one line report. See
        :func:`~mciwb.logging.init_logging`.

        Args:
            enable: True to turn debug logging on, False to turn it off.
        """
        init_logging(debug=enable)

    def backup(self, name: str | None = None) -> None:
        """
        Backup the Minecraft world to a zip file in ``~/mciwb-backups``.

        This only works for the server that ``mciwb start`` runs in its
        default folder (see the class description). For any other server
        it logs the warning "no backup available" and does nothing: use
        :class:`~mciwb.Backup` with the server's own folders.

        Args:
            name: The name of the backup file, see
                :meth:`~mciwb.Backup.backup`. Defaults to the current date
                and time.
        """
        if self._backup is None:
            log.warning("no backup available")
        else:
            self._backup.backup(name=name)

    def connect(self) -> Client:
        """
        Connect to the Minecraft server and make this the current thread's client.

        This is called when the ``Iwb`` is made. Call it again if the
        connection is lost, for example after the server restarts. It also
        turns off the ``send_command_feedback`` game rule. A wrong password
        raises ``rcon.exceptions.WrongPassword``.

        Returns:
            The new RCON client, which :func:`~mciwb.get_client` now returns
            in this thread.

        Raises:
            ConnectionRefusedError: If nothing is listening on the port.
            OSError: For other network failures.
        """

        client = Client(self._server, int(self._port), passwd=self._passwd)
        client.connect(True)

        # store the client for the main thread
        set_client(client)

        log.info(f"Connected to {self._server} on {self._port}")
        # don't announce every rcon command
        client.gamerule("send_command_feedback", False)

        return client

    def get_player(self, name: str) -> Player:
        """
        Get the player object for a player that has been added.

        Args:
            name: The name of the player, as given to
                :meth:`~mciwb.Iwb.add_player`.

        Returns:
            The :class:`~mciwb.Player` for that name.

        Raises:
            KeyError: If no player of that name has been added.
        """
        return self._players[name]

    @property
    def player(self) -> Player:
        """
        The default :class:`~mciwb.Player`.

        There is none until :meth:`~mciwb.Iwb.add_player` is called, which
        ``mciwb run`` and ``mciwb shell`` do when given ``--player``. Check
        :attr:`~mciwb.Iwb.players` to see whether any player has been added.

        Raises:
            AttributeError: If no player has been added.
        """
        if self._player is None:
            raise AttributeError(_NO_PLAYER)
        return self._player

    @player.setter
    def player(self, player: Player) -> None:
        self._player = player

    @property
    def copier(self) -> CopyPaste:
        """
        The :class:`~mciwb.CopyPaste` of the default player (frozen
        interactive feature). When a player has been added,
        :meth:`~mciwb.Iwb.save` and :meth:`~mciwb.Iwb.load` default to its
        copy buffer.

        Raises:
            AttributeError: If no player has been added.
        """
        if self._copier is None:
            raise AttributeError(_NO_PLAYER)
        return self._copier

    @property
    def signs(self) -> Signs:
        """
        The :class:`~mciwb.Signs` of the default player (frozen interactive
        feature).

        Raises:
            AttributeError: If no player has been added.
        """
        if self._signs is None:
            raise AttributeError(_NO_PLAYER)
        return self._signs

    @property
    def players(self) -> list[str]:
        """
        The names of the players added with :meth:`~mciwb.Iwb.add_player`.
        """
        return list(self._players.keys())

    def add_player(self, name: str, me: bool = True, setup: bool = True):
        """
        Add a player to the world object, for interactive play.

        It also starts a background :class:`~mciwb.Monitor` thread that
        watches for the action signs that the player places (see
        :class:`~mciwb.Signs`), and gives the player a set of those signs.
        The signs and the copier are frozen interactive features.

        The default player is then available as ``world.player``, with its
        ``world.copier`` and ``world.signs``. Every added player is
        available by name from :meth:`~mciwb.Iwb.get_player`, and the names
        are in :attr:`~mciwb.Iwb.players`.

        If the player is not in the world, or the server does not respond,
        a warning is logged: the player is still added, but has not been
        set up or given signs.

        Adding a player again replaces the earlier one, as if it were
        removed first.

        A player who leaves the game is removed again, as by
        :meth:`~mciwb.Iwb.remove_player`. Their monitor does it, the first
        time that it cannot find them in the world after it has found them
        once, if the server's ``list`` of players does not have them
        either. So a player who is respawning stays, and so does one added
        before they join the game.

        Args:
            name: The name of the player.
            me: Make this player the default player. The first player
                added becomes the default whatever this is.
            setup: Make the player an operator in creative mode, see
                :meth:`~mciwb.Player.setup`.

        Example::

            world.add_player("Steve")
            print(world.player.pos)
        """
        if name in self._players:
            # added again: forget the old one, monitor and all, so that the
            # new one counts as the most recently added
            self.remove_player(name)
        player = Player(name)
        self._players[name] = player
        signs = Signs(player)
        self._player_signs[name] = signs
        self._monitors[name] = Monitor(
            self._poll_player, params=(name, signs), name=name
        )

        if me or self._player is None:
            self.player = player
            self._copier = signs.copy
            self._signs = signs

        try:
            if setup:
                player.setup()
            signs.give_signs()
        except NoPlayerFound:
            # e.g. a misspelt player name, or a named entity standing in for
            # a player (as in the tests), which cannot be given items.
            # NoPlayerFound has no message of its own, so supply one
            log.warning(
                "could not set up or give signs to %s, player not found in the world",
                name,
            )
        except SessionTimeout:
            log.warning(
                "could not set up or give signs to %s, the server did not respond",
                name,
            )
        else:
            log.info(f"Monitoring player {name} enabled for sign commands")

    def _poll_player(self, name: str, signs: Signs) -> None:
        """The function of a player's monitor: use their signs, until they leave"""
        try:
            signs.poll()
            self._seen.add(name)
        except PlayerNotInWorldError:
            online = [p.name for p in get_client().players.players]
            if name not in self._seen or name in online:
                # not yet in the game, or respawning: the monitor tries again
                raise
            log.warning(f"player {name} has left the game")
            self.remove_player(name)

    def remove_player(self, name: str) -> None:
        """
        Forget a player added with :meth:`~mciwb.Iwb.add_player`.

        The player is taken out of :attr:`~mciwb.Iwb.players` and their
        monitor is stopped. If they were the default player, the default
        (``world.player``, with its ``world.copier`` and ``world.signs``)
        becomes the player added most recently of those that remain, or
        none. Nothing changes for the player in the game.

        This is called for a player who leaves the game: see
        :meth:`~mciwb.Iwb.add_player`.

        Args:
            name: The name of the player.

        Raises:
            KeyError: If no player of that name has been added.
        """
        was_default = self._players.pop(name) is self._player
        del self._player_signs[name]
        self._seen.discard(name)
        self._monitors.pop(name).stop()

        if was_default:
            # work out the new default first, so that another thread never
            # sees no default player while one remains; the player goes last,
            # so whoever sees it change sees its signs and copier too
            last = next(reversed(self._players), None)
            signs = None if last is None else self._player_signs[last]
            self._signs = signs
            self._copier = None if signs is None else signs.copy
            self._player = None if last is None else self._players[last]

    def stop(self):
        """
        Stop all background monitoring threads.

        Call this when finished with the world, for example at the end of a
        script that is run with plain ``python``. ``mciwb run`` and
        ``mciwb shell`` call it for you. It stops every
        :class:`~mciwb.Monitor`, including any that the script made itself.
        """
        Monitor.stop_all()

    def set_block(
        self,
        pos: Vec3,
        block: Item,
        facing: Vec3 | None = None,
        nbt: list[str] | None = None,
    ) -> bool:
        """
        Place a block in the world.

        Args:
            pos: The position to place the block at. It is rounded down to
                whole blocks.
            block: The type of block.
            facing: The direction that the block should face, for blocks
                that have a ``facing`` state such as stairs and doors: one
                of the horizontal :class:`~mciwb.geometry.Direction` values, for
                example ``Direction.NORTH``.
            nbt: A list of block states to apply to the block, each as
                ``"name=value"``. (Despite the name these are block states,
                not NBT data.)

        Returns:
            True if the block is now in place, including when it was there
            already. False if the server rejected the command, for example
            for an unloaded position or a state that the block does not
            have: the server's reply is logged as an error.

        Example::

            from mciwb.imports import Direction, Item, Vec3

            # an upside down stair that faces east
            world.set_block(
                Vec3(0, 70, 0), Item.OAK_STAIRS, Direction.EAST, nbt=["half=top"]
            )
            # the top half of an open door with its hinge on the left
            world.set_block(
                Vec3(2, 71, 0),
                Item.OAK_DOOR,
                Direction.NORTH,
                nbt=["half=upper", "hinge=left", "open=true"],
            )
        """
        # TODO at present the nbt are free form strings. In the spirit of
        # mciwb.geometry we should provide a set of types that represent the
        # block states and provide a way to convert them to strings (but that
        # is a large task)
        client = get_client()

        pos = Vec3(*pos)
        int_pos = pos.with_ints()
        # copy, so that the caller's list is not changed
        nbt = list(nbt or [])

        if facing:
            nbt.append(f"""facing={Direction.name(facing)}""")
        block_str = f"""{block}[{",".join(nbt)}]"""

        result = client.setblock(int_pos, block_str)
        log.debug("setblock: " + result)

        # 'Could not set the block' is not an error - it means it was already set
        if not any(
            x in result for x in ["Changed the block", "Could not set the block"]
        ):
            log.error(result)
            return False
        return True

    def place_door(
        self,
        pos: Vec3,
        door_type: Item,
        facing: Vec3 = Direction.NORTH,
        open: bool = False,
        right_hinge: bool = False,
    ) -> None:
        """
        Place a door in the world.

        Doors are two blocks high: both halves are placed, replacing
        whatever was there (including another door).

        Args:
            pos: The position of the bottom half of the door.
            door_type: The type of door to place, for example
                ``Item.OAK_DOOR``.
            facing: The direction that the door should face. Defaults to
                ``Direction.NORTH``.
            open: True for an open door, False for a closed one.
            right_hinge: True for a hinge on the right, False for the left.

        Raises:
            ValueError: If *door_type* is not a door (its name does not end
                in ``_DOOR``).

        Example::

            from mciwb.imports import Direction, Item, Vec3

            world.place_door(Vec3(3, 70, 0), Item.SPRUCE_DOOR, Direction.SOUTH)
        """
        if not str(door_type).upper().endswith("_DOOR"):
            raise ValueError("door_type must be a door")

        hinge = "right" if right_hinge else "left"
        open_str = "true" if open else "false"
        common = [f"hinge={hinge}", f"open={open_str}"]

        # doors wont replace doors with different states so need to clear first.
        # Clear both halves before placing either: a lower half breaks if the
        # block above it changes to anything but its upper half (e.g. when
        # clearing a doorway in a wall)
        top = pos + Direction.UP
        self.set_block(pos, Item.AIR)
        self.set_block(top, Item.AIR)
        self.set_block(pos, door_type, facing=facing, nbt=["half=lower", *common])
        self.set_block(top, door_type, facing=facing, nbt=["half=upper", *common])

    def get_block(self, pos: Vec3) -> Item:
        """
        Get the type of the block at a position in the world.

        This asks the server over RCON, one block for each call. To read a
        region, use :meth:`~mciwb.Iwb.scan`.

        Args:
            pos: The position of the block. It is rounded down to whole
                blocks.

        Returns:
            The type of the block.

        Example::

            if world.get_block(Vec3(0, 70, 0)) == Item.AIR:
                world.set_block(Vec3(0, 70, 0), Item.STONE)
        """
        client = get_client()

        int_pos = Vec3(*pos).with_ints()

        grab_volume = Volume.from_corners(int_pos, int_pos)
        blocks = grab(client, grab_volume)

        return blocks[0][0][0]

    def __repr__(self) -> str:
        report = "Minecraft Interactive World Builder status:\n"
        # read once: the monitor of a player who leaves may clear it
        copier = self._copier
        if copier is not None:
            report += (
                "  copy buffer start: {c.start_pos}\n"
                "  copy buffer stop: {c.stop_pos}\n"
                "  copy buffer size: {c.size}\n"
                "  paste point: {c.paste_pos}\n"
            )
        # a copy: the monitor of a player who leaves changes the dictionary
        for name, player in list(self._players.items()):
            report += f"  player: {name}\n"
            try:
                report += f"    position: {player.pos}\n    facing: {player.facing}\n"
            except PlayerNotInWorldError:
                # e.g. the player has left the game
                report += "    not in the world\n"
        if len(self._players.items()) == 0:
            report += "  no players\n"

        return report.format(c=copier)

    def save(self, filename: str | Path, vol: Volume | None = None):
        """
        Save the blocks of a region of the world to a file.

        The file is saved in the format of
        :func:`~mciwb.cuboids.save_items`, which is a JSON file containing a
        3D array of :class:`~mciwb.item.Item` names. If the filename ends in
        ``.schem`` it is saved as a Sponge schematic instead, with
        the block states of stairs, slabs, doors, beds and logs (see
        :meth:`~mciwb.builders.Schematic.from_world`), which other Minecraft
        tools such as WorldEdit can load.

        The file can be loaded into a world with :meth:`~mciwb.Iwb.load`.

        Args:
            filename: The name of the file to save to.
            vol: The region to save. Defaults to the copy buffer that the
                default player has selected (a frozen interactive feature).

        Raises:
            ValueError: If no *vol* is given and there is no copy buffer.

        Example::

            from mciwb.imports import Vec3, Volume

            vol = Volume.from_corners(Vec3(0, 64, 0), Vec3(9, 75, 9))
            world.save("tower.schem", vol)
        """
        if not vol:
            if self._copier is None or self._copier.start_pos is None:
                raise ValueError(
                    "no vol given and no copy buffer selected "
                    "(add a player and use the select sign, or pass vol)"
                )
            vol = self.copier.to_volume()

        if Path(filename).suffix == ".schem":
            Schematic.from_world(vol).save(filename)
            return
        blocks = grab(get_client(), vol)
        save_items(blocks, Path(filename))

    def load(
        self,
        filename: str | Path,
        position: Vec3 | None = None,
        anchor: Anchor3 = Anchor3.BOTTOM_SW,
    ):
        """
        Load a saved set of blocks into the world.

        The blocks are loaded from a file in the format of
        :func:`~mciwb.cuboids.save_items`, which is a JSON file containing a
        3D array of :class:`~mciwb.item.Item` names, and placed with
        :class:`~mciwb.cuboids.Blocks`. If the filename ends in ``.schem``
        they are loaded from a Sponge schematic instead (see
        :class:`~mciwb.builders.Schematic`).

        If a player has been added, the copy buffer is then set to the
        region that was loaded.

        Args:
            filename: The name of the file to load from.
            position: Where to put the blocks. Defaults to the start of the
                copy buffer that the default player has selected (a frozen
                interactive feature).
            anchor: Which point of the loaded blocks goes at *position*.
                Defaults to the bottom south west corner.

        Raises:
            ValueError: If no *position* is given and there is no copy
                buffer.

        Example::

            from mciwb.imports import Anchor3, Vec3

            world.load("tower.schem", Vec3(20, 64, 0), Anchor3.BOTTOM_NW)
        """
        if not position:
            if self._copier is None or self._copier.start_pos is None:
                raise ValueError(
                    "no position given and no copy buffer selected "
                    "(add a player and use the select sign, or pass position)"
                )
            position = self.copier.start_pos

        if Path(filename).suffix == ".schem":
            schematic = Schematic.load(filename)
            volume = Volume.from_anchor(position, schematic.size, anchor)
            schematic.paste(volume.start)
        else:
            # load a 3d array of Item from the file
            items = load_items(Path(filename), dimensions=3)
            # convert the items into a Blocks object which renders them
            volume = Blocks(get_client(), position, items, anchor=anchor).volume

        if self._copier is not None:
            self._copier.apply_volume(volume)

    def scan(self, start: Vec3, end: Vec3) -> BlockGrid:
        """
        Read the blocks between two opposite corners of a region.

        The blocks are read from the world's files if ``world_folder`` is
        set (after asking the server to save its changes), otherwise over
        RCON one block at a time. See :func:`mciwb.render.scan`.

        Args:
            start: A corner of the region.
            end: The opposite corner of the region.

        Returns:
            The blocks of the region, both corners included.

        Raises:
            ValueError: If the region has more than 32768 blocks and has to
                be read over RCON, or the world's files cannot be read.

        Example::

            grid = world.scan(Vec3(0, 64, 0), Vec3(9, 75, 9))
            print(grid.counts())  # {'minecraft:stone_bricks': 240, ...}
        """
        vol = Volume.from_corners(Vec3(*start), Vec3(*end))
        return scan(vol, self.world_folder, get_client())

    def render(
        self,
        start: Vec3,
        end: Vec3,
        file: str | Path = "render.png",
        views: Sequence[str] = ("top", "iso"),
        scale: int | None = None,
        labels: bool = True,
    ) -> BlockGrid:
        """
        Render the region between two opposite corners to an image file.

        This shows what a build looks like without joining the game. The
        region is read with :meth:`~mciwb.Iwb.scan` and drawn with
        :func:`mciwb.render.render`, which describes the views.

        Args:
            start: A corner of the region.
            end: The opposite corner of the region.
            file: The image file to write. The format follows the file
                extension: use ``.png``.
            views: The views to draw, side by side: a list of names from
                :data:`mciwb.render.VIEWS` (``"top"``, ``"iso"``,
                ``"north"``, ``"south"``, ``"east"``, ``"west"``,
                ``"iso_ne"``, ``"iso_nw"``, ``"iso_sw"``), or the name of
                one view.
            scale: Pixels per block for every view. By default each view
                gets its own scale, chosen to fit.
            labels: Add titles, and axis labels and grid lines with world
                coordinates.

        Returns:
            The blocks that were rendered.

        Raises:
            ValueError: If a view is unknown, *scale* is less than 1, or the
                region cannot be read (see :meth:`~mciwb.Iwb.scan`).

        Example::

            world.render(
                Vec3(0, 64, 0), Vec3(9, 75, 9), "tower.png", views=["iso", "south"]
            )
        """
        if isinstance(views, str):
            views = [views]
        grid = self.scan(start, end)
        render(grid, views, scale, labels).save(file)
        log.info(f"rendered {', '.join(views)} to {file}")
        return grid

    def cmd(self, cmd: str, expect: str | None = None) -> str:
        """
        Run any arbitrary Minecraft console command on the server.

        The server's reply is returned as it is, including error messages
        such as ``Incorrect argument for command...<--[HERE]``. (On Minecraft
        26.x, for example, game rules have snake case names, so
        ``gamerule doDaylightCycle`` is an error: use
        ``gamerule advance_time``. And ``time query daytime`` is an error
        too: use ``time query day`` for the ticks into the current day, and
        ``time query day repetition`` for the number of days.)

        Changed: before mciwb#166 the errors that mcipc recognises were
        raised as mcipc exceptions (e.g. ``InvalidArgument``); now they are
        returned as text like any other reply.

        Another RCON client of the server (e.g. a dashboard) can, rarely,
        garble the reply: empty it or add its own output to it. Pass
        *expect* to check the reply and send the command again if needed.
        Only do that for a command that is safe to send twice (e.g.
        ``setblock``, ``tp`` to a fixed place, ``gamerule ...``, but not
        ``give`` or ``summon``).

        Args:
            cmd: The command to run, without the leading slash, for example
                ``"time set day"``.
            expect: A regular expression that the reply must contain, for
                example ``r"Game rule \\S+ is currently set to \\S+"``. See
                :func:`~mciwb.threads.retry_command` for how the command is
                sent again.

        Returns:
            The server's response. With *expect*, just the part of it that
            matched, or the whole response if it never matched.

        Example::

            world.cmd("time set day")
            reply = world.cmd(
                "gamerule advance_time",
                expect=r"Game rule \\S+ is currently set to \\S+",
            )
        """
        client = get_client()
        if expect is None:
            return client.run_raw(cmd)
        return retry_command(lambda: client.run_raw(cmd), reply_matches(expect), cmd)

    def entities(self, selector: str) -> list[Entity]:
        """
        List the entities that match a target selector, with their positions.

        One command asks the server for the data of every entity that
        matches, so the positions are all from the same moment. Like every
        command, it only finds entities in loaded chunks: near a player, or
        force loaded.

        Args:
            selector: A Minecraft target selector, such as
                ``"@e[type=snowball]"``, ``"@e[type=!player,distance=..10]"``
                or ``"@a"``.

        Returns:
            An :class:`~mciwb.entity.Entity` for each one: its name, its UUID
            and its position. The list is empty if nothing matches.

        Raises:
            ValueError: If the server rejects the selector. The message is
                the server's reply.

        Example::

            for name, uuid, pos in world.entities("@e[type=item]"):
                print(f"{name} at {tuple(pos.with_ints())}")
        """
        return entities(selector)

    def snapshot(
        self,
        start: Vec3,
        end: Vec3,
        name: str | None = None,
        folder: Path | str | None = None,
    ) -> Path:
        """
        Save the region between two opposite corners, to undo a build.

        Call this before a build that could spoil what is there, and
        :meth:`~mciwb.Iwb.undo` to put the region back. The snapshot is a
        ``.schem`` file in ``~/mciwb-snapshots``, so it outlasts the script.

        If ``world_folder`` is set the blocks are read from the world's
        files, with every block state. Otherwise they are read over RCON,
        which is slow, limited to 32768 blocks, and reads only the states of
        stairs, slabs, doors, beds and logs. No snapshot holds block entity data (the
        contents of a chest, the text of a sign) or entities: use
        :meth:`~mciwb.Iwb.backup` for those. See :mod:`mciwb.undo`.

        Args:
            start: A corner of the region.
            end: The opposite corner of the region.
            name: The name of the snapshot. Defaults to the date and time.
            folder: The folder to save in. Defaults to ``~/mciwb-snapshots``.

        Returns:
            The path of the snapshot file.

        Raises:
            ValueError: If there is already a snapshot called *name*, or the
                region cannot be read: see :func:`mciwb.undo.snapshot`.

        Example::

            a, b = Vec3(0, 60, 0), Vec3(30, 90, 30)
            world.snapshot(a, b)
            build_tower(a)      # oh no
            world.undo()
        """
        vol = Volume.from_corners(Vec3(*start), Vec3(*end))
        return _undo.snapshot(vol, name, folder, self.world_folder, get_client())

    def undo(self, name: str | None = None, folder: Path | str | None = None) -> Volume:
        """
        Put back the blocks of a snapshot made by :meth:`~mciwb.Iwb.snapshot`.

        Only the blocks that differ from the snapshot are placed, air
        included. The region must be in loaded chunks. The snapshot is
        kept. See :func:`mciwb.undo.undo`, and :mod:`mciwb.undo` for what
        is not restored.

        Args:
            name: The name of the snapshot. Defaults to the newest one.
            folder: The snapshots folder. Defaults to ``~/mciwb-snapshots``.

        Returns:
            The region that was restored.

        Raises:
            ValueError: If there is no such snapshot, or the region cannot
                be read.
            ~mciwb.builders.BuildError: If the server rejects a command.
        """
        return _undo.undo(name, folder, self.world_folder, get_client())

    def snapshots(self, folder: Path | str | None = None) -> list[_undo.Snapshot]:
        """
        List the snapshots made by :meth:`~mciwb.Iwb.snapshot`, oldest first.

        Args:
            folder: The snapshots folder. Defaults to ``~/mciwb-snapshots``.

        Returns:
            A :class:`~mciwb.undo.Snapshot` for each one: print it for its
            name, time and region.
        """
        return _undo.snapshots(folder)
