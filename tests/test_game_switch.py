"""WoW Forever is the default game; the game toggle switches to Classic Era or TBC Anniversary (``wcl_app.game``)."""

from __future__ import annotations

import json

import pytest
from wcl_app.context import AppContext
from wcl_app.game import GameChoice, GameService
from wcl_app.onboarding import JsonConfigStore, MemoryConfigStore, SetupError
from wcl_app.player_page import character_page_url
from wcl_app.profiles import Profile
from wcl_core.config import AppConfig, ConfigManager
from wcl_core.game_version import (
    CLASSIC,
    DEFAULT_GAME_VERSION,
    DEFAULT_SITE_API_URL,
    FOREVER,
    FRESH,
    GAME_CHOICES,
    SOD,
    game_label,
)

FOREVER_API = "https://forever.warcraftlogs.com/api/v2/client"
FRESH_API = "https://fresh.warcraftlogs.com/api/v2/client"
CLASSIC_API = "https://classic.warcraftlogs.com/api/v2/client"


class TestForeverIsTheDefault:
    def test_the_default_game_is_forever_and_the_toggle_offers_classic_and_tbc(self):
        assert DEFAULT_GAME_VERSION == FOREVER
        assert DEFAULT_SITE_API_URL == FOREVER_API
        assert GAME_CHOICES == ((FOREVER, "WoW Forever"), (CLASSIC, "Classic Era"), (FRESH, "TBC Anniversary"))
        assert game_label(FRESH) == "TBC Anniversary" and game_label(SOD) == SOD
        assert GameService.choices()[0] == GameChoice(FOREVER, "WoW Forever")

    def test_a_config_naming_no_site_imports_from_forever(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text(json.dumps({"client_id": "id", "client_secret": "secret"}), encoding="utf-8")
        assert ConfigManager(str(path)).load().wcl_api_url == FOREVER_API
        assert AppConfig.wcl_api_url == FOREVER_API

    def test_the_template_config_is_on_forever(self):
        from pathlib import Path

        template = json.loads((Path(__file__).parents[1] / "config.example.json").read_text(encoding="utf-8"))
        assert template["wcl_api_url"] == FOREVER_API

    def test_a_context_without_a_site_talks_to_forever(self):
        ctx = AppContext(config={"client_id": "id", "client_secret": "secret"})
        assert ctx.wcl_client.api_url == FOREVER_API
        assert ctx.client_for(None).api_url == FOREVER_API

    def test_a_config_that_names_a_site_keeps_it(self):
        assert GameService(MemoryConfigStore({"wcl_api_url": FRESH_API})).configured() == FRESH
        assert GameService(MemoryConfigStore({})).configured() == FOREVER


class TestSwitchingGame:
    def test_switching_moves_imports_to_the_games_site(self):
        store = MemoryConfigStore({"wcl_api_url": FOREVER_API, "guild_id": 7, "guild_name": "Toads"})
        service = GameService(store)

        assert service.switch(FRESH) is True
        assert store.config["wcl_api_url"] == FRESH_API
        assert service.current() == FRESH and service.label() == "TBC Anniversary"
        assert service.switch(FRESH) is False  # already there: nothing written

    def test_each_game_keeps_its_own_guild(self):
        store = MemoryConfigStore({"wcl_api_url": FRESH_API, "guild_id": 7, "guild_name": "Toads", "guild_server": "S"})
        service = GameService(store)

        service.switch(FOREVER)  # never used: no guild yet, setup or Settings picks one
        assert (store.config["guild_id"], store.config["guild_name"], store.config["guild_server"]) == (0, "", "")
        store.update({"guild_id": 99, "guild_name": "Forever Toads", "guild_server": "F"})

        service.switch(FRESH)  # back: the TBC guild returns
        assert (store.config["guild_id"], store.config["guild_name"]) == (7, "Toads")
        service.switch(FOREVER)
        assert (store.config["guild_id"], store.config["guild_name"]) == (99, "Forever Toads")

    def test_an_unknown_game_is_refused(self):
        with pytest.raises(SetupError, match="Unknown game"):
            GameService(MemoryConfigStore()).switch(SOD)

    def test_switching_rebuilds_the_contexts_client_on_the_new_site(self):
        ctx = AppContext(config={"client_id": "id", "client_secret": "secret", "wcl_api_url": FOREVER_API})
        assert ctx.wcl_client.api_url == FOREVER_API
        GameService(MemoryConfigStore(dict(ctx.config)), ctx).switch(CLASSIC)
        assert ctx.config["wcl_api_url"] == CLASSIC_API
        assert ctx.wcl_client.api_url == CLASSIC_API

    def test_a_profile_naming_its_own_game_wins_and_locks_the_toggle(self):
        ctx = AppContext(config={"wcl_api_url": FOREVER_API})
        service = GameService(MemoryConfigStore({"wcl_api_url": FOREVER_API}), ctx)
        assert service.locked_by() is None

        ctx.use_profile(Profile(slug="tbc", name="TBC", game_version=FRESH))
        assert service.current() == FRESH
        assert service.locked_by() == "TBC"

        ctx.use_profile(Profile(slug="all-eras", name="All eras"))  # no game of its own: the toggle applies
        assert service.current() == FOREVER and service.locked_by() is None

    def test_the_switch_is_saved_in_config_json_with_every_other_setting(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text(json.dumps({"client_id": "id", "guild_id": 3, "wcl_api_url": FOREVER_API}), encoding="utf-8")
        GameService(JsonConfigStore(path)).switch(CLASSIC)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["client_id"] == "id" and saved["wcl_api_url"] == CLASSIC_API
        assert saved["game_guilds"][FOREVER]["guild_id"] == 3


class TestForeverCharacterLinks:
    def test_a_first_name_and_surname_link_to_the_forever_character_page(self):
        url = character_page_url("ada  stormhide", "Spine Shatter", "EU", None)
        assert url == "https://forever.warcraftlogs.com/character/eu/spine-shatter/Ada%20Stormhide"

    def test_the_link_follows_the_site(self):
        assert character_page_url("Hadur", "gehennas", "eu", FRESH_API).startswith("https://fresh.warcraftlogs.com/")
