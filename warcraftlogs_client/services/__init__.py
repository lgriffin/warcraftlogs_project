"""Moved to `wcl_app`; this alias keeps existing imports and patches working.

The submodules are aliased here as well, so ``warcraftlogs_client.services.raids`` is ``wcl_app.raids`` itself
rather than a second copy loaded through ``wcl_app.__path__``.
"""

import importlib
import sys
from typing import TYPE_CHECKING

import wcl_app as _module

if TYPE_CHECKING:  # the names callers import through this alias
    from wcl_app import VANILLA_CLASSES as VANILLA_CLASSES
    from wcl_app import AddResult as AddResult
    from wcl_app import AnalysisThresholds as AnalysisThresholds
    from wcl_app import AppContext as AppContext
    from wcl_app import Appearance as Appearance
    from wcl_app import AppearanceService as AppearanceService
    from wcl_app import BadgeRules as BadgeRules
    from wcl_app import BadgeService as BadgeService
    from wcl_app import BridgeService as BridgeService
    from wcl_app import CharacterComparison as CharacterComparison
    from wcl_app import CharacterDossier as CharacterDossier
    from wcl_app import CharacterLineage as CharacterLineage
    from wcl_app import CharacterService as CharacterService
    from wcl_app import Chart as Chart
    from wcl_app import ChartError as ChartError
    from wcl_app import DiscordNotConfigured as DiscordNotConfigured
    from wcl_app import GameChoice as GameChoice
    from wcl_app import GameService as GameService
    from wcl_app import GuildMatch as GuildMatch
    from wcl_app import HealingService as HealingService
    from wcl_app import HomeLayout as HomeLayout
    from wcl_app import HomePage as HomePage
    from wcl_app import HomeService as HomeService
    from wcl_app import HomeWidget as HomeWidget
    from wcl_app import HubLinkedNotPublished as HubLinkedNotPublished
    from wcl_app import HubMemberMismatch as HubMemberMismatch
    from wcl_app import HubNotLinked as HubNotLinked
    from wcl_app import IdentityService as IdentityService
    from wcl_app import JsonLayoutStore as JsonLayoutStore
    from wcl_app import JsonProfileStore as JsonProfileStore
    from wcl_app import MyCharacters as MyCharacters
    from wcl_app import MyCharactersService as MyCharactersService
    from wcl_app import OnboardingService as OnboardingService
    from wcl_app import Palette as Palette
    from wcl_app import PlayerBadges as PlayerBadges
    from wcl_app import PlayerLog as PlayerLog
    from wcl_app import PlayerPageData as PlayerPageData
    from wcl_app import PlayerPageService as PlayerPageService
    from wcl_app import PlayerRef as PlayerRef
    from wcl_app import PlayerService as PlayerService
    from wcl_app import Profile as Profile
    from wcl_app import ProfileDirectory as ProfileDirectory
    from wcl_app import ProfileNotPublished as ProfileNotPublished
    from wcl_app import ProfileService as ProfileService
    from wcl_app import ProfileSiteUnknown as ProfileSiteUnknown
    from wcl_app import ProgressCallback as ProgressCallback
    from wcl_app import RaidService as RaidService
    from wcl_app import ReanalysisResult as ReanalysisResult
    from wcl_app import ReferenceAuthRequired as ReferenceAuthRequired
    from wcl_app import ReferenceComparison as ReferenceComparison
    from wcl_app import ReferenceRequestError as ReferenceRequestError
    from wcl_app import ReferenceService as ReferenceService
    from wcl_app import ReportIndex as ReportIndex
    from wcl_app import ReportRef as ReportRef
    from wcl_app import RoleOverrideService as RoleOverrideService
    from wcl_app import SearchHit as SearchHit
    from wcl_app import SearchService as SearchService
    from wcl_app import SetupError as SetupError
    from wcl_app import Spread as Spread
    from wcl_app import StoredRaid as StoredRaid
    from wcl_app import Theme as Theme
    from wcl_app import WeeklyHealing as WeeklyHealing
    from wcl_app import WidgetSpec as WidgetSpec
    from wcl_app import build_palette as build_palette
    from wcl_app import character_lineage as character_lineage
    from wcl_app import member_profile as member_profile
    from wcl_app import parse_report_code as parse_report_code
    from wcl_app import validate_report_code as validate_report_code

for _name in (
    "appearance",
    "badges",
    "bridge",
    "characters",
    "charts",
    "context",
    "game",
    "healing",
    "home",
    "identity",
    "lineage",
    "my_characters",
    "onboarding",
    "player_page",
    "players",
    "profiles",
    "raid_pages",
    "raids",
    "reference",
    "roles",
    "search",
    "themes",
):
    sys.modules[f"{__name__}.{_name}"] = importlib.import_module(f"wcl_app.{_name}")
sys.modules[__name__] = _module
