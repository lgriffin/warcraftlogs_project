"""
Centralized configuration management for Warcraft Logs Analysis Tool.

This module handles loading, validation, and providing defaults for all configuration
settings used throughout the application.
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from .game_version import DEFAULT_SITE_API_URL, FRESH, api_url_for


@dataclass
class RoleThresholds:
    """Configuration for role detection thresholds."""

    healer_min_healing: int = 900000
    tank_min_taken: int = 150000
    tank_min_mitigation: int = 40
    healer_min_healing_10: int = 400000
    tank_min_taken_10: int = 300000


@dataclass
class ApiConfig:
    """Configuration for Warcraft Logs API access."""

    client_id: str
    client_secret: SecretStr
    report_id: str
    guild_id: int = 774065


@dataclass
class AppConfig:
    """Main application configuration."""

    api: ApiConfig
    role_thresholds: RoleThresholds = field(default_factory=RoleThresholds)

    # Optional settings with defaults
    cache_enabled: bool = True
    cache_dir: str = ".cache"
    reports_dir: str = "reports"
    guild_logo: str = "logo.png"
    guild_name: str = ""
    guild_server: str = ""

    # Character API settings
    default_region: str = "EU"
    default_server: str = "gehennas"

    # Character profile
    character_name: str = ""
    character_server: str = ""
    character_region: str = "eu"
    wcl_api_url: str = DEFAULT_SITE_API_URL  # WoW Forever unless config names a site

    # Toads badge thresholds; ``wcl_app.badges.BadgeRules.from_config`` validates them.
    badges: dict[str, Any] = field(default_factory=dict)

    # Discord application id for the desktop sign-in (``wcl_core.discord_auth``); public client, no secret.
    discord_client_id: str = ""

    # The Toads Hub this app links with (``wcl_core.hub``); ``TOADS_HUB_URL`` wins over it.
    toads_hub_url: str = ""

    # Settings' "check for updates on start-up".
    auto_check_updates: bool = True

    # The game toggle (``wcl_app.game``): each game's guild while another game is configured, and the site raids
    # stored before eras were tagged came from.
    game_guilds: dict[str, Any] = field(default_factory=dict)
    untagged_raids_api_url: str = ""


# Import the standardized error from common.errors
from .common.errors import ConfigurationError


def as_secret(value: str | SecretStr) -> SecretStr:
    """Wrap a credential in ``SecretStr`` so repr/str/logging show ``**********``.

    Call ``.get_secret_value()`` only at the point the raw value is sent over the wire.
    """
    return value if isinstance(value, SecretStr) else SecretStr(value)


class ConfigManager:
    """Manages application configuration loading and validation."""

    def __init__(self, config_file: str | None = None):
        from . import paths

        self.config_file = config_file or str(paths.get_config_path())
        self._config: AppConfig | None = None

    def load(self) -> AppConfig:
        """Load and validate configuration from file."""
        if self._config is not None:
            return self._config

        if not Path(self.config_file).exists():
            raise ConfigurationError(
                f"Configuration file '{self.config_file}' not found. "
                "Please create it with your Warcraft Logs API credentials."
            )

        try:
            with Path(self.config_file).open() as f:
                raw_config = json.load(f)
        except json.JSONDecodeError as e:
            raise ConfigurationError(f"Invalid JSON in config file: {e}") from e
        except OSError as e:
            raise ConfigurationError(f"Cannot read config file: {e}") from e

        self._config = self._parse_config(raw_config)
        return self._config

    def _parse_config(self, raw_config: dict[str, Any]) -> AppConfig:
        """Parse and validate raw configuration data.

        Credentials are resolved in order: environment variables > config file. ``report_id`` (the CLI's default
        report) is optional, so a first-run setup that only saves the API keys and guild gives a loadable config.
        """
        client_id = os.environ.get("WARCRAFTLOGS_CLIENT_ID") or raw_config.get("client_id")
        client_secret = os.environ.get("WARCRAFTLOGS_CLIENT_SECRET") or raw_config.get("client_secret")
        report_id = os.environ.get("WARCRAFTLOGS_REPORT_ID") or raw_config.get("report_id")

        missing = []
        if not client_id:
            missing.append("client_id (or WARCRAFTLOGS_CLIENT_ID env var)")
        if not client_secret:
            missing.append("client_secret (or WARCRAFTLOGS_CLIENT_SECRET env var)")

        if missing:
            raise ConfigurationError(f"Missing required configuration: {', '.join(missing)}")

        guild_id = raw_config.get("guild_id", 774065)
        try:
            guild_id = int(guild_id)
        except (TypeError, ValueError):
            guild_id = 774065

        api_config = ApiConfig(
            client_id=str(client_id),
            client_secret=as_secret(str(client_secret)),
            report_id=str(report_id or ""),
            guild_id=guild_id,
        )

        # Parse role thresholds with defaults
        role_thresholds_data = raw_config.get("role_thresholds", {})
        role_thresholds = RoleThresholds(
            healer_min_healing=role_thresholds_data.get("healer_min_healing", 900000),
            tank_min_taken=role_thresholds_data.get("tank_min_taken", 150000),
            tank_min_mitigation=role_thresholds_data.get("tank_min_mitigation", 40),
            healer_min_healing_10=role_thresholds_data.get("healer_min_healing_10", 400000),
            tank_min_taken_10=role_thresholds_data.get("tank_min_taken_10", 300000),
        )

        badges = raw_config.get("badges")
        game_guilds = raw_config.get("game_guilds")

        # Create main config with optional settings
        config = AppConfig(
            api=api_config,
            role_thresholds=role_thresholds,
            cache_enabled=raw_config.get("cache_enabled", True),
            cache_dir=raw_config.get("cache_dir", ".cache"),
            reports_dir=raw_config.get("reports_dir", "reports"),
            guild_logo=raw_config.get("guild_logo", "logo.png"),
            guild_name=raw_config.get("guild_name", ""),
            guild_server=raw_config.get("guild_server", ""),
            default_region=raw_config.get("default_region", "EU"),
            default_server=raw_config.get("default_server", "gehennas"),
            character_name=raw_config.get("character_name", ""),
            character_server=raw_config.get("character_server", ""),
            character_region=raw_config.get("character_region", "eu"),
            wcl_api_url=configured_api_url(raw_config) or DEFAULT_SITE_API_URL,
            badges=badges if isinstance(badges, dict) else {},
            discord_client_id=str(raw_config.get("discord_client_id") or ""),
            toads_hub_url=str(raw_config.get("toads_hub_url") or ""),
            auto_check_updates=raw_config.get("auto_check_updates", True) is not False,
            game_guilds=game_guilds if isinstance(game_guilds, dict) else {},
            untagged_raids_api_url=str(raw_config.get("untagged_raids_api_url") or ""),
        )

        return config

    def get_role_thresholds(self) -> dict[str, Any]:
        """Get role thresholds in the format expected by legacy code."""
        config = self.load()
        return {
            "healer_min_healing": config.role_thresholds.healer_min_healing,
            "tank_min_taken": config.role_thresholds.tank_min_taken,
            "tank_min_mitigation": config.role_thresholds.tank_min_mitigation,
            "healer_min_healing_10": config.role_thresholds.healer_min_healing_10,
            "tank_min_taken_10": config.role_thresholds.tank_min_taken_10,
        }


# Global config manager instance
_config_manager: ConfigManager | None = None


def get_config_manager(config_file: str | None = None) -> ConfigManager:
    """Get the global configuration manager instance."""
    global _config_manager
    if _config_manager is None or config_file is not None:
        _config_manager = ConfigManager(config_file)
    return _config_manager


def load_config(config_file: str | None = None) -> dict[str, Any]:
    """
    Load configuration and return in legacy format for backward compatibility.

    This function maintains compatibility with existing code while using
    the new configuration management system.
    """
    manager = get_config_manager(config_file)
    config = manager.load()

    # Return in legacy format. ``client_secret`` stays a ``SecretStr`` so dumping or logging
    # this dict never reveals it; TokenManager / UserTokenManager accept it as-is.
    return {
        "client_id": config.api.client_id,
        "client_secret": config.api.client_secret,
        "report_id": config.api.report_id,
        "guild_id": config.api.guild_id,
        "role_thresholds": {
            "healer_min_healing": config.role_thresholds.healer_min_healing,
            "tank_min_taken": config.role_thresholds.tank_min_taken,
            "tank_min_mitigation": config.role_thresholds.tank_min_mitigation,
            "healer_min_healing_10": config.role_thresholds.healer_min_healing_10,
            "tank_min_taken_10": config.role_thresholds.tank_min_taken_10,
        },
        "guild_logo": config.guild_logo,
        "guild_name": config.guild_name,
        "guild_server": config.guild_server,
        "cache_enabled": config.cache_enabled,
        "cache_dir": config.cache_dir,
        "reports_dir": config.reports_dir,
        "default_region": config.default_region,
        "default_server": config.default_server,
        "character_name": config.character_name,
        "character_server": config.character_server,
        "character_region": config.character_region,
        "wcl_api_url": config.wcl_api_url,
        "badges": config.badges,
        "discord_client_id": config.discord_client_id,
        "toads_hub_url": config.toads_hub_url,
        "auto_check_updates": config.auto_check_updates,
        "game_guilds": config.game_guilds,
        "untagged_raids_api_url": config.untagged_raids_api_url,
    }


def get_app_config(config_file: str | None = None) -> AppConfig:
    """Get the typed application configuration."""
    manager = get_config_manager(config_file)
    return manager.load()


# The single-host keys. They are the defaults of the implicit "All" profile: a raid profile names its own site and
# guild (``wcl_app.profiles``), and ``AppContext.api_url`` / ``guild_id`` pick the profile's first. Every other
# module reads them through these two functions (``tests/test_single_host_config.py``).


# Before WoW Forever became the default (2026-12-10) a config naming no site meant the Anniversary site, and setup
# left the URL out for a guild there. Such a config with a guild still imports from Anniversary, not Forever.
LEGACY_SITE_API_URL = api_url_for(FRESH)


def configured_api_url(config: Mapping[str, Any] | None = None) -> str | None:
    """The client API URL config names, or None when it names none (a new install, which gets WoW Forever).

    A config naming no site but a guild was set up when Anniversary was the default, so it gives
    ``LEGACY_SITE_API_URL``. With no *config* it reads config.json, and an unreadable one also gives None.
    """
    if config is None:
        config = _readable_config()
    value = config.get("wcl_api_url")
    named = str(value).strip() if value else ""
    if named:
        return named
    return LEGACY_SITE_API_URL if configured_guild_id(config) is not None else None


def configured_guild_id(config: Mapping[str, Any] | None = None) -> int | None:
    """The guild id config names, or None when it names none or it is not a positive number (the template and
    Settings write 0 for "no guild")."""
    if config is None:
        config = _readable_config()
    value = config.get("guild_id")
    if value is None or isinstance(value, bool):
        return None
    try:
        guild_id = int(value)
    except (TypeError, ValueError):
        return None
    return guild_id if guild_id > 0 else None


def _readable_config() -> dict[str, Any]:
    try:
        return load_config()
    except (ConfigurationError, OSError):
        return {}
