"""The storage contract (REQ-CORE-STORE-001): every RaidRepository backend passes this module unchanged.

Each test takes the ``repo`` fixture, which runs it once on the SQLite backend (``PerformanceDB``) and once on
the Postgres backend. The Postgres half needs a server: set ``WCL_STORE_TEST_DATABASE_URL`` (for example
``postgresql://postgres@localhost:5432/postgres``) and install ``.[postgres]``; otherwise it is
skipped with the reason shown. Each run works in its own throwaway Postgres schema (``pg_engine`` in
``tests/conftest.py``).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, replace
from typing import Any

import pytest
from wcl_store import RaidRepository, RaidScope, StorageError
from wcl_store.scope import weekday_of
from wcl_store.sqlite import PerformanceDB

from warcraftlogs_client.models import (
    AuraBand,
    AuraUptime,
    BossEvent,
    CancelledCastCorrelation,
    CancelledCastDetail,
    CancelledCastSummary,
    ConsumableUsage,
    DPSPerformance,
    EncounterPerformance,
    EncounterSummary,
    HealerPerformance,
    InterruptUsage,
    NextCastInfo,
    PlayerIdentity,
    RaidAnalysis,
    RaidComposition,
    RaidMetadata,
    SpellUsage,
    TankPerformance,
)

BACKENDS = ["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)]

KARA = "KaraKaraKaraKara"
GRUUL = "GruulGruulGruulG"
REF = "RefRefRefRefRefR"
DATE_RE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
DAY = 86_400_000
T0 = 1_700_000_000_000


# ── Backends ──


@contextmanager
def _open(backend: str, request: pytest.FixtureRequest, tmp_path) -> Iterator[RaidRepository]:
    if backend == "sqlite":
        with PerformanceDB(str(tmp_path / f"contract-{uuid.uuid4().hex[:8]}.db")) as db:
            yield db
    else:
        engine = request.getfixturevalue("pg_empty_engine")  # skips first when Postgres or the extra is missing
        from wcl_store.postgres import PostgresRaidRepository

        with PostgresRaidRepository(engine) as repo:
            yield repo


@pytest.fixture(params=BACKENDS)
def repo(request, tmp_path) -> Iterator[RaidRepository]:
    with _open(request.param, request, tmp_path) as backend:
        yield backend


# ── Test data ──


def _analysis(
    code: str = KARA,
    *,
    start: int = T0,
    title: str = "Karazhan",
    zone: str | None = "Karazhan",
    healer: str = "Holy",
    dps_role: str = "melee",
    overrides_applied: dict[str, str] | None = None,
    game_version: str | None = None,
    expansion: str | None = None,
) -> RaidAnalysis:
    """A raid with a row of every kind the store keeps."""
    fight = EncounterSummary(
        encounter_id=652,
        name="Attumen",
        start_time=10_000,
        end_time=70_000,
        duration_ms=60_000,
        players=[
            EncounterPerformance("Stab", "Rogue", 3, "melee", 90_000, 0, 5_000, 88.5),
            EncounterPerformance(healer, "Priest", 1, "healer", 1_000, 50_000, 2_000, 97.0),
            EncounterPerformance("Tanky", "Warrior", 2, "tank", 20_000, 0, 70_000, 99.0),
        ],
        boss_events=[BossEvent(15_000, "cast", "Shadow Cleave", 29832, "Attumen")],
    )
    second = replace(
        fight, encounter_id=653, name="Moroes", start_time=100_000, end_time=160_000, players=[], boss_events=[]
    )
    return RaidAnalysis(
        metadata=RaidMetadata(
            code, title, "Guildie", start, start + 3_600_000, zone, game_version=game_version, expansion=expansion
        ),
        composition=RaidComposition(
            tanks=[PlayerIdentity("Tanky", "Warrior", 2, "tank")],
            healers=[PlayerIdentity(healer, "Priest", 1, "healer")],
            melee=[PlayerIdentity("Stab", "Rogue", 3, dps_role)] if dps_role == "melee" else [],
            ranged=[PlayerIdentity("Stab", "Rogue", 3, dps_role)] if dps_role != "melee" else [],
        ),
        healers=[
            HealerPerformance(
                healer,
                "Priest",
                1,
                total_healing=500_000,
                total_overhealing=100_000,
                spells=[
                    SpellUsage(2060, "Greater Heal", 50, 300_000),
                    SpellUsage(139, "Renew", 80, 200_000),
                ],
                fear_ward_casts=4,
                active_time_percent=91.25,
            )
        ],
        tanks=[
            TankPerformance(
                "Tanky",
                "Warrior",
                2,
                total_damage_taken=800_000,
                total_mitigated=600_000,
                damage_taken_breakdown=[SpellUsage(1, "Melee", 200)],
                abilities_used=[SpellUsage(6572, "Revenge", 45), SpellUsage(23922, "Shield Slam", 30)],
                active_time_percent=99.5,
            )
        ],
        dps=[
            DPSPerformance(
                "Stab",
                "Rogue",
                3,
                role=dps_role,
                total_damage=400_000,
                abilities=[SpellUsage(26862, "Sinister Strike", 120, 150_000)],
                active_time_percent=88.0,
            )
        ],
        consumables=[
            ConsumableUsage(healer, "healer", code, "Super Mana Potion", 3, [60_000, 180_000, 300_000]),
            ConsumableUsage("Stab", "melee", code, "Haste Potion", 1, []),
        ],
        interrupts=[InterruptUsage("Stab", "Rogue", 3, 38768, "Kick", 2, [20_000, 40_000])],
        cancelled_casts=[
            CancelledCastSummary(
                healer,
                "Priest",
                1,
                total_casts=130,
                cancelled_casts=6,
                cancel_rate=4.6,
                spell_details=[
                    CancelledCastDetail(139, "Renew", 80, 1, 1.25, [30_000]),
                    CancelledCastDetail(
                        2060,
                        "Greater Heal",
                        50,
                        5,
                        10.0,
                        [12_000, 14_000],
                        correlations=[
                            CancelledCastCorrelation(
                                12_000, [BossEvent(12_500, "cast", "Shadow Cleave", 29832, "Attumen", 500)]
                            )
                        ],
                        next_casts=[NextCastInfo(139, "Renew", 12_100), None],
                    ),
                ],
            )
        ],
        aura_uptimes=[AuraUptime(27150, "Sunder Armor", "Attumen", 10_000, 70_000, 83.3, [AuraBand(10_000, 60_000)])],
        totem_uptimes=[AuraUptime(25528, "Strength of Earth", "Moroes", 100_000, 160_000, 50.0, [])],
        encounters=[fight, second],
        role_overrides_applied=overrides_applied or {},
    )


# ── Raids ──


def test_backend_implements_the_protocol(repo):
    assert isinstance(repo, RaidRepository)


def test_import_marks_the_raid_stored(repo):
    assert not repo.is_raid_imported(KARA)
    assert repo.get_raid_source(KARA) is None
    repo.import_raid(_analysis())
    repo.import_raid(_analysis(REF, start=T0 + DAY), source="reference")

    assert repo.is_raid_imported(KARA)
    assert repo.get_raid_source(KARA) == "guild"
    assert repo.get_raid_source(REF) == "reference"
    codes = repo.get_imported_report_codes()
    assert set(codes) == {KARA, REF}
    assert all(DATE_RE.match(v) for v in codes.values())


def test_raid_list_is_guild_raids_newest_first(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY, title="Gruul"))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")

    rows = repo.get_raid_list()
    assert [r["report_id"] for r in rows] == [GRUUL, KARA]
    assert set(rows[0]) == {
        "report_id",
        "title",
        "owner",
        "raid_date",
        "imported_at",
        "zone",
        "game_version",
        "expansion",
    }
    assert rows[0]["title"] == "Gruul" and rows[0]["owner"] == "Guildie"
    assert rows[0]["zone"] == "Karazhan" and rows[0]["game_version"] is None and rows[0]["expansion"] is None
    assert DATE_RE.match(rows[0]["raid_date"]) and DATE_RE.match(rows[0]["imported_at"])
    assert [r["report_id"] for r in repo.get_raid_list(limit=1)] == [GRUUL]


def test_raids_by_source_newest_first_with_zone_size_and_label(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(REF, start=T0 + DAY, title="Ref Kara"), source="reference")
    repo.import_raid(_analysis(GRUUL, start=T0 + 2 * DAY, title="Ref Gruul", zone=None), source="reference")

    refs = repo.get_raids_by_source("reference")
    assert [r["report_id"] for r in refs] == [GRUUL, REF]
    assert set(refs[0]) == {
        "report_id",
        "title",
        "owner",
        "raid_date",
        "imported_at",
        "zone",
        "raid_size",
        "label",
        "game_version",
        "expansion",
    }
    assert refs[1]["zone"] == "Karazhan" and refs[0]["zone"] is None
    assert refs[1]["raid_size"] == 3 and refs[1]["label"] is None
    assert [r["report_id"] for r in repo.get_raids_by_source("guild")] == [KARA]
    assert [r["report_id"] for r in repo.get_raids_by_source("reference", limit=1)] == [GRUUL]


def test_raid_label_is_set_kept_and_cleared(repo):
    repo.import_raid(_analysis(REF), source="reference")
    repo.set_raid_label(REF, "Best in world")
    repo.set_raid_label("unknown0000000000", "ignored")
    repo.import_raid(_analysis(REF), source="reference")  # storing again keeps the label
    assert repo.get_raids_by_source("reference")[0]["label"] == "Best in world"

    repo.set_raid_label(REF, "")
    assert repo.get_raids_by_source("reference")[0]["label"] is None


def test_count_raids_counts_each_source(repo):
    assert repo.count_raids() == 0
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY, title="Gruul"))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")
    repo.import_raid(_analysis(KARA, start=T0))  # storing again adds no raid

    assert repo.count_raids() == 2
    assert repo.count_raids("guild") == 2
    assert repo.count_raids("reference") == 1


# ── Eras and scopes ──

TBC = "The Burning Crusade"
MC = "MoltenCoreMolten"


def test_import_stores_the_era_and_keeps_it_when_stored_again(repo):
    repo.import_raid(_analysis(KARA, game_version="fresh", expansion=TBC))
    repo.import_raid(_analysis(KARA))  # a later import without an era never blanks it
    row = repo.get_raids_by_source("guild")[0]
    assert (row["game_version"], row["expansion"]) == ("fresh", TBC)

    repo.import_raid(_analysis(KARA, game_version="classic", expansion="Classic"))
    row = repo.get_raids_by_source("guild")[0]
    assert (row["game_version"], row["expansion"]) == ("classic", "Classic")


def test_a_stored_raid_reloads_with_its_zone_and_era(repo):
    """The deep dive and report links read a stored raid's site from its metadata."""
    repo.import_raid(_analysis(KARA, game_version="classic", expansion=TBC))
    meta = repo.get_raid_analysis(KARA).metadata
    assert (meta.zone, meta.game_version, meta.expansion) == ("Karazhan", "classic", TBC)
    assert meta.url == "https://classic.warcraftlogs.com/reports/" + KARA
    repo.import_raid(_analysis(MC, start=T0 + DAY, title="MC", zone="Molten Core"))
    assert repo.get_raid_analysis(MC).metadata.game_version is None


