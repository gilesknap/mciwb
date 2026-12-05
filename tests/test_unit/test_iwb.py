"""
Unit tests for the Iwb world object, connected to a MockClient
"""

from pathlib import Path

import pytest
from mcipc.rcon.exceptions import NoPlayerFound
from PIL import Image

import mciwb.iwb
from mciwb.imports import (
    Anchor3,
    Direction,
    Item,
    Iwb,
    Vec3,
    Volume,
    WallMaker,
    get_world,
)
from mciwb.monitor import Monitor
from mciwb.player import Player, PlayerNotInWorldError
from mciwb.server import PASSWORD_ENV, def_pass
from mciwb.signs import Signs
from tests.anvil_writer import write_world
from tests.conftest import ENTITY_NAME
from tests.mockclient import MockClient
from tests.test_unit.test_monitor import wait_until


@pytest.fixture()
def world(mock_client: MockClient, monkeypatch: pytest.MonkeyPatch):
    # Iwb makes its own client, make it a MockClient on the same mock server
    monkeypatch.setattr(mciwb.iwb, "Client", MockClient)
    world = Iwb(mock_client.host, mock_client.port, "pass")
    yield world
    world.stop()


def test_connect(world: Iwb, mock_client: MockClient):
    assert get_world() is world
    assert mock_client.gamerules["send_command_feedback"] is False
    assert "no players" in repr(world)


