"""Shared fixtures for the Warcraft Logs test suite."""

import json
import os
import uuid
from unittest.mock import MagicMock

import pytest

from warcraftlogs_client.models import (
    ConsumableUsage,
    DispelUsage,
    DPSPerformance,
    EncounterPerformance,
    EncounterSummary,
    HealerPerformance,
    PlayerIdentity,
    RaidAnalysis,
    RaidComposition,
    RaidMetadata,
    ResourceUsage,
    SpellUsage,
    TankPerformance,
)


@pytest.fixture(autouse=True)
def isolated_profiles(tmp_path, monkeypatch):
    """No test reads or writes the real desktop's saved raid profiles or main and alts."""
    from wcl_core import paths

    monkeypatch.setattr(paths, "get_profiles_path", lambda: tmp_path / "profiles.json")
    monkeypatch.setattr(paths, "get_my_characters_path", lambda: tmp_path / "my_characters.json")


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """No test reads the real desktop's config.json: which game it names decides which stored raids a desktop
    context lists. Tests start with none (WoW Forever); ``desktop_game`` writes one naming a game."""
    from wcl_core import paths

    monkeypatch.setattr(paths, "get_config_path", lambda: tmp_path / "config.json")


@pytest.fixture
def desktop_game(tmp_path):
    """Write a config.json on a game's site, so desktop contexts list that game's raids: ``desktop_game("fresh")``."""
    import json

    from wcl_core.game_version import api_url_for

    def write(game_version: str) -> None:
        config = {"client_id": "id", "client_secret": "secret", "wcl_api_url": api_url_for(game_version)}
        (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")

    return write


@pytest.fixture(autouse=True)
def reset_global_state():
    """Reset singletons between tests."""
    import warcraftlogs_client.config as cfg
    import warcraftlogs_client.spell_manager as sm

    sm._spell_manager = None
    cfg._config_manager = None
    yield
    sm._spell_manager = None
    cfg._config_manager = None


@pytest.fixture
def sample_raid_metadata():
    return RaidMetadata(
        report_id="abc123",
        title="Karazhan Clear",
        owner="TestGuild",
        start_time=1_700_000_000_000,
        end_time=1_700_003_600_000,
    )


@pytest.fixture
def sample_healer_performance():
    return HealerPerformance(
        name="HolyPriest",
        player_class="Priest",
        source_id=1,
        total_healing=500_000,
        total_overhealing=100_000,
        spells=[
            SpellUsage(spell_id=2060, spell_name="Greater Heal", casts=50, total_amount=300_000),
            SpellUsage(spell_id=139, spell_name="Renew", casts=80, total_amount=200_000),
        ],
        dispels=[DispelUsage(spell_name="Dispel Magic", casts=12)],
        resources=[ResourceUsage(name="Super Mana Potion", count=3)],
        fear_ward_casts=5,
    )


@pytest.fixture
def sample_tank_performance():
    return TankPerformance(
        name="TankWarrior",
        player_class="Warrior",
        source_id=2,
        total_damage_taken=800_000,
        total_mitigated=600_000,
        damage_taken_breakdown=[
            SpellUsage(spell_id=1, spell_name="Melee", casts=200),
        ],
        abilities_used=[
            SpellUsage(spell_id=6572, spell_name="Revenge", casts=45),
        ],
    )


@pytest.fixture
def sample_dps_performance():
    return DPSPerformance(
        name="StabbyRogue",
        player_class="Rogue",
        source_id=3,
        role="melee",
        total_damage=400_000,
        abilities=[
            SpellUsage(spell_id=1, spell_name="Melee", casts=300, total_amount=200_000),
            SpellUsage(spell_id=26862, spell_name="Sinister Strike", casts=120, total_amount=150_000),
        ],
    )


@pytest.fixture
def sample_composition():
    return RaidComposition(
        tanks=[PlayerIdentity(name="TankWarrior", player_class="Warrior", source_id=2, role="tank")],
        healers=[PlayerIdentity(name="HolyPriest", player_class="Priest", source_id=1, role="healer")],
        melee=[PlayerIdentity(name="StabbyRogue", player_class="Rogue", source_id=3, role="melee")],
        ranged=[PlayerIdentity(name="FrostMage", player_class="Mage", source_id=4, role="ranged")],
    )


@pytest.fixture
def sample_raid_analysis(
    sample_raid_metadata, sample_composition, sample_healer_performance, sample_tank_performance, sample_dps_performance
):
    return RaidAnalysis(
        metadata=sample_raid_metadata,
        composition=sample_composition,
        healers=[sample_healer_performance],
        tanks=[sample_tank_performance],
        dps=[sample_dps_performance],
        consumables=[
            ConsumableUsage(
                player_name="HolyPriest",
                player_role="healer",
                report_id="abc123",
                consumable_name="Super Mana Potion",
                count=3,
                timestamps=[60_000, 180_000, 300_000],
            ),
        ],
    )


@pytest.fixture
def sample_encounter_summary():
    return EncounterSummary(
        encounter_id=658,
        name="Attumen the Huntsman",
        start_time=12000,
        end_time=180000,
        duration_ms=168000,
        players=[
            EncounterPerformance(
                name="StabbyRogue",
                player_class="Rogue",
                source_id=3,
                role="melee",
                total_damage=150_000,
                total_healing=0,
                total_damage_taken=20_000,
            ),
            EncounterPerformance(
                name="HolyPriest",
                player_class="Priest",
                source_id=1,
                role="healer",
                total_damage=5_000,
                total_healing=120_000,
                total_damage_taken=15_000,
            ),
            EncounterPerformance(
                name="TankWarrior",
                player_class="Warrior",
                source_id=2,
                role="tank",
                total_damage=30_000,
                total_healing=0,
                total_damage_taken=200_000,
            ),
        ],
    )


@pytest.fixture
def sample_master_actors():
    return [
        {"name": "TankWarrior", "id": 2, "type": "Player", "subType": "Warrior"},
        {"name": "HolyPriest", "id": 1, "type": "Player", "subType": "Priest"},
        {"name": "StabbyRogue", "id": 3, "type": "Player", "subType": "Rogue"},
        {"name": "FrostMage", "id": 4, "type": "Player", "subType": "Mage"},
        {"name": "ShadowLock", "id": 5, "type": "Player", "subType": "Warlock"},
        {"name": "BoomDruid", "id": 6, "type": "Player", "subType": "Druid"},
        {"name": "Onyxia", "id": 100, "type": "NPC", "subType": "Boss"},
    ]


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.run_query.return_value = {"data": {"reportData": {"report": {}}}}
    client.get_healing_data.return_value = []
    client.get_damage_taken_data.return_value = []
    client.get_damage_done_data.return_value = []
    client.get_cast_events_paginated.return_value = []
    client.get_buffs_table.return_value = {"data": {"auras": []}}
    client.get_cast_table.return_value = []
    client.get_damage_taken_table.return_value = []
    client.get_damage_done_table.return_value = []
    client.get_master_data.return_value = []
    client.get_fights.return_value = []
    client.get_encounter_table.return_value = []
    client.get_debuffs_table.return_value = {"data": {"auras": []}}
    return client


@pytest.fixture
def db(tmp_path):
    from warcraftlogs_client.database import PerformanceDB

    db_path = str(tmp_path / "test.db")
    with PerformanceDB(db_path) as database:
        yield database


@pytest.fixture
def config_file(tmp_path):
    cfg = {
        "client_id": "test_id",
        "client_secret": "test_secret",
        "report_id": "test_report",
        "guild_id": 12345,
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(cfg))
    return str(path)


@pytest.fixture
def build_analysis():
    """Factory fixture for building RaidAnalysis objects with sensible defaults.

    Override only the fields you care about in each test.
    """

    def _build(
        report_id="test_report",
        title="Test Raid",
        owner="TestGuild",
        start_time=1_700_000_000_000,
        end_time=1_700_003_600_000,
        healer_name="HolyPriest",
        healer_class="Priest",
        healer_healing=500_000,
        healer_overhealing=100_000,
        tank_name="TankWarrior",
        tank_class="Warrior",
        tank_damage_taken=800_000,
        tank_mitigated=600_000,
        dps_name="StabbyRogue",
        dps_class="Rogue",
        dps_damage=400_000,
        dps_role="melee",
        consumables=None,
        encounters=None,
    ):
        metadata = RaidMetadata(
            report_id=report_id,
            title=title,
            owner=owner,
            start_time=start_time,
            end_time=end_time,
        )
        composition = RaidComposition(
            tanks=[PlayerIdentity(name=tank_name, player_class=tank_class, source_id=2, role="tank")],
            healers=[PlayerIdentity(name=healer_name, player_class=healer_class, source_id=1, role="healer")],
            melee=[PlayerIdentity(name=dps_name, player_class=dps_class, source_id=3, role=dps_role)]
            if dps_role == "melee"
            else [],
            ranged=[PlayerIdentity(name=dps_name, player_class=dps_class, source_id=3, role=dps_role)]
            if dps_role == "ranged"
            else [],
        )
        return RaidAnalysis(
            metadata=metadata,
            composition=composition,
            healers=[
                HealerPerformance(
                    name=healer_name,
                    player_class=healer_class,
                    source_id=1,
                    total_healing=healer_healing,
                    total_overhealing=healer_overhealing,
                    spells=[SpellUsage(spell_id=2060, spell_name="Greater Heal", casts=50, total_amount=300_000)],
                    dispels=[],
                    resources=[],
                    fear_ward_casts=0,
                )
            ],
            tanks=[
                TankPerformance(
                    name=tank_name,
                    player_class=tank_class,
                    source_id=2,
                    total_damage_taken=tank_damage_taken,
                    total_mitigated=tank_mitigated,
                    damage_taken_breakdown=[],
                    abilities_used=[],
                )
            ],
            dps=[
                DPSPerformance(
                    name=dps_name,
                    player_class=dps_class,
                    source_id=3,
                    role=dps_role,
                    total_damage=dps_damage,
                    abilities=[],
                )
            ],
            consumables=consumables or [],
            encounters=encounters or [],
        )

    return _build


# ── Postgres (wcl-store) ──

PG_URL_ENV = "WCL_STORE_TEST_DATABASE_URL"


@pytest.fixture(scope="session")
def pg_engine():
    """Engine on a fresh Postgres schema migrated to head, dropped afterwards.

    Skips unless $WCL_STORE_TEST_DATABASE_URL names a server and the ``postgres`` extra is installed.
    """
    url = os.environ.get(PG_URL_ENV)
    if not url:
        pytest.skip(f"Postgres backend not tested: set {PG_URL_ENV} to a Postgres URL to run it")
    for module in ("sqlalchemy", "psycopg", "alembic"):
        pytest.importorskip(module, reason=f"Postgres backend not tested: {module} missing, install .[postgres]")
    from wcl_store.postgres import make_engine, upgrade

    schema = f"wcl_store_test_{uuid.uuid4().hex[:12]}"
    admin = make_engine(url)
    with admin.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = make_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        upgrade(engine)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


@pytest.fixture
def pg_empty_engine(pg_engine):
    """``pg_engine`` with every table emptied."""
    from wcl_store.postgres.schema import metadata

    names = ", ".join(f'"{t.name}"' for t in metadata.sorted_tables)
    with pg_engine.begin() as conn:
        conn.exec_driver_sql(f"TRUNCATE {names} RESTART IDENTITY CASCADE")
    return pg_engine