def test_raid_era_is_set_and_missing_eras_are_listed(repo):
    repo.import_raid(_analysis(MC, start=T0, title="MC", zone="Molten Core"))
    repo.import_raid(_analysis(KARA, start=T0 + DAY, game_version="fresh", expansion=TBC))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY, game_version="fresh"), source="reference")
    repo.set_raid_era("unknown0000000000", "fresh", TBC)

    missing = repo.get_raids_without_era()
    assert [(r["report_id"], r["zone"], r["game_version"], r["expansion"]) for r in missing] == [
        (MC, "Molten Core", None, None),
        (REF, "Karazhan", "fresh", None),
    ]
    repo.set_raid_era(MC, "fresh", "Classic")
    repo.set_raid_era(REF, "fresh", TBC)
    assert repo.get_raids_without_era() == []
    assert repo.get_raids_by_source("guild")[1]["expansion"] == "Classic"

    repo.set_raid_era(MC, None, "")
    assert [r["report_id"] for r in repo.get_raids_without_era()] == [MC]


def _eras(repo: RaidRepository) -> None:
    repo.import_raid(_analysis(MC, start=T0, title="MC", zone="Molten Core", game_version="fresh", expansion="Classic"))
    repo.import_raid(_analysis(KARA, start=T0 + DAY, game_version="fresh", expansion=TBC))
    repo.import_raid(_analysis(GRUUL, start=T0 + 2 * DAY, title="Gruul", zone="Gruul's Lair", healer="Disc"))
    repo.import_raid(_analysis(REF, start=T0 + 3 * DAY, game_version="classic", expansion=TBC), source="reference")


