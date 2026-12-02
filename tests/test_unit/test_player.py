from mciwb.imports import Vec3, Volume
from mciwb.player import Player
from tests.conftest import ENTITY_NAME


def test_players_in(mock_client):
    """
    verify that the players_in function returns a list of players
    """
    v = Volume.from_corners(Vec3(-10, -60, -10), Vec3(10, -60, 10))
    players = Player.players_in(v)
    assert len(players) == 1
    assert players[0] == ENTITY_NAME

    v = Volume.from_corners(Vec3(3, 3, 3), Vec3(10, 10, 10))
    players = Player.players_in(v)
    assert len(players) == 0


def test_name_of_more_than_one_word(mock_client, monkeypatch):
    """gilesknap/mciwb#207: the name is quoted in the entity selector"""
    asked = []
    data = mock_client.data

    class Data:
        def get(self, entity=None, path=None):
            asked.append(entity)
            return data.get(entity=entity, path=path)

    monkeypatch.setattr(type(mock_client), "data", Data())

    assert Player("Old Bob").pos == Vec3(0, -60, 0)
    assert asked == ['@e[name="Old Bob",limit=1]']


def test_player_in(mock_client, minecraft_player: Player):
    """
    verify that the player_in function returns True if the player is in the volume
    """
    v = Volume.from_corners(Vec3(-10, -1, -10), Vec3(10, -60, 10))
    assert minecraft_player.player_in(v)

    v = Volume.from_corners(Vec3(3, 3, 3), Vec3(10, -60, 10))
    assert not minecraft_player.player_in(v)


def test_players_in_widens_every_axis(mock_client):
    """the tolerance of 2 blocks applies to x, y and z (the player is at 0, -60, 0)"""
    for corner in (Vec3(2, -60, 0), Vec3(0, -58, 0), Vec3(0, -62, 0), Vec3(0, -60, -2)):
        assert Player.players_in(Volume.from_corners(corner, corner)) == [ENTITY_NAME]
    for corner in (Vec3(3, -60, 0), Vec3(0, -57, 0), Vec3(0, -60, 3)):
        assert Player.players_in(Volume.from_corners(corner, corner)) == []
