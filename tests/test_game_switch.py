"""WoW Forever is the default game; the game toggle switches to Classic Era or TBC Anniversary (``wcl_app.game``)."""

from __future__ import annotations

import json

import pytest
from wcl_app.context import AppContext
from wcl_app.game import GameChoice, GameService, remember_guild
from wcl_app.onboarding import GuildMatch, JsonConfigStore, MemoryConfigStore, OnboardingService, SetupError
from wcl_app.player_page import character_page_url
from wcl_app.profiles import JsonProfileStore, Profile, ProfileService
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


class TestUpgradingAnExistingInstall:
    """Before Forever was the default, a config naming no site meant Anniversary, and setup left the URL out."""

    def test_an_old_config_with_a_guild_and_no_site_stays_on_anniversary(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text(json.dumps({"client_id": "id", "client_secret": "s", "guild_id": 774065}), encoding="utf-8")
        assert ConfigManager(str(path)).load().wcl_api_url == FRESH_API
        assert GameService(JsonConfigStore(path)).configured() == FRESH
        assert OnboardingService(JsonConfigStore(path)).site() == FRESH

    def test_a_new_config_without_a_guild_is_on_forever(self):
        assert GameService(MemoryConfigStore({"guild_id": 0})).configured() == FOREVER

    def test_setup_writes_the_guilds_site_even_when_it_is_the_default(self):
        store = MemoryConfigStore({"guild_id": 0})
        OnboardingService(store).save("abc", "xyz", GuildMatch(42, "Forever Toads", "Ironforge", "eu", FOREVER))
        assert store.config["wcl_api_url"] == FOREVER_API


class TestEachGameKeepsItsOwnGuildEverywhere:
    def test_setup_moving_the_guild_to_another_game_keeps_the_one_left_for_the_toggle(self):
        store = MemoryConfigStore({"wcl_api_url": FRESH_API, "guild_id": 7, "guild_name": "Toads"})
        OnboardingService(store).save("abc", "xyz", GuildMatch(42, "Forever Toads", "Ironforge", "eu", FOREVER))
        assert store.config["game_guilds"][FRESH]["guild_id"] == 7

        GameService(store).switch(FRESH)
        assert (store.config["guild_id"], store.config["guild_name"]) == (7, "Toads")
        assert store.config["game_guilds"][FOREVER]["guild_id"] == 42

    def test_remember_guild_keeps_nothing_when_the_game_stays(self):
        assert remember_guild({"wcl_api_url": FRESH_API, "guild_id": 7}, FRESH_API) == {}

    def test_each_games_default_report_switches_with_it(self):
        store = MemoryConfigStore({"wcl_api_url": FRESH_API, "guild_id": 7, "report_id": "TbcReport0000000"})
        GameService(store).switch(FOREVER)
        assert store.config["report_id"] == ""
        GameService(store).switch(FRESH)
        assert store.config["report_id"] == "TbcReport0000000"

    def test_a_profile_on_another_game_imports_that_games_guild_not_the_toggles(self):
        config = {"wcl_api_url": FOREVER_API, "guild_id": 42, "game_guilds": {FRESH: {"guild_id": 7}}}
        ctx = AppContext(config=config)
        assert ctx.guild_id == 42
        ctx.use_profile(Profile(slug="tbc", name="TBC", game_version=FRESH))
        assert ctx.guild_id == 7
        ctx.use_profile(Profile(slug="era", name="Era", game_version=CLASSIC))  # no guild kept there
        assert ctx.guild_id is None
        ctx.use_profile(Profile(slug="forever", name="Forever", game_version=FOREVER))
        assert ctx.guild_id == 42
        ctx.use_profile(Profile(slug="own", name="Own", game_version=FRESH, guild_id=3))
        assert ctx.guild_id == 3

    def test_game_guilds_survive_loading_config_json(self, tmp_path):
        path = tmp_path / "config.json"
        GameService(JsonConfigStore(path)).store.update({"client_id": "id", "client_secret": "s"})
        GameService(JsonConfigStore(path)).switch(FRESH)
        loaded = AppContext.from_config_file(str(path)).config
        assert loaded["game_guilds"][FOREVER]["guild_id"] == 0
        assert loaded["untagged_raids_api_url"] == FOREVER_API


class TestSwitchingKeepsOtherStateApart:
    def test_raids_stored_before_eras_keep_the_site_they_came_from(self, tmp_path, sample_raid_analysis):
        from wcl_app.profiles import JsonProfileStore, ProfileService
        from wcl_core.models import RaidMetadata

        from warcraftlogs_client.database import PerformanceDB

        db_path = str(tmp_path / "t.db")
        sample_raid_analysis.metadata = RaidMetadata(
            "KaraKaraKaraKara", "Kara", "Us", 1_700_000_000_000, zone="Karazhan"
        )
        with PerformanceDB(db_path) as db:
            db.import_raid(sample_raid_analysis)
        config = {"wcl_api_url": FRESH_API, "guild_id": 7}
        ctx = AppContext(config=dict(config), db_path=db_path)
        GameService(MemoryConfigStore(config), ctx).switch(FOREVER)  # before any backfill

        ProfileService(JsonProfileStore(tmp_path / "profiles.json"), ctx).backfill_eras()
        with PerformanceDB(db_path) as db:
            (row,) = db.get_raids_by_source("guild")
        assert row["game_version"] == FRESH

    def test_cached_responses_are_kept_per_site(self, tmp_path, monkeypatch):
        from unittest.mock import MagicMock, patch

        from wcl_core import cache
        from wcl_core.client import WarcraftLogsClient

        monkeypatch.setattr(cache, "QUERY_CACHE_DIR", str(tmp_path))

        def reply(title):
            response = MagicMock(status_code=200)
            response.json.return_value = {
                "data": {"reportData": {"report": {"title": title, "owner": {"name": "o"}, "startTime": 1}}}
            }
            return response

        tokens = MagicMock()
        tokens.get_token.return_value = "t"
        tbc = WarcraftLogsClient(tokens, api_url=FRESH_API)
        forever = WarcraftLogsClient(tokens, api_url=FOREVER_API)
        with patch("wcl_core.http.requests.post", side_effect=[reply("TBC raid"), reply("Forever raid")]) as post:
            assert tbc.get_report_metadata("SameCodeSameCode").title == "TBC raid"
            assert forever.get_report_metadata("SameCodeSameCode").title == "Forever raid"
            assert tbc.get_report_metadata("SameCodeSameCode").title == "TBC raid"  # from the cache
        assert post.call_count == 2

    def test_a_profile_naming_only_an_api_url_locks_the_toggle(self):
        ctx = AppContext(config={"wcl_api_url": FOREVER_API})
        ctx.use_profile(Profile(slug="mirror", name="Mirror", wcl_api_url=CLASSIC_API))
        service = GameService(MemoryConfigStore({"wcl_api_url": FOREVER_API}), ctx)
        assert service.locked_by() == "Mirror" and service.current() == CLASSIC


class TestStoredRaidsFollowTheGame:
    """On the desktop the raid lists show the toggled game's raids only, not every game's mixed together."""

    @staticmethod
    def _desktop(tmp_path, monkeypatch, config, raids):
        """A desktop context on a config.json and a database holding one raid per (code, game version)."""
        from wcl_core import paths
        from wcl_core.models import RaidAnalysis, RaidComposition, RaidMetadata

        from warcraftlogs_client.database import PerformanceDB

        path = tmp_path / "config.json"
        path.write_text(json.dumps({"client_id": "id", "client_secret": "secret", **config}), encoding="utf-8")
        monkeypatch.setattr(paths, "get_config_path", lambda: path)
        db_path = str(tmp_path / "t.db")
        with PerformanceDB(db_path) as db:
            for day, (code, version) in enumerate(raids.items()):
                start = 1_700_000_000_000 + day * 86_400_000
                expansion = "The Burning Crusade" if version else None  # a tagged raid has both
                metadata = RaidMetadata(
                    code, code, "Us", start, zone="Karazhan", game_version=version, expansion=expansion
                )
                db.import_raid(RaidAnalysis(metadata=metadata, composition=RaidComposition()))
        return path, db_path

    RAIDS = {"ForeverRaid00000A": FOREVER, "FreshRaid0000000A": FRESH, "LegacyRaid000000A": None}

    @staticmethod
    def _listed(ctx):
        from wcl_app.raids import RaidService

        return {r["report_id"] for r in RaidService(ctx).list_raids()}

    def test_the_desktop_lists_only_the_configured_games_raids(self, tmp_path, monkeypatch):
        path, db_path = self._desktop(tmp_path, monkeypatch, {"wcl_api_url": FOREVER_API}, self.RAIDS)
        ctx = AppContext.desktop(str(path), db_path)

        assert ctx.game_version == FOREVER
        # A raid stored before games were tagged is in every game until it is tagged.
        assert self._listed(ctx) == {"ForeverRaid00000A", "LegacyRaid000000A"}

    def test_switching_game_switches_the_raids_listed(self, tmp_path, monkeypatch):
        path, db_path = self._desktop(tmp_path, monkeypatch, {"wcl_api_url": FRESH_API, "guild_id": 7}, self.RAIDS)
        ctx = AppContext.desktop(str(path), db_path)
        ProfileService(JsonProfileStore(tmp_path / "profiles.json"), ctx).tag_untagged_raids()
        assert self._listed(ctx) == {"FreshRaid0000000A", "LegacyRaid000000A"}  # the legacy raid came from here

        GameService(JsonConfigStore(path), ctx).switch(FOREVER)
        assert self._listed(ctx) == {"ForeverRaid00000A"}
        # A view that builds its own database-only context reads the same game from config.json.
        assert self._listed(AppContext.desktop(db_path=db_path, with_config=False)) == {"ForeverRaid00000A"}

    def test_an_old_tbc_install_keeps_its_raids_on_anniversary(self, tmp_path, monkeypatch):
        # No site named, but a guild: set up when Anniversary was the default.
        path, db_path = self._desktop(tmp_path, monkeypatch, {"guild_id": 7}, self.RAIDS)
        ctx = AppContext.desktop(str(path), db_path)
        assert ProfileService(JsonProfileStore(tmp_path / "profiles.json"), ctx).tag_untagged_raids() == 1

        assert ctx.game_version == FRESH
        assert self._listed(ctx) == {"FreshRaid0000000A", "LegacyRaid000000A"}

    def test_untagged_raids_stay_untagged_when_their_site_is_unknown(self, tmp_path, monkeypatch):
        _, db_path = self._desktop(tmp_path, monkeypatch, {}, self.RAIDS)
        ctx = AppContext.desktop(db_path=db_path, with_config=False)  # config.json did not load: no site to go by
        assert ProfileService(JsonProfileStore(tmp_path / "profiles.json"), ctx).tag_untagged_raids() == 0
        assert "LegacyRaid000000A" in self._listed(ctx)

    def test_a_profile_keeps_its_own_game_and_one_without_follows_the_toggle(self, tmp_path, monkeypatch):
        path, db_path = self._desktop(tmp_path, monkeypatch, {"wcl_api_url": FOREVER_API}, self.RAIDS)
        ctx = AppContext.desktop(str(path), db_path)

        ctx.use_profile(Profile(slug="tbc", name="TBC", game_version=FRESH))
        assert ctx.game_version == FRESH and ctx.scope.game_versions == (FRESH,)
        ctx.use_profile(Profile(slug="kara", name="Kara", zones=("Karazhan",)))
        assert ctx.scope.game_versions == (FOREVER,) and ctx.scope.zones == ("Karazhan",)

    def test_a_context_built_by_hand_or_headless_is_not_split_by_game(self):
        ctx = AppContext(config={"wcl_api_url": FRESH_API})
        assert ctx.game_version is None and ctx.scope is None
        headless = AppContext.headless(client=object(), storage=lambda: None)  # type: ignore[arg-type]
        assert headless.game_version is None and headless.scope is None