def _codes(rows: list[dict[str, Any]]) -> list[str]:
    return [r["report_id"] for r in rows]


def test_scope_filters_raids_by_era_and_unknown_eras_match_every_scope(repo):
    _eras(repo)
    assert _codes(repo.get_raid_list(scope=RaidScope())) == [GRUUL, KARA, MC]
    assert _codes(repo.get_raid_list(scope=RaidScope(expansions=(TBC,)))) == [GRUUL, KARA]
    assert _codes(repo.get_raid_list(scope=RaidScope(expansions=("Classic",)))) == [GRUUL, MC]
    assert _codes(repo.get_raid_list(scope=RaidScope(game_versions=("classic",)))) == [GRUUL]
    assert _codes(repo.get_raid_list(scope=RaidScope(sources=("reference",), game_versions=("classic",)))) == [REF]
    assert _codes(repo.get_raid_list(scope=RaidScope(sources=("guild", "reference"), expansions=(TBC,)))) == [
        REF,
        GRUUL,
        KARA,
    ]
    assert _codes(repo.get_raid_list(limit=1, scope=RaidScope(expansions=(TBC,)))) == [GRUUL]


def test_scope_filters_raids_by_zone_and_date_window(repo):
    _eras(repo)
    assert _codes(repo.get_raid_list(scope=RaidScope(zones=("karazhan", "GRUUL'S LAIR")))) == [GRUUL, KARA]
    kara = repo.get_raid_list(scope=RaidScope(zones=("Karazhan",)))[0]["raid_date"]
    assert _codes(repo.get_raid_list(scope=RaidScope(since=kara))) == [GRUUL, KARA]
    assert _codes(repo.get_raid_list(scope=RaidScope(until=kara))) == [MC]
    assert _codes(repo.get_raid_list(scope=RaidScope(since=kara, until=kara))) == []


def test_scope_filters_raids_by_weekday_counting_from_monday(repo):
    _eras(repo)
    day = {r["report_id"]: weekday_of(r["raid_date"]) for r in repo.get_raid_list()}
    assert sorted(day.values()) == sorted({day[MC], (day[MC] + 1) % 7, (day[MC] + 2) % 7})
    assert _codes(repo.get_raid_list(scope=RaidScope(weekdays=(day[KARA],)))) == [KARA]
    assert _codes(repo.get_raid_list(scope=RaidScope(weekdays=(day[MC], day[GRUUL])))) == [GRUUL, MC]
    assert repo.count_raids(scope=RaidScope(weekdays=(day[GRUUL],))) == 1
    others = tuple(d for d in range(7) if d not in day.values())
    assert _codes(repo.get_raid_list(scope=RaidScope(weekdays=others))) == []


def test_weekday_of_reads_a_stored_raid_date():
    assert weekday_of("2026-10-21 20:00:00") == 2  # a Wednesday
    assert weekday_of("2026-10-25") == 6
    assert weekday_of("not a date") is None
    assert weekday_of(None) is None


def test_a_scope_admits_exactly_the_raids_the_store_returns_for_it(repo):
    _eras(repo)
    stored = repo.get_raid_list(scope=RaidScope(sources=("guild", "reference"))) + repo.get_raid_list()
    sources = {r["report_id"]: s for s in ("guild", "reference") for r in repo.get_raids_by_source(s)}
    kara = next(str(r["raid_date"]) for r in stored if r["report_id"] == KARA)
    scopes = [
        RaidScope(),
        RaidScope(expansions=(TBC,)),
        RaidScope(expansions=("Classic",), game_versions=("fresh",)),
        RaidScope(game_versions=("classic",)),
        RaidScope(sources=("reference",), game_versions=("classic",)),
        RaidScope(sources=("guild", "reference"), expansions=(TBC,)),
        RaidScope(zones=("karazhan", "GRUUL'S LAIR")),
        RaidScope(since=kara),
        RaidScope(until=kara),
        RaidScope(since=kara, until=kara),
        RaidScope(weekdays=(weekday_of(kara) or 0,)),
        RaidScope(weekdays=tuple(range(7))),
    ]
    for scope in scopes:
        admitted = {
            r["report_id"]
            for r in stored
            if scope.admits(
                source=sources[r["report_id"]],
                game_version=r["game_version"],
                expansion=r["expansion"],
                zone=r["zone"],
                raid_date=str(r["raid_date"]),
            )
        }
        assert admitted == set(_codes(repo.get_raid_list(scope=scope))), scope


def test_scope_applies_to_counts_sources_attendance_and_healing(repo):
    _eras(repo)
    tbc = RaidScope(expansions=(TBC,))
    assert repo.count_raids(scope=tbc) == 2
    assert repo.count_raids("reference", scope=tbc) == 2  # the scope's sources replace the argument
    assert repo.count_raids(scope=RaidScope(sources=("reference",), expansions=("Classic",))) == 0
    assert _codes(repo.get_raids_by_source("reference", scope=RaidScope(game_versions=("fresh",)))) == [GRUUL, KARA, MC]
    assert _codes(repo.get_raids_by_source(scope=RaidScope(sources=("reference",)))) == [REF]

    attendance = {r["name"]: r["raids"] for r in repo.get_raid_attendance(scope=RaidScope(expansions=("Classic",)))}
    assert attendance == {"Disc": 1, "Holy": 1, "Stab": 2, "Tanky": 2}
    everyone = {r["name"]: r["raids"] for r in repo.get_raid_attendance(("nowhere",), scope=tbc)}
    assert everyone == {"Disc": 1, "Holy": 1, "Stab": 2, "Tanky": 2}

    healers = [(r["report_id"], r["name"]) for r in repo.get_healing_by_raid("", scope=tbc)]
    assert healers == [(KARA, "Holy"), (GRUUL, "Disc")]
    assert repo.get_healing_by_raid("", scope=RaidScope(game_versions=("classic",))) == [
        r for r in repo.get_healing_by_raid("") if r["report_id"] == GRUUL
    ]


