"""The ``game`` command and Forever names on the command line."""

from __future__ import annotations

import pytest
from wcl_app.context import AppContext
from wcl_app.game import GameService
from wcl_app.onboarding import MemoryConfigStore
from wcl_app.profiles import Profile

from warcraftlogs_client import cli

FOREVER_API = "https://forever.warcraftlogs.com/api/v2/client"


@pytest.fixture
def game(monkeypatch):
    ctx = AppContext(config={})
    service = GameService(MemoryConfigStore({"guild_id": 5, "wcl_api_url": FOREVER_API}), ctx)
    monkeypatch.setattr(cli, "_game_service", lambda: service)
    return service


def _run(monkeypatch, *argv: str) -> int:
    monkeypatch.setattr("sys.argv", ["warcraftlogs", "game", *argv])
    return cli.main()


def test_game_shows_forever_by_default(game, monkeypatch, capsys):
    assert _run(monkeypatch) == 0
    out = capsys.readouterr().out
    assert "Game: WoW Forever" in out and "game tbc" in out


def test_game_tbc_switches_to_the_anniversary_site_once(game, monkeypatch, capsys):
    assert _run(monkeypatch, "tbc") == 0
    assert "Imports now come from TBC Anniversary." in capsys.readouterr().out
    assert game.store.read()["wcl_api_url"] == "https://fresh.warcraftlogs.com/api/v2/client"
    assert _run(monkeypatch, "tbc") == 0
    assert "Already on TBC Anniversary." in capsys.readouterr().out
    assert _run(monkeypatch, "forever") == 0
    assert game.store.read()["wcl_api_url"] == FOREVER_API and game.store.read()["guild_id"] == 5


def test_game_says_when_a_profile_names_its_own(game, monkeypatch, capsys):
    game.ctx.use_profile(Profile(slug="classic", name="Classic days", game_version="classic"))
    assert _run(monkeypatch) == 0
    out = capsys.readouterr().out
    assert "Game: Classic Era" in out and "Classic days names its own game" in out


def test_a_forever_name_is_tidied_to_one_space_and_keeps_its_case():
    args = cli.create_parser().parse_args(["history", "  Ada   Stormhide "])
    assert args.character_name == "Ada Stormhide"
    assert cli.create_parser().parse_args(["player", "show", "ada stormhide"]).name == "ada stormhide"


def test_game_under_a_profile_saves_the_choice_and_says_the_profile_keeps_its_own(game, monkeypatch, capsys):
    game.ctx.use_profile(Profile(slug="classic", name="Classic days", game_version="classic"))
    assert _run(monkeypatch, "tbc") == 0
    out = capsys.readouterr().out
    assert "Saved TBC Anniversary as your game; the active profile keeps Classic Era." in out
    assert game.configured() == "fresh"


def test_game_reports_a_config_it_cannot_read(monkeypatch, capsys, tmp_path):
    from wcl_app.onboarding import JsonConfigStore

    broken = tmp_path / "config.json"
    broken.write_text("{nope", encoding="utf-8")
    monkeypatch.setattr(cli, "_game_service", lambda: GameService(JsonConfigStore(broken), AppContext(config={})))
    assert _run(monkeypatch, "tbc") == 1
    assert "Could not read config.json" in capsys.readouterr().out
