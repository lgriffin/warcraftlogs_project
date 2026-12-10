"""The game toggle: which game (Warcraft Logs site) the app imports from, WoW Forever unless the user switches.

Each game is a site with guilds of its own, so a switch keeps the guild the user had on the game they leave and
brings back the one they had on the game they return to (``game_guilds`` in config.json). A game they have not
used yet starts with no guild, and first-run setup or Settings picks one there.

A raid profile that names its own game version wins over the toggle while it is active
(``AppContext.api_url``); ``locked_by`` names that profile so a frontend can say why the toggle does nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from wcl_core.config import configured_api_url
from wcl_core.game_version import DEFAULT_GAME_VERSION as DEFAULT_GAME_VERSION  # re-exported for frontends
from wcl_core.game_version import (
    DEFAULT_SITE_API_URL,
    GAME_CHOICES,
    api_url_for,
    game_label,
    game_version_for_url,
)

from wcl_app.onboarding import ConfigStore, JsonConfigStore, SetupError

if TYPE_CHECKING:
    from wcl_app.context import AppContext

__all__ = ["GUILD_KEYS", "GameChoice", "GameService"]

# The config values that belong to one game's guild, kept per game in ``game_guilds``.
GUILD_KEYS: tuple[str, ...] = ("guild_id", "guild_name", "guild_server")
_NO_GUILD: dict[str, Any] = {"guild_id": 0, "guild_name": "", "guild_server": ""}


@dataclass(frozen=True)
class GameChoice:
    """One game the toggle offers."""

    game_version: str
    label: str


class GameService:
    """Reads and switches the game imports come from."""

    def __init__(self, store: ConfigStore, ctx: AppContext | None = None) -> None:
        self.store = store
        self.ctx = ctx

    @classmethod
    def desktop(cls, ctx: AppContext | None = None) -> GameService:
        from wcl_core.paths import get_config_path

        return cls(JsonConfigStore(get_config_path()), ctx)

    @staticmethod
    def choices() -> tuple[GameChoice, ...]:
        """The games the toggle offers, WoW Forever first."""
        return tuple(GameChoice(version, label) for version, label in GAME_CHOICES)

    def configured(self) -> str:
        """The game config.json imports from; a config naming no site is on the default game, WoW Forever."""
        return game_version_for_url(configured_api_url(self.store.read()) or DEFAULT_SITE_API_URL)

    def current(self) -> str:
        """The game imports come from now: an active profile's own game first, else the configured one."""
        if self.ctx is not None and self.ctx.api_url:
            return game_version_for_url(self.ctx.api_url)
        return self.configured()

    def label(self) -> str:
        return game_label(self.current())

    def locked_by(self) -> str | None:
        """The active profile's name when it names a game of its own, which the toggle cannot change."""
        profile = self.ctx.profile if self.ctx is not None else None
        if profile is not None and profile.game_version:
            return profile.name
        return None

    def switch(self, game_version: str) -> bool:
        """Import from *game_version*'s site, with the guild last used there; returns False when already on it.

        Raises ``SetupError`` for a game the toggle does not offer, or when config.json cannot be saved.
        """
        api_url = api_url_for(game_version)
        if game_version not in dict(GAME_CHOICES) or api_url is None:
            raise SetupError(f"Unknown game {game_version!r}; one of {', '.join(v for v, _ in GAME_CHOICES)}")
        config = self.store.read()
        leaving = self.configured()
        if game_version == leaving:
            return False
        saved = config.get("game_guilds")
        guilds: dict[str, Any] = dict(saved) if isinstance(saved, dict) else {}
        guilds[leaving] = {key: config.get(key, _NO_GUILD[key]) for key in GUILD_KEYS}
        returning = guilds.get(game_version)
        values: dict[str, Any] = {"wcl_api_url": api_url, "game_guilds": guilds}
        values.update({key: returning.get(key, _NO_GUILD[key]) for key in GUILD_KEYS} if returning else _NO_GUILD)
        self.store.update(values)
        if self.ctx is not None:
            self.ctx.config.update(values)
            self.ctx.use_profile(self.ctx.profile)  # rebuilds the client when the site changed
        return True