def test_scope_applies_to_a_characters_raids_casts_and_consumables(repo):
    _eras(repo)
    classic = RaidScope(expansions=("Classic",))
    assert sorted(r["report_id"] for r in repo.get_character_raid_roles("Stab", scope=classic)) == [GRUUL, MC]
    assert sorted(r["report_id"] for r in repo.get_character_raid_roles("Stab", ("nowhere",), scope=classic)) == [
        GRUUL,
        MC,
    ]
    scoped_ids = {r["raid_id"] for r in repo.get_character_raid_roles("Holy", scope=classic)}
    assert len(scoped_ids) == 1
    assert {r["raid_id"] for r in repo.get_character_spell_casts("Holy", scope=classic)} == scoped_ids
    assert {r["raid_id"] for r in repo.get_character_consumable_counts("Holy", scope=classic)} <= scoped_ids
    assert repo.get_character_spell_casts("Holy", scope=RaidScope(zones=("Nowhere",))) == []
    assert repo.get_character_consumable_counts("Holy", scope=RaidScope(zones=("Nowhere",))) == []
    refs = RaidScope(sources=("reference",), game_versions=("classic",))
    assert [r["report_id"] for r in repo.get_character_raid_roles("Holy", scope=refs)] == [REF]


def test_scope_applies_to_character_history(repo):
    _eras(repo)
    everything = repo.get_character_history("Stab")
    assert everything is not None and everything.total_raids == 3
    classic = repo.get_character_history("Stab", scope=RaidScope(expansions=("Classic",)))
    assert classic is not None and classic.total_raids == 2  # MC and the untagged Gruul
    assert classic.first_seen == everything.first_seen  # MC is the first raid
    tbc = repo.get_character_history("Stab", scope=RaidScope(expansions=(TBC,)))
    assert tbc is not None and tbc.total_raids == 2  # Kara and Gruul
    assert classic.first_seen < tbc.first_seen < tbc.last_seen == classic.last_seen  # Kara, then Gruul in both
    assert classic.total_consumables_used + tbc.total_consumables_used >= everything.total_consumables_used
    ref = repo.get_character_history("Stab", "nowhere", scope=RaidScope(sources=("reference",)))
    assert ref is not None and ref.total_raids == 1
    assert repo.get_character_history("Stab", scope=RaidScope(zones=("Nowhere",))) is None
    # An empty scope counts the same raids; its last seen is the last guild raid, not the later reference raid.
    unscoped = repo.get_character_history("Stab", scope=RaidScope())
    assert unscoped is not None and unscoped.last_seen < everything.last_seen
    assert replace(unscoped, last_seen=everything.last_seen) == everything


def test_scope_applies_to_consumable_totals_and_raids(repo):
    _eras(repo)
    everything = {(r["name"], r["consumable_name"]): r["raids"] for r in repo.get_consumable_totals()}
    tbc = {
        (r["name"], r["consumable_name"]): r["raids"]
        for r in repo.get_consumable_totals(scope=RaidScope(expansions=(TBC,)))
    }
    assert everything and tbc
    assert all(tbc[k] <= everything[k] for k in tbc)
    assert sum(tbc.values()) < sum(everything.values())
    assert repo.get_consumable_totals(scope=RaidScope(zones=("Nowhere",))) == []

    names = tuple({r["consumable_name"] for r in repo.get_consumable_totals()})
    all_raids = {r["raid_id"] for r in repo.get_consumable_raids(names)}
    mc_only = {r["raid_id"] for r in repo.get_consumable_raids(names, scope=RaidScope(zones=("Molten Core",)))}
    assert mc_only and mc_only < all_raids
    assert repo.get_consumable_raids(names, scope=RaidScope(sources=("reference",))) != []
    assert repo.get_consumable_raids(names, ("reference",), scope=RaidScope()) == repo.get_consumable_raids(names)


def test_healing_by_raid_lists_guild_healers_since_a_date(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(GRUUL, start=T0 + 7 * DAY, title="Gruul", healer="Resto"))
    repo.import_raid(_analysis(REF, start=T0 + 7 * DAY, healer="Guest"), source="reference")
    rows = repo.get_healing_by_raid("")
    assert [(r["report_id"], r["name"]) for r in rows] == [(KARA, "Holy"), (GRUUL, "Resto")]
    assert rows[0] == {
        "report_id": KARA,
        "raid_date": rows[0]["raid_date"],
        "name": "Holy",
        "player_class": "Priest",
        "healing": 500_000,
        "overhealing": 100_000,
    }
    assert DATE_RE.match(rows[0]["raid_date"])
    since = rows[1]["raid_date"]
    assert [r["report_id"] for r in repo.get_healing_by_raid(since)] == [GRUUL]
    assert repo.get_healing_by_raid("9999-01-01 00:00:00") == []