@pytest.mark.parametrize(
    "env, given, expected",
    [
        (None, None, def_pass),
        ("", None, def_pass),
        ("s3cret-Pa55", None, "s3cret-Pa55"),
        ("s3cret-Pa55", "given", "given"),
        # an empty password is still one that was given
        ("s3cret-Pa55", "", ""),
    ],
)
def test_password_default(
    env: str | None,
    given: str | None,
    expected: str,
    mock_client: MockClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """
    gilesknap/mciwb#172: with no passwd, Iwb uses MCIWB_PASSWORD and then the
    default, like the CLI, and does not log it
    """
    seen = []

    class RecordingClient(MockClient):
        def __init__(self, host, port, passwd=None, timeout=None):
            seen.append(passwd)
            super().__init__(host, port, passwd, timeout)

    monkeypatch.setattr(mciwb.iwb, "Client", RecordingClient)
    if env is None:
        monkeypatch.delenv(PASSWORD_ENV, raising=False)
    else:
        monkeypatch.setenv(PASSWORD_ENV, env)

    with caplog.at_level("DEBUG"):
        if given is None:
            world = Iwb(mock_client.host, mock_client.port)
        else:
            world = Iwb(mock_client.host, mock_client.port, given)
    world.stop()

    assert seen == [expected]
    assert "s3cret-Pa55" not in caplog.text


def test_set_get_block(world: Iwb, mock_client: MockClient):
    pos = Vec3(1, 2, 3)
    assert world.set_block(pos, Item.GOLD_BLOCK)
    assert world.get_block(pos) == Item.GOLD_BLOCK
    assert mock_client.getblock(pos) == Item.GOLD_BLOCK


def test_set_block_does_not_change_nbt(world: Iwb, mock_client: MockClient):
    nbt = ["half=bottom"]
    for x in range(3):
        world.set_block(Vec3(x, 0, 0), Item.OAK_STAIRS, Direction.EAST, nbt=nbt)

    assert nbt == ["half=bottom"]
    assert mock_client.states[(2, 0, 0)] == "half=bottom,facing=east"


def test_set_block_failure(world: Iwb, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        MockClient, "setblock", lambda *args, **kwargs: "Unknown block type"
    )
    assert not world.set_block(Vec3(0, 0, 0), "minecraft:not_a_block")  # type: ignore


def test_place_door(world: Iwb, mock_client: MockClient):
    world.place_door(Vec3(0, 0, 0), Item.OAK_DOOR, Direction.SOUTH, right_hinge=True)

    assert mock_client.getblock(Vec3(0, 0, 0)) == Item.OAK_DOOR
    assert mock_client.getblock(Vec3(0, 1, 0)) == Item.OAK_DOOR
    assert mock_client.states[(0, 1, 0)] == (
        "half=upper,hinge=right,open=false,facing=south"
    )
    with pytest.raises(ValueError):
        world.place_door(Vec3(0, 0, 0), Item.STONE)


def test_place_door_in_wall(world: Iwb, mock_client: MockClient):
    """a door replacing part of a wall keeps both halves"""
    mock_client.fill(Vec3(0, 0, 0), Vec3(4, 3, 0), Item.STONE)
    world.place_door(Vec3(2, 0, 0), Item.OAK_DOOR, Direction.SOUTH)

    assert mock_client.getblock(Vec3(2, 0, 0)) == Item.OAK_DOOR
    assert mock_client.getblock(Vec3(2, 1, 0)) == Item.OAK_DOOR


def test_cmd(world: Iwb, mock_client: MockClient):
    world.cmd("time set day")
    assert mock_client.commands[-1] == "time set day"


def test_cmd_returns_errors(world: Iwb, mock_client: MockClient):
    """
    gilesknap/mciwb#166: the server's error replies are returned as text,
    not raised as mcipc exceptions (game rules are snake case since 1.21.11)
    """
    reply = world.cmd("gamerule doDaylightCycle")
    assert reply.startswith("Incorrect argument for command")
    assert world.cmd("gamerule advance_time") == (
        "Game rule advance_time is currently set to true"
    )


def test_cmd_expect(world: Iwb, mock_client: MockClient):
    """with expect, a garbled reply is retried and just our output returned"""
    expect = r"Game rule \S+ is currently set to \S+"
    mock_client.garble("gamerule")
    mock_client.garble("gamerule", "There are 0 of a max of 20 players online: ")
    mock_client.garble(
        "gamerule",
        "There are 0 of a max of 20 players online: "
        "Game rule advance_time is currently set to true",
    )
    reply = world.cmd("gamerule advance_time", expect=expect)
    assert reply == "Game rule advance_time is currently set to true"
    assert mock_client.commands.count("gamerule advance_time") == 3


def test_no_player(world: Iwb):
    """
    gilesknap/mciwb#108: using world.player before add_player says what to
    do, rather than "'NoneType' object has no attribute 'pos'"
    """
    with pytest.raises(AttributeError, match=r"no player has been added.*add_player"):
        _ = world.player.pos
    assert world.players == []


def test_add_player(world: Iwb, mock_client: MockClient):
    world.add_player(ENTITY_NAME)

    assert world.players == [ENTITY_NAME]
    assert world.player is world.get_player(ENTITY_NAME)
    assert world.copier is world.signs.copy
    # the player was given the command signs
    assert {target for target, _ in mock_client.given} == {ENTITY_NAME}
    assert f"player: {ENTITY_NAME}" in repr(world)
    assert "position: Vec3(x=0, y=-60, z=0)" in repr(world)


def test_no_player_copier_and_signs(world: Iwb):
    """gilesknap/mciwb#205: these say what to do too, like world.player"""
    with pytest.raises(AttributeError, match=r"no player has been added.*add_player"):
        _ = world.copier.start_pos
    with pytest.raises(AttributeError, match=r"no player has been added.*add_player"):
        world.signs.give_signs()


def test_repr_after_a_player_left(world: Iwb, monkeypatch: pytest.MonkeyPatch):
    """gilesknap/mciwb#205: a player who left does not stop repr(world)"""
    world.add_player(ENTITY_NAME)

    def left(self, path, regex):
        raise PlayerNotInWorldError(f"player {self.name} left")

    monkeypatch.setattr(Player, "_get_entity_data", left)

    assert f"player: {ENTITY_NAME}\n    not in the world\n" in repr(world)


def _leave(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    """Make the named players impossible to find, as when they leave the game"""
    found = Player._get_entity_data

    def get(self, path, regex):
        if self.name in names:
            raise PlayerNotInWorldError(f"player {self.name} left")
        return found(self, path, regex)

    monkeypatch.setattr(Player, "_get_entity_data", get)


def _add_players(world: Iwb, *names: str) -> None:
    """Add players, and wait until the monitor of each has seen its player"""
    for name in names:
        world.add_player(name, setup=False)
    assert wait_until(lambda: world._seen >= set(names))


def test_player_who_left_is_removed(world: Iwb, monkeypatch: pytest.MonkeyPatch):
    """gilesknap/mciwb#205: a player who leaves is forgotten, monitor and all"""
    monkeypatch.setattr(Monitor, "player_missing_backoff", 0.01)
    _add_players(world, "alice", "bob", "carol")
    assert world.player.name == "carol"

    # the default player leaves: the last one added before them takes over
    _leave(monkeypatch, "carol")
    assert wait_until(lambda: world.player.name == "bob")
    assert world.players == ["alice", "bob"]
    assert world.player is world.get_player("bob")
    assert world.signs.player is world.player
    assert world.copier is world.signs.copy
    assert wait_until(lambda: "carol" not in [m.name for m in Monitor.monitors])

    # a player who was not the default leaves: the default stays
    _leave(monkeypatch, "carol", "alice")
    assert wait_until(lambda: world.players == ["bob"])
    assert world.player.name == "bob"

    # the last player leaves: there is no default player
    _leave(monkeypatch, "carol", "alice", "bob")
    assert wait_until(lambda: world._player is None)
    assert world.players == []
    with pytest.raises(AttributeError, match="no player has been added"):
        _ = world.player
    with pytest.raises(AttributeError, match="no player has been added"):
        _ = world.signs
    assert "no players" in repr(world)


def test_missing_player_who_is_online_is_kept(
    world: Iwb, monkeypatch: pytest.MonkeyPatch
):
    """A player in the server's list is respawning, not gone"""
    monkeypatch.setattr(Monitor, "player_missing_backoff", 0.01)
    # the mock server lists this one player as online
    _add_players(world, ENTITY_NAME)
    polls = []
    monkeypatch.setattr(Signs, "poll", lambda self: polls.append(1) or _left(self))

    assert wait_until(lambda: len(polls) > 2)
    assert world.players == [ENTITY_NAME]


def test_player_never_seen_is_kept(world: Iwb, monkeypatch: pytest.MonkeyPatch):
    """A player added before they join the game is waited for"""
    monkeypatch.setattr(Monitor, "player_missing_backoff", 0.01)
    polls = []
    monkeypatch.setattr(Signs, "poll", lambda self: polls.append(1) or _left(self))
    world.add_player("bob", setup=False)

    assert wait_until(lambda: len(polls) > 2)
    assert world.players == ["bob"]


def _left(signs: Signs) -> None:
    raise PlayerNotInWorldError(f"player {signs.player.name} left")


def test_remove_player(world: Iwb):
    world.add_player("alice", setup=False)
    world.remove_player("alice")
    assert world.players == []
    with pytest.raises(KeyError):
        world.remove_player("alice")


def test_player_added_again_is_the_most_recent(world: Iwb):
    """remove_player hands the default to the player added most recently"""
    for name in ("alice", "bob", "carol"):
        world.add_player(name, setup=False)
    world.add_player("alice", me=False, setup=False)
    assert wait_until(lambda: [m.name for m in Monitor.monitors].count("alice") == 1)
    world.remove_player("carol")
    assert world.player.name == "alice"


def test_default_player_added_again(world: Iwb):
    """the default player added again is not left as a stale default"""
    world.add_player("alice", setup=False)
    world.add_player("alice", me=False, setup=False)
    assert world.player is world.get_player("alice")
    world.remove_player("alice")
    assert world._player is None


def test_add_player_not_a_real_player(
    world: Iwb, mock_client: MockClient, monkeypatch: pytest.MonkeyPatch
):
    """
    a named entity standing in for a player cannot be given items, but is
    still monitored for sign commands
    """

    def give(self, target: str, item: str):
        raise NoPlayerFound()

    # patch the class, as Iwb uses its own MockClient
    monkeypatch.setattr(MockClient, "give", give)
    world.add_player(ENTITY_NAME)

    assert world.players == [ENTITY_NAME]
    assert world.player is world.get_player(ENTITY_NAME)


def test_add_player_not_found_warning(
    world: Iwb,
    mock_client: MockClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """mcipc's NoPlayerFound has no message, so the warning supplies a reason"""

    def give(self, target: str, item: str):
        raise NoPlayerFound()

    # patch the class, as Iwb uses its own MockClient
    monkeypatch.setattr(MockClient, "give", give)
    world.add_player("bob", setup=False)

    assert (
        "could not set up or give signs to bob, player not found in the world"
        in caplog.text
    )


@pytest.fixture()
def default_world(
    mock_client: MockClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """An Iwb that thinks it is connected to the default mciwb server"""
    monkeypatch.setattr(mciwb.iwb, "Client", MockClient)
    monkeypatch.setattr(mciwb.iwb, "def_port", mock_client.port)
    monkeypatch.setattr(mciwb.iwb, "default_server_folder", tmp_path / "server")
    monkeypatch.setattr(mciwb.iwb, "backup_folder_default", tmp_path / "backups")

    def make() -> Iwb:
        return Iwb(mock_client.host, mock_client.port, "pass")

    yield make
    Monitor.stop_all()


def test_backup_no_world(default_world, caplog: pytest.LogCaptureFixture):
    """With no world in the default server folder, backups are disabled"""
    world = default_world()
    assert "backups disabled" in caplog.text

    caplog.clear()
    world.backup()
    assert "no backup available" in caplog.text


def test_backup_default_server(default_world, tmp_path: Path):
    world_folder = tmp_path / "server" / "world"
    world_folder.mkdir(parents=True)
    (world_folder / "level.dat").write_text("level")

    world = default_world()
    world.backup(name="saved")

    assert (tmp_path / "backups" / "saved.zip").exists()


def test_save_load(world: Iwb, mock_client: MockClient, tmp_path: Path):
    file = tmp_path / "blocks.json"
    mock_client.setblock(Vec3(0, 0, 0), Item.STONE)
    mock_client.setblock(Vec3(1, 1, 1), Item.GLASS)
    world.save(file, Volume.from_corners(Vec3(0, 0, 0), Vec3(1, 1, 1)))

    world.add_player(ENTITY_NAME)
    world.load(file, Vec3(10, 0, 0), Anchor3.BOTTOM_NW)

    assert mock_client.getblock(Vec3(10, 0, 0)) == Item.STONE
    assert mock_client.getblock(Vec3(11, 1, 1)) == Item.GLASS
    # the copy buffer is now the loaded blocks
    vol = world.copier.to_volume()
    assert vol.start == Vec3(10, 0, 0)
    assert vol.end == Vec3(11, 1, 1)
    assert world.copier.paste_pos == Vec3(10, 0, 0)


def test_load_with_no_player(world: Iwb, mock_client: MockClient, tmp_path: Path):
    """loading at a given position needs no player, as the demos do"""
    file = tmp_path / "blocks.json"
    mock_client.setblock(Vec3(0, 0, 0), Item.STONE)
    world.save(file, Volume.from_corners(Vec3(0, 0, 0), Vec3(1, 1, 1)))

    world.load(file, Vec3(10, 0, 0), Anchor3.BOTTOM_NW)

    assert mock_client.getblock(Vec3(10, 0, 0)) == Item.STONE


def test_save_load_need_copy_buffer(world: Iwb, tmp_path: Path):
    with pytest.raises(ValueError, match="copy buffer"):
        world.save(tmp_path / "blocks.json")
    with pytest.raises(ValueError, match="copy buffer"):
        world.load(tmp_path / "blocks.json")


def test_wall_maker(world: Iwb, mock_client: MockClient):
    world.add_player(ENTITY_NAME)
    maker = WallMaker()

    assert {WallMaker.start, WallMaker.end} <= set(world.signs.signs)
    world.signs.do_action(WallMaker.start, Vec3(0, 0, 0), Vec3(0, 5, 0))
    world.signs.do_action(WallMaker.end, Vec3(2, 0, 0), Vec3(0, 5, 0))
    assert mock_client.getblock(Vec3(2, 3, 0)) == Item.STONE

    maker.remove()
    assert WallMaker.start not in world.signs.signs


def test_scan_and_render_rcon(world: Iwb, mock_client: MockClient, tmp_path: Path):
    """with no world folder, blocks are read over RCON"""
    mock_client.setblock(Vec3(1, 1, 1), Item.GOLD_BLOCK)
    assert world.world_folder is None

    grid = world.scan(Vec3(0, 0, 0), Vec3(2, 2, 2))
    assert grid.counts() == {"minecraft:gold_block": 1}

    file = tmp_path / "render.png"
    grid = world.render(Vec3(2, 2, 2), Vec3(0, 0, 0), file, views=["top"])
    assert grid.origin == Vec3(0, 0, 0)
    assert file.exists()

    # one view may be given as a bare name
    one = tmp_path / "one.png"
    world.render(Vec3(2, 2, 2), Vec3(0, 0, 0), one, views="top")
    with Image.open(one) as a, Image.open(file) as b:
        assert a.size == b.size


def test_scan_default_server(default_world, mock_client: MockClient, tmp_path: Path):
    """the default server's world is read from its files"""
    world_folder = write_world(
        tmp_path / "server" / "world", {(1, 2, 3): "minecraft:gold_block"}
    )
    world = default_world()
    assert world.world_folder == world_folder

    grid = world.scan(Vec3(0, 2, 3), Vec3(2, 2, 3))

    assert grid[Vec3(1, 2, 3)] == "minecraft:gold_block"
    assert "save-all flush" in mock_client.commands


def test_scan_mciwb_server_other_port(
    default_world, mock_client: MockClient, monkeypatch: pytest.MonkeyPatch, tmp_path
):
    """mciwb start --port N still uses the default folder: find it by its port"""
    monkeypatch.setattr(mciwb.iwb, "def_port", mock_client.port + 100)
    world_folder = write_world(
        tmp_path / "server" / "world", {(1, 2, 3): "minecraft:gold_block"}
    )
    assert default_world().world_folder is None

    properties = tmp_path / "server" / "server.properties"
    properties.write_text(f"motd=hi\nrcon.port={mock_client.port}\n")
    world = default_world()
    assert world.world_folder == world_folder

    grid = world.scan(Vec3(0, 2, 3), Vec3(2, 2, 3))
    assert grid[Vec3(1, 2, 3)] == "minecraft:gold_block"
    assert "save-all flush" in mock_client.commands


def test_save_load_schematic(world: Iwb, mock_client: MockClient, tmp_path: Path):
    file = tmp_path / "blocks.schem"
    stairs = "minecraft:oak_stairs[facing=east,half=bottom,shape=straight]"
    mock_client.setblock(Vec3(0, 0, 0), stairs)
    mock_client.setblock(Vec3(1, 1, 1), Item.GLASS)
    world.save(file, Volume.from_corners(Vec3(0, 0, 0), Vec3(1, 1, 1)))

    world.add_player(ENTITY_NAME)
    world.load(file, Vec3(10, 0, 0), Anchor3.BOTTOM_NW)

    assert mock_client.state_at(Vec3(10, 0, 0)) == stairs
    assert mock_client.getblock(Vec3(11, 1, 1)) == Item.GLASS
    vol = world.copier.to_volume()
    assert (vol.start, vol.end) == (Vec3(10, 0, 0), Vec3(11, 1, 1))


def test_failed_connection_does_not_become_the_world(
    world: Iwb, monkeypatch: pytest.MonkeyPatch
):
    class NoServer(MockClient):
        def connect(self, retry=True):
            raise ConnectionRefusedError("nothing is listening")

    monkeypatch.setattr(mciwb.iwb, "Client", NoServer)

    with pytest.raises(ConnectionRefusedError):
        Iwb("localhost", 1, "pass")

    assert get_world() is world
