"""Game versions and expansions (``wcl_core.game_version``): the two era axes behind raid profiles."""

import pytest
from wcl_core import game_version as gv


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://fresh.warcraftlogs.com/api/v2/client", "fresh"),
        ("https://classic.warcraftlogs.com/api/v2/user", "classic"),
        ("https://sod.warcraftlogs.com/", "sod"),
        ("https://forever.warcraftlogs.com/api/v2/client", "forever"),
        ("https://www.warcraftlogs.com/api/v2/client", "retail"),
        ("https://FRESH.warcraftlogs.com", "fresh"),
        ("", "retail"),
        (None, "retail"),
        ("not a url", "retail"),
    ],
)
def test_game_version_comes_from_the_host(url, expected):
    assert gv.game_version_for_url(url) == expected


def test_every_hosted_game_version_round_trips_through_its_api_url():
    for version in gv.HOSTS:
        url = gv.api_url_for(version)
        assert url is not None and url.endswith("/api/v2/client")
        assert gv.game_version_for_url(url) == version


def test_forever_is_on_its_own_warcraft_logs_site():
    assert gv.FOREVER in gv.GAME_VERSIONS
    assert gv.host_for(gv.FOREVER) == "https://forever.warcraftlogs.com"
    assert gv.api_url_for(gv.FOREVER) == "https://forever.warcraftlogs.com/api/v2/client"


def test_every_game_version_has_a_site_and_an_unknown_name_has_none():
    assert set(gv.HOSTS) == set(gv.GAME_VERSIONS)
    assert gv.host_for("nope") is None and gv.api_url_for("nope") is None


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        ("Molten Core", "Classic"),
        ("Naxxramas", "Classic"),
        ("Karazhan", "The Burning Crusade"),
        ("karazhan", "The Burning Crusade"),
        ("  Sunwell Plateau ", "The Burning Crusade"),
        ("Icecrown Citadel", "Wrath of the Lich King"),
        ("Somewhere New", None),
        ("", None),
        (None, None),
    ],
)
def test_expansion_comes_from_the_zone_catalogue(zone, expected):
    assert gv.expansion_for_zone(zone) == expected


def test_catalogue_only_names_known_expansions():
    assert set(gv.ZONE_EXPANSIONS.values()) <= set(gv.EXPANSIONS)


def test_forever_is_the_default_game_and_the_toggle_names_each_game():
    game_label = gv.game_label
    assert gv.DEFAULT_GAME_VERSION == "forever" and gv.GAME_CHOICES[0][0] == gv.DEFAULT_GAME_VERSION
    assert gv.DEFAULT_SITE_API_URL == "https://forever.warcraftlogs.com/api/v2/client"
    assert game_label("forever") == "WoW Forever"
    assert game_label("classic") == "Classic Era"
    assert game_label("fresh") == "TBC Anniversary"
    assert game_label("sod") == "sod"  # not on the toggle: keeps its own name
    assert game_label(None) == "" and game_label("") == ""