def test_raid_analysis_round_trips(repo):
    repo.import_raid(_analysis())
    got = repo.get_raid_analysis(KARA)
    assert got is not None

    assert (got.metadata.report_id, got.metadata.title, got.metadata.owner) == (KARA, "Karazhan", "Guildie")
    assert (got.metadata.start_time, got.metadata.end_time) == (T0, T0 + 3_600_000)
    assert {(p.name, p.role) for p in got.composition.all_players} == {
        ("Tanky", "tank"),
        ("Holy", "healer"),
        ("Stab", "melee"),
    }

    (h,) = got.healers
    assert (h.name, h.player_class, h.source_id) == ("Holy", "Priest", 0)
    assert (h.total_healing, h.total_overhealing, h.fear_ward_casts, h.active_time_percent) == (
        500_000,
        100_000,
        4,
        91.25,
    )
    assert [(s.spell_id, s.spell_name, s.casts, s.total_amount) for s in h.spells] == [
        (2060, "Greater Heal", 50, 300_000),
        (139, "Renew", 80, 200_000),
    ]

    (tank,) = got.tanks
    assert (tank.total_damage_taken, tank.total_mitigated, tank.active_time_percent) == (800_000, 600_000, 99.5)
    assert [(s.spell_name, s.casts) for s in tank.damage_taken_breakdown] == [("Melee", 200)]
    assert [(s.spell_name, s.casts) for s in tank.abilities_used] == [("Revenge", 45), ("Shield Slam", 30)]

    (d,) = got.dps
    assert (d.role, d.total_damage, d.active_time_percent) == ("melee", 400_000, 88.0)
    assert [(a.spell_name, a.casts, a.total_amount) for a in d.abilities] == [("Sinister Strike", 120, 150_000)]

    assert sorted(
        (c.player_name, c.player_role, c.consumable_name, c.count, c.timestamps) for c in got.consumables
    ) == [
        ("Holy", "healer", "Super Mana Potion", 3, [60_000, 180_000, 300_000]),
        ("Stab", "melee", "Haste Potion", 1, []),
    ]
    assert all(c.report_id == KARA for c in got.consumables)
    assert [(i.player_name, i.spell_name, i.count, i.timestamps) for i in got.interrupts] == [
        ("Stab", "Kick", 2, [20_000, 40_000])
    ]

    (cc,) = got.cancelled_casts
    assert (cc.player_name, cc.total_casts, cc.cancelled_casts, cc.cancel_rate) == ("Holy", 130, 6, 4.6)
    gh, renew = cc.spell_details  # most-cancelled first
    assert (gh.spell_name, gh.cancelled_casts, gh.timestamps) == ("Greater Heal", 5, [12_000, 14_000])
    assert gh.next_casts == [NextCastInfo(139, "Renew", 12_100), None]
    assert gh.correlations == [
        CancelledCastCorrelation(12_000, [BossEvent(12_500, "cast", "Shadow Cleave", 29832, "Attumen", 500)])
    ]
    assert (renew.spell_name, renew.correlations, renew.next_casts) == ("Renew", [], [])

    assert got.aura_uptimes == [
        AuraUptime(27150, "Sunder Armor", "Attumen", 10_000, 70_000, 83.3, [AuraBand(10_000, 60_000)])
    ]
    assert got.totem_uptimes == [AuraUptime(25528, "Strength of Earth", "Moroes", 100_000, 160_000, 50.0, [])]

    attumen, moroes = got.encounters
    assert (attumen.encounter_id, attumen.name, attumen.duration_ms) == (652, "Attumen", 60_000)
    assert [p.name for p in attumen.players] == ["Stab", "Tanky", "Holy"]  # most damage first
    assert attumen.players[0] == EncounterPerformance("Stab", "Rogue", 0, "melee", 90_000, 0, 5_000, 88.5)
    assert attumen.boss_events == [BossEvent(15_000, "cast", "Shadow Cleave", 29832, "Attumen")]
    assert (moroes.name, moroes.players, moroes.boss_events) == ("Moroes", [], [])


def test_stored_analysis_is_stable_when_stored_again(repo):
    repo.import_raid(_analysis())
    first = repo.get_raid_analysis(KARA)
    assert first is not None
    repo.replace_raid_analysis(first)
    assert asdict(repo.get_raid_analysis(KARA)) == asdict(first)


def test_unknown_raid_reads_as_empty(repo):
    assert repo.get_raid_analysis(KARA) is None
    assert repo.get_raid_roster(KARA) == []
    repo.delete_raid(KARA)  # no error


def test_import_again_merges_and_keeps_the_source(repo):
    repo.import_raid(_analysis(), source="reference")
    repo.import_raid(_analysis(title="Karazhan (full clear)", zone=None, healer="Disc"))

    assert repo.get_raid_source(KARA) == "reference"
    got = repo.get_raid_analysis(KARA)
    assert got is not None and got.metadata.title == "Karazhan (full clear)"
    assert [h.name for h in got.healers] == ["Disc"]  # role rows are replaced
    # Consumables merge by player, so the old healer's potions are still there.
    assert {c.player_name for c in got.consumables} == {"Holy", "Disc", "Stab"}


def test_replace_swaps_rows_and_keeps_the_source(repo):
    repo.import_raid(_analysis(), source="reference")
    repo.replace_raid_analysis(_analysis(dps_role="ranged", healer="Disc"))

    assert repo.get_raid_source(KARA) == "reference"
    assert {(r["name"], r["role"]) for r in repo.get_raid_roster(KARA)} == {
        ("Disc", "healer"),
        ("Stab", "ranged"),
        ("Tanky", "tank"),
    }
    got = repo.get_raid_analysis(KARA)
    assert got is not None
    assert {c.player_name for c in got.consumables} == {"Disc", "Stab"}  # nothing left of the old healer


def test_failed_replace_raises_storage_error_and_keeps_the_old_data(repo):
    repo.import_raid(_analysis())
    before = asdict(repo.get_raid_analysis(KARA))
    broken = _analysis(healer="Disc")
    broken.dps[0].role = "healer"  # not a dps role: the store's check constraint rejects it

    with pytest.raises(StorageError):
        repo.replace_raid_analysis(broken)
    assert asdict(repo.get_raid_analysis(KARA)) == before


def test_failed_import_stores_nothing(repo):
    broken = _analysis()
    broken.dps[0].role = "healer"

    with pytest.raises(StorageError):
        repo.import_raid(broken)
    assert not repo.is_raid_imported(KARA)
    assert repo.get_character_history("Holy") is None
    # The connection is still usable afterwards.
    repo.import_raid(_analysis())
    assert repo.is_raid_imported(KARA)


def test_delete_removes_one_raid(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY))
    repo.delete_raid(KARA)

    assert not repo.is_raid_imported(KARA)
    assert repo.get_raid_analysis(KARA) is None
    assert [r["report_id"] for r in repo.get_reports_for_character("Holy")] == [GRUUL]
    assert repo.get_raid_analysis(GRUUL) is not None


def test_roster_by_role_then_name(repo):
    analysis = _analysis()
    analysis.dps.append(DPSPerformance("alpha", "Mage", 9, role="ranged", total_damage=1))
    analysis.dps.append(DPSPerformance("Zed", "Hunter", 10, role="ranged", total_damage=1))
    repo.import_raid(analysis)

    # Text sorts by byte value on every backend, so "Zed" comes before "alpha".
    assert repo.get_raid_roster(KARA) == [
        {"name": "Holy", "player_class": "Priest", "role": "healer"},
        {"name": "Stab", "player_class": "Rogue", "role": "melee"},
        {"name": "Zed", "player_class": "Hunter", "role": "ranged"},
        {"name": "alpha", "player_class": "Mage", "role": "ranged"},
        {"name": "Tanky", "player_class": "Warrior", "role": "tank"},
    ]


# ── Characters ──


