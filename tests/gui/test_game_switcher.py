"""The top bar's game toggle: WoW Forever by default, Classic Era or TBC Anniversary on demand."""

import pytest

pytest.importorskip("PySide6")

from wcl_app.game import GameService
from wcl_app.onboarding import MemoryConfigStore
from wcl_app.profiles import Profile

from warcraftlogs_client.gui.game_switcher import TOOLTIP, GameSwitcher, locked_tooltip
from warcraftlogs_client.services import AppContext

FRESH_API = "https://fresh.warcraftlogs.com/api/v2/client"


def _switcher(qtbot, config=None):
    ctx = AppContext(config=dict(config or {}))
    store = MemoryConfigStore(config)
    switcher = GameSwitcher(GameService(store, ctx))
    qtbot.addWidget(switcher)
    return switcher, store, ctx


def test_it_starts_on_forever_with_classic_and_tbc_to_pick(qtbot):
    switcher, _, _ = _switcher(qtbot)
    items = [switcher.combo.itemText(i) for i in range(switcher.combo.count())]
    assert items == ["WoW Forever", "Classic Era", "TBC Anniversary"]
    assert switcher.combo.currentData() == "forever"
    assert switcher.combo.isEnabled() and switcher.combo.toolTip() == TOOLTIP


def test_picking_tbc_switches_the_site_and_says_so(qtbot):
    switcher, store, _ = _switcher(qtbot)
    with qtbot.waitSignal(switcher.game_changed) as blocker:
        switcher.combo.setCurrentIndex(switcher.combo.findData("fresh"))
    assert blocker.args == ["TBC Anniversary"]
    assert store.config["wcl_api_url"] == FRESH_API


def test_a_profile_naming_its_own_game_locks_the_toggle_on_it(qtbot):
    switcher, _, ctx = _switcher(qtbot)
    ctx.use_profile(Profile(slug="tbc", name="TBC", game_version="fresh"))
    switcher.refresh()
    assert switcher.combo.currentData() == "fresh"
    assert not switcher.combo.isEnabled() and switcher.combo.toolTip() == locked_tooltip("TBC")


def test_a_profile_on_a_site_the_toggle_does_not_offer_is_still_shown(qtbot):
    switcher, _, ctx = _switcher(qtbot)
    ctx.use_profile(Profile(slug="sod", name="SoD", game_version="sod"))
    switcher.refresh()
    assert switcher.combo.currentData() == "sod" and not switcher.combo.isEnabled()


def test_a_config_it_cannot_read_disables_the_toggle(qtbot, tmp_path):
    from wcl_app.onboarding import JsonConfigStore

    broken = tmp_path / "config.json"
    broken.write_text("{nope", encoding="utf-8")
    switcher = GameSwitcher(GameService(JsonConfigStore(broken)))
    qtbot.addWidget(switcher)
    assert not switcher.combo.isEnabled() and "Game unavailable" in switcher.combo.toolTip()