def test_character_history(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    second = _analysis(GRUUL, start=T0 + DAY)
    second.healers[0].total_healing = 700_000
    repo.import_raid(second)
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")

    h = repo.get_character_history("holy")  # any case
    assert h is not None
    assert (h.name, h.player_class, h.total_raids) == ("Holy", "Priest", 2)
    assert h.avg_healing == 600_000.0
    assert (h.avg_damage, h.avg_mitigation_percent) == (None, None)
    assert h.total_consumables_used == 6
    assert h.avg_active_time == 91.2  # round(91.25, 1)
    assert h.first_seen is not None and h.last_seen is not None and h.first_seen < h.last_seen

    ref = repo.get_character_history("Holy", source="reference")
    assert ref is not None and ref.total_raids == 1
    assert repo.get_character_history("Nobody") is None


def test_reports_for_character_cover_every_source_newest_first(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(REF, start=T0 + DAY), source="reference")

    rows = repo.get_reports_for_character("STAB")
    assert [r["report_id"] for r in rows] == [REF, KARA]
    assert rows[0] == {
        "report_id": REF,
        "title": "Karazhan",
        "owner": "Guildie",
        "zone": "Karazhan",
        "start_time": T0 + DAY,
        "end_time": T0 + DAY + 3_600_000,
        "source": "reference",
    }
    assert repo.get_reports_for_character("Nobody") == []


def test_character_raid_roles(repo):
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY, dps_role="ranged"))
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")

    rows = repo.get_character_raid_roles("stab")
    assert [(r["report_id"], r["role"], r["damage"]) for r in rows] == [
        (KARA, "melee", 400_000),
        (GRUUL, "ranged", 400_000),
    ]
    assert set(rows[0]) == {
        "raid_id",
        "report_id",
        "title",
        "raid_date",
        "zone",
        "role",
        "healing",
        "overheal_percent",
        "damage",
        "damage_taken",
        "mitigation_percent",
        "player_class",
    }
    assert (rows[0]["healing"], rows[0]["damage_taken"], rows[0]["mitigation_percent"]) == (None, None, None)
    assert {r["player_class"] for r in rows} == {"Rogue"}

    (healer,) = repo.get_character_raid_roles("Holy", sources=("reference",))
    assert (healer["report_id"], healer["role"], healer["healing"], healer["overheal_percent"]) == (
        REF,
        "healer",
        500_000,
        16.7,  # HealerPerformance works it out from healing and overhealing
    )
    (tank,) = [r for r in repo.get_character_raid_roles("Tanky", ("guild", "reference")) if r["report_id"] == KARA]
    assert (tank["role"], tank["damage_taken"], tank["mitigation_percent"], tank["damage"]) == (
        "tank",
        800_000,
        42.86,  # worked out from damage taken and mitigated
        None,
    )


def test_character_spell_casts(repo):
    repo.import_raid(_analysis())
    raid_id = repo.get_character_raid_roles("Tanky")[0]["raid_id"]

    def casts(name: str, sources: tuple[str, ...] = ("guild",)) -> list[tuple]:
        return sorted(
            (r["raid_id"], r["role"], r["spell_id"], r["spell_name"], r["casts"])
            for r in repo.get_character_spell_casts(name, sources)
        )

    assert casts("tanky") == [(raid_id, "tank", 6572, "Revenge", 45), (raid_id, "tank", 23922, "Shield Slam", 30)]
    assert casts("Holy") == [(raid_id, "healer", 139, "Renew", 80), (raid_id, "healer", 2060, "Greater Heal", 50)]
    assert casts("Stab") == [(raid_id, "melee", 26862, "Sinister Strike", 120)]
    assert casts("Stab", ("reference",)) == []


def _as_class(analysis: RaidAnalysis, healer_class: str) -> RaidAnalysis:
    """``analysis`` with its healer playing ``healer_class`` everywhere the raid names a class."""
    name = analysis.healers[0].name

    def recast(players: list[Any]) -> list[Any]:
        return [replace(p, player_class=healer_class) if p.name == name else p for p in players]

    return replace(
        analysis,
        healers=recast(analysis.healers),
        composition=replace(analysis.composition, healers=recast(analysis.composition.healers)),
        encounters=[replace(e, players=recast(e.players)) for e in analysis.encounters],
    )


def test_role_rows_keep_the_class_played_in_each_raid(repo):
    # Hadur was a priest in Karazhan and a shaman, under the same name, in Gruul's Lair.
    repo.import_raid(_analysis(KARA, start=T0, healer="Hadur"))
    repo.import_raid(_as_class(_analysis(GRUUL, start=T0 + DAY, healer="Hadur"), "Shaman"))

    rows = repo.get_character_raid_roles("hadur")
    assert [(r["report_id"], r["player_class"]) for r in rows] == [(KARA, "Priest"), (GRUUL, "Shaman")]
    by_raid = {r["raid_id"]: r["report_id"] for r in rows}
    casts = {
        (by_raid[c["raid_id"]], c["spell_name"], c["player_class"]) for c in repo.get_character_spell_casts("Hadur")
    }
    assert (KARA, "Greater Heal", "Priest") in casts
    assert (GRUUL, "Greater Heal", "Shaman") in casts
    assert repo.get_raids_without_classes() == []

    history = repo.get_character_history("Hadur")
    assert history is not None and history.player_class == "Shaman"
    # An older raid imported later leaves the character's class at the newest raid's.
    repo.import_raid(_analysis(REF, start=T0 - DAY, healer="Hadur"))
    history = repo.get_character_history("Hadur")
    assert history is not None and history.player_class == "Shaman"


def test_unknown_classes_are_listed_and_set_later(repo):
    repo.import_raid(_as_class(_analysis(KARA, start=T0), "Unknown"))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY, game_version="fresh"))
    repo.import_raid(_as_class(_analysis(REF, start=T0 + 2 * DAY, game_version="fresh"), ""), source="reference")

    assert repo.get_raids_without_classes() == [
        {"report_id": KARA, "game_version": None},
        {"report_id": REF, "game_version": "fresh"},
    ]
    assert [r["player_class"] for r in repo.get_character_raid_roles("Holy", ("guild", "reference"))] == [
        None,
        "Priest",
        None,
    ]
    # An unknown class never replaces a known one on the character.
    history = repo.get_character_history("Holy")
    assert history is not None and history.player_class == "Priest"

    repo.set_raid_classes(KARA, {"HOLY": "Priest", "Stab": "Unknown", "Nobody": "Mage"})
    repo.set_raid_classes(REF, {"Holy": ""})
    repo.set_raid_classes("unknown0000000000", {"Holy": "Druid"})
    assert repo.get_raids_without_classes() == [{"report_id": REF, "game_version": "fresh"}]
    assert [r["player_class"] for r in repo.get_character_raid_roles("Holy", ("guild", "reference"))] == [
        "Priest",
        "Priest",
        None,
    ]
    assert {r["player_class"] for r in repo.get_character_raid_roles("Stab")} == {"Rogue"}


def test_character_consumable_counts(repo):
    repo.import_raid(_analysis())
    raid_id = repo.get_character_raid_roles("Holy")[0]["raid_id"]
    assert repo.get_character_consumable_counts("HOLY") == [
        {"raid_id": raid_id, "consumable_name": "Super Mana Potion", "count": 3}
    ]
    assert repo.get_character_consumable_counts("Holy", ("reference",)) == []


# ── Guild totals ──


def test_raid_attendance_counts_raids_per_character(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY, healer="Disc"))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")

    assert repo.get_raid_attendance() == [
        {"name": "Disc", "player_class": "Priest", "raids": 1},
        {"name": "Holy", "player_class": "Priest", "raids": 1},
        {"name": "Stab", "player_class": "Rogue", "raids": 2},
        {"name": "Tanky", "player_class": "Warrior", "raids": 2},
    ]
    both = {r["name"]: r["raids"] for r in repo.get_raid_attendance(("guild", "reference"))}
    assert both == {"Disc": 1, "Holy": 2, "Stab": 3, "Tanky": 3}
    assert repo.get_raid_attendance(("nowhere",)) == []


def test_consumable_totals_sum_across_raids(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")
    unused = _analysis("UnusedUnusedUnus", start=T0 + 3 * DAY)
    unused.consumables = [ConsumableUsage("Stab", "melee", "UnusedUnusedUnus", "Drums of Battle", 0, [])]
    repo.import_raid(unused)

    assert repo.get_consumable_totals() == [
        {"name": "Holy", "consumable_name": "Super Mana Potion", "count": 6, "raids": 2},
        {"name": "Stab", "consumable_name": "Haste Potion", "count": 2, "raids": 2},
    ]
    both = repo.get_consumable_totals(("guild", "reference"))
    assert [(r["name"], r["count"], r["raids"]) for r in both] == [("Holy", 9, 3), ("Stab", 3, 3)]


def test_consumable_raids_lists_each_raid_a_named_consumable_was_used_in(repo):
    repo.import_raid(_analysis(KARA, start=T0))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")
    unused = _analysis("UnusedUnusedUnus", start=T0 + 3 * DAY)
    unused.consumables = [ConsumableUsage("Stab", "melee", "UnusedUnusedUnus", "Haste Potion", 0, [])]
    repo.import_raid(unused)
    raid_ids = {r["report_id"]: r["raid_id"] for r in repo.get_character_raid_roles("Stab")}

    rows = repo.get_consumable_raids(("Haste Potion", "Flask of Relentless Assault"))
    assert sorted((r["name"], r["raid_id"], r["consumable_name"]) for r in rows) == sorted(
        ("Stab", raid_ids[code], "Haste Potion") for code in (KARA, GRUUL)
    )
    assert len(repo.get_consumable_raids(("Haste Potion",), ("guild", "reference"))) == 3
    folded = repo.get_consumable_raids(("HASTE potion",))
    assert {r["consumable_name"] for r in folded} == {"Haste Potion"}  # ASCII case ignored, stored name returned
    assert len(folded) == 2
    assert repo.get_consumable_raids(()) == []


# ── Player pages ──


def test_player_page_is_created_once_whatever_the_case(repo):
    page = repo.get_or_create_player_page("Holy", "spineshatter", "eu")
    assert isinstance(page, int)
    assert repo.get_or_create_player_page("holy", "Spineshatter", "EU") == page
    assert repo.get_or_create_player_page("Holy", "firemaw", "eu") != page


def test_find_player_pages(repo):
    b = repo.get_or_create_player_page("bob", "firemaw", "eu")
    a = repo.get_or_create_player_page("Alice", "spineshatter", "eu")
    repo.set_player_page_log(a, KARA, "added")
    repo.set_player_page_log(a, GRUUL, "dismissed")

    pages = repo.find_player_pages()
    assert [(p["id"], p["name"], p["log_count"]) for p in pages] == [(a, "Alice", 1), (b, "bob", 0)]
    assert set(pages[0]) == {"id", "name", "server", "region", "created_at", "log_count"}
    assert DATE_RE.match(pages[0]["created_at"])
    assert [p["id"] for p in repo.find_player_pages("BOB")] == [b]


def test_forever_first_name_and_surname_characters_are_stored_and_found(repo):
    """WoW Forever names have a space ("Ada Stormhide"): history, casts and player pages find them in any case."""
    repo.import_raid(_analysis(healer="Ada Stormhide", game_version="forever", expansion="Classic"))
    history = repo.get_character_history("ada stormhide")
    assert history is not None and history.name == "Ada Stormhide" and history.total_raids == 1
    assert {r["spell_name"] for r in repo.get_character_spell_casts("ADA STORMHIDE")} == {"Greater Heal", "Renew"}
    assert repo.get_character_history("Ada") is None  # the first name alone is another character

    page = repo.get_or_create_player_page("Ada Stormhide", "spineshatter", "eu")
    assert repo.get_or_create_player_page("ada stormhide", "spineshatter", "eu") == page
    assert [p["name"] for p in repo.find_player_pages("ADA STORMHIDE")] == ["Ada Stormhide"]


def test_player_page_logs(repo):
    repo.import_raid(_analysis(GRUUL))
    page = repo.get_or_create_player_page("Holy", "spineshatter", "eu")
    repo.set_player_page_log(page, KARA, "added", title="Kara", zone="Karazhan", owner="Guildie", start_time=T0)
    repo.set_player_page_log(page, GRUUL, "added", title="Gruul", start_time=T0 + DAY)
    repo.set_player_page_log(page, REF, "dismissed", start_time=T0 - DAY)

    logs = repo.get_player_page_logs(page)
    assert [(r["report_id"], r["status"], r["imported"]) for r in logs] == [
        (GRUUL, "added", True),
        (KARA, "added", False),
        (REF, "dismissed", False),
    ]
    assert set(logs[0]) == {"report_id", "status", "title", "zone", "owner", "start_time", "updated_at", "imported"}
    assert logs[0]["imported"] is True and DATE_RE.match(logs[0]["updated_at"])
    assert [r["report_id"] for r in repo.get_player_page_logs(page, status="dismissed")] == [REF]

    # Dismissing with no metadata keeps what was stored.
    repo.set_player_page_log(page, KARA, "dismissed")
    (kara,) = [r for r in repo.get_player_page_logs(page) if r["report_id"] == KARA]
    assert (kara["status"], kara["title"], kara["zone"], kara["owner"], kara["start_time"]) == (
        "dismissed",
        "Kara",
        "Karazhan",
        "Guildie",
        T0,
    )

    assert repo.remove_player_page_log(page, KARA) is True
    assert repo.remove_player_page_log(page, KARA) is False
    assert KARA not in {r["report_id"] for r in repo.get_player_page_logs(page)}


# ── Role overrides ──


def test_role_overrides(repo):
    repo.set_role_override("Holy", "dps")
    repo.set_role_override("holy", "tank")  # same character: replaces
    repo.set_role_override("Holy", "healer", KARA)
    repo.set_role_override("Abe", "melee")

    rows = repo.get_role_overrides()
    assert [(r["character_name"], r["report_id"], r["role"]) for r in rows] == [
        ("Abe", "", "melee"),
        ("Holy", "", "tank"),
        ("Holy", KARA, "healer"),
    ]
    assert set(rows[0]) == {"character_name", "report_id", "role", "updated_at"}
    assert DATE_RE.match(rows[0]["updated_at"])
    assert [r["report_id"] for r in repo.get_role_overrides("HOLY")] == ["", KARA]

    assert repo.get_role_overrides_for_report(KARA) == {"Abe": "melee", "Holy": "healer"}
    assert repo.get_role_overrides_for_report(GRUUL) == {"Abe": "melee", "Holy": "tank"}

    assert repo.clear_role_override("HOLY", KARA) is True
    assert repo.clear_role_override("Holy", KARA) is False
    assert repo.get_role_overrides_for_report(KARA) == {"Abe": "melee", "Holy": "tank"}


def test_names_fold_ascii_case_only(repo):
    """SQLite's NOCASE folds A-Z only, so both backends keep Ä and ä apart while matching H and h."""
    upper = repo.get_or_create_player_page("\u00c4sa", "firemaw", "eu")
    lower = repo.get_or_create_player_page("\u00e4sa", "firemaw", "eu")
    assert upper != lower
    assert repo.get_or_create_player_page("\u00c4SA", "FIREMAW", "EU") == upper
    assert [p["id"] for p in repo.find_player_pages("\u00e4SA")] == [lower]

    repo.set_role_override("\u00c4sa", "tank")
    repo.set_role_override("\u00e4sa", "healer")
    assert [r["role"] for r in repo.get_role_overrides("\u00c4SA")] == ["tank"]
    assert repo.get_role_overrides_for_report(KARA) == {"\u00c4sa": "tank", "\u00e4sa": "healer"}


def test_role_override_raids_follow_the_stored_analysis(repo):
    repo.import_raid(_analysis(KARA, overrides_applied={"Stab": "ranged"}))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY))
    assert repo.get_role_override_raids("stab") == {KARA}
    assert repo.get_role_override_raids("Holy") == set()

    repo.replace_raid_analysis(_analysis(KARA))
    assert repo.get_role_override_raids("Stab") == set()


# ── Both backends side by side ──


def _snapshot(repo: RaidRepository) -> dict[str, Any]:
    """Every read method's output after a fixed history of writes, minus wall-clock times and row ids."""
    repo.import_raid(_analysis(KARA, start=T0, overrides_applied={"Stab": "ranged"}))
    repo.import_raid(_analysis(GRUUL, start=T0 + DAY, dps_role="ranged", healer="Disc"))
    repo.import_raid(_analysis(REF, start=T0 + 2 * DAY), source="reference")
    repo.replace_raid_analysis(_analysis(GRUUL, start=T0 + DAY, healer="Holy"))
    repo.set_raid_label(GRUUL, "Gruul night")
    repo.delete_raid(REF)
    page = repo.get_or_create_player_page("Holy", "spineshatter", "eu")
    repo.set_player_page_log(page, KARA, "added", title="Kara", start_time=T0)
    repo.set_player_page_log(page, REF, "dismissed")
    repo.set_role_override("Stab", "dps")
    repo.set_role_override("Holy", "healer", GRUUL)

    clock = {"imported_at", "created_at", "updated_at", "raid_id", "id"}

    def rows(items: list[dict]) -> list[dict]:
        return [{k: v for k, v in r.items() if k not in clock} for r in items]

    def unordered(items: list[dict]) -> list[dict]:
        return sorted(rows(items), key=repr)

    return {
        "imported": sorted(repo.get_imported_report_codes()),
        "raids": rows(repo.get_raid_list()),
        "by_source": rows(repo.get_raids_by_source("guild")),
        "scoped": rows(repo.get_raid_list(scope=RaidScope(zones=("gruul's lair",), since="2000-01-01 00:00:00"))),
        "without_era": repo.get_raids_without_era(),
        "without_classes": repo.get_raids_without_classes(),
        "analysis": [asdict(repo.get_raid_analysis(c)) for c in (KARA, GRUUL)],
        "roster": repo.get_raid_roster(GRUUL),
        "sources": [repo.get_raid_source(c) for c in (KARA, GRUUL, REF)],
        "history": {n: asdict(repo.get_character_history(n)) for n in ("Holy", "Stab", "Tanky", "Disc")},
        "reports": rows(repo.get_reports_for_character("Holy")),
        "roles": rows(repo.get_character_raid_roles("Stab", ("guild", "reference"))),
        "casts": unordered(repo.get_character_spell_casts("Holy")),
        "consumables": unordered(repo.get_character_consumable_counts("Disc")),
        "attendance": repo.get_raid_attendance(("guild", "reference")),
        "consumable_totals": repo.get_consumable_totals(("guild", "reference")),
        "consumable_raids": unordered(repo.get_consumable_raids(("Super Mana Potion", "Haste Potion"))),
        "pages": rows(repo.find_player_pages()),
        "page_logs": rows(repo.get_player_page_logs(page)),
        "overrides": rows(repo.get_role_overrides()),
        "for_report": repo.get_role_overrides_for_report(GRUUL),
        "override_raids": sorted(repo.get_role_override_raids("Stab")),
    }


@pytest.mark.postgres
def test_both_backends_return_the_same_results(request, tmp_path):
    with _open("postgres", request, tmp_path) as pg, _open("sqlite", request, tmp_path) as lite:
        assert _snapshot(pg) == _snapshot(lite)
