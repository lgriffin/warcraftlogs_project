"""
Settings view — configure credentials, thresholds, and database.
"""

import json
import os
import sqlite3
import webbrowser
from typing import TYPE_CHECKING

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..services.game import GAME_GUILDS, UNTAGGED_SITE
from ..services.onboarding import KEYS_URL, is_placeholder
from .appearance_panel import AppearancePanel
from .hub_panel import HubPanel
from .identity_panel import IdentityPanel
from .profiles_panel import ProfilesPanel
from .styles import COLORS, common_styles

if TYPE_CHECKING:
    from ..services import IdentityService


class SettingsView(QWidget):
    status_message = Signal(str)
    setup_requested = Signal()  # "Run setup": the window opens the first-run setup
    tour_requested = Signal()  # "Take the tour": the window starts the welcome tour

    from wcl_core import paths as _paths

    CONFIG_PATH = str(_paths.get_config_path())

    def __init__(self, parent=None, ctx=None):
        super().__init__(parent)
        # The window's context, so tagging raids reads the configured host and a sign-in sees the Discord app id.
        self._ctx = ctx
        # A guild found with "Find guild": the config values it implies, saved with the form while its id is kept.
        self._found_guild: dict | None = None
        self.setStyleSheet(common_styles())
        self._build_ui()
        self._load_current_config()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"""
            QScrollArea {{ border: none; background-color: {COLORS["bg_dark"]}; }}
            QScrollArea > QWidget > QWidget {{ background-color: {COLORS["bg_dark"]}; }}
        """)
        outer.addWidget(scroll)

        container = QWidget()
        container.setStyleSheet(f"background-color: {COLORS['bg_dark']};")
        scroll.setWidget(container)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)

        header = QLabel("Settings")
        header.setFont(QFont("Segoe UI", 18, QFont.Weight.Bold))
        header.setStyleSheet(f"color: {COLORS['text_header']};")
        layout.addWidget(header)

        self.appearance_panel = self._make_appearance_panel()
        layout.addWidget(self.appearance_panel)

        # ── API Credentials ──
        creds_group = QGroupBox("WarcraftLogs API Credentials")
        creds_layout = QFormLayout(creds_group)
        creds_layout.setSpacing(12)
        creds_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        setup_note = QLabel(
            "New here? Setup walks you through creating your Warcraft Logs API keys and finding your guild, and the "
            "tour shows you around the app."
        )
        setup_note.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
        setup_note.setWordWrap(True)
        creds_layout.addRow(setup_note)
        setup_row = QHBoxLayout()
        self.run_setup_btn = QPushButton("Run Setup")
        self.run_setup_btn.setFixedWidth(160)
        self.run_setup_btn.clicked.connect(self.setup_requested)
        setup_row.addWidget(self.run_setup_btn)
        self.get_keys_btn = QPushButton("Get API Keys")
        self.get_keys_btn.setProperty("secondary", True)
        self.get_keys_btn.setFixedWidth(160)
        self.get_keys_btn.setToolTip(KEYS_URL)
        self.get_keys_btn.clicked.connect(lambda: webbrowser.open(KEYS_URL))
        setup_row.addWidget(self.get_keys_btn)
        self.tour_btn = QPushButton("Take the Tour")
        self.tour_btn.setProperty("secondary", True)
        self.tour_btn.setFixedWidth(160)
        self.tour_btn.setToolTip("A short walk through the app's main features")
        self.tour_btn.clicked.connect(self.tour_requested)
        setup_row.addWidget(self.tour_btn)
        setup_row.addStretch()
        creds_layout.addRow(setup_row)

        self.client_id_input = QLineEdit()
        self.client_id_input.setPlaceholderText("Client ID from WarcraftLogs")
        creds_layout.addRow("Client ID:", self.client_id_input)

        self.client_secret_input = QLineEdit()
        self.client_secret_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.client_secret_input.setPlaceholderText("Client Secret")
        creds_layout.addRow("Client Secret:", self.client_secret_input)

        self.report_id_input = QLineEdit()
        self.report_id_input.setPlaceholderText("Default report ID")
        creds_layout.addRow("Default Report ID:", self.report_id_input)

        self.guild_id_input = QLineEdit()
        self.guild_id_input.setPlaceholderText("e.g. 774065")
        self.guild_id_input.setToolTip("The guild imports use when no profile, or a profile without its own, is on")
        guild_row = QHBoxLayout()
        guild_row.addWidget(self.guild_id_input, 1)
        self.find_guild_btn = QPushButton("Find Guild...")
        self.find_guild_btn.setProperty("secondary", True)
        self.find_guild_btn.setToolTip("Look your guild up on Warcraft Logs from a link or its name")
        self.find_guild_btn.clicked.connect(self._find_guild)
        guild_row.addWidget(self.find_guild_btn)
        creds_layout.addRow("Default Guild ID:", guild_row)

        self.guild_name_input = QLineEdit()
        self.guild_name_input.setPlaceholderText("e.g. Amicable")
        creds_layout.addRow("Guild Name:", self.guild_name_input)

        self.guild_server_input = QLineEdit()
        self.guild_server_input.setPlaceholderText("e.g. Gehennas")
        creds_layout.addRow("Guild Server:", self.guild_server_input)

        # Show/hide secret toggle
        self.show_secret_btn = QPushButton("Show")
        self.show_secret_btn.setFixedWidth(80)
        self.show_secret_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS["bg_card"]};
                color: {COLORS["text"]};
                border: 1px solid {COLORS["border"]};
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 12px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {COLORS["border"]};
            }}
        """)
        self.show_secret_btn.clicked.connect(self._toggle_secret_visibility)
        creds_layout.addRow("", self.show_secret_btn)

        env_note = QLabel(
            "Credentials can also be set via environment variables:\nWARCRAFTLOGS_CLIENT_ID, WARCRAFTLOGS_CLIENT_SECRET"
        )
        env_note.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 11px;")
        env_note.setWordWrap(True)
        creds_layout.addRow(env_note)

        creds_btn_row = QHBoxLayout()

        save_creds_btn = QPushButton("Save Settings")
        save_creds_btn.setFixedWidth(160)
        save_creds_btn.setFixedHeight(36)
        save_creds_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS["accent"]};
                color: {COLORS["on_accent"]};
                border: none;
                border-radius: 4px;
                padding: 8px 20px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {COLORS["accent_hover"]};
            }}
        """)
        save_creds_btn.clicked.connect(self._save_config)
        creds_btn_row.addWidget(save_creds_btn)

        self._test_auth_btn = QPushButton("Test Connection")
        self._test_auth_btn.setFixedWidth(160)
        self._test_auth_btn.setFixedHeight(36)
        self._test_auth_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS["bg_card"]};
                color: {COLORS["text"]};
                border: 1px solid {COLORS["border"]};
                border-radius: 4px;
                padding: 8px 20px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {COLORS["border"]};
            }}
        """)
        self._test_auth_btn.clicked.connect(self._test_connection)
        creds_btn_row.addWidget(self._test_auth_btn)

        self._test_result_label = QLabel("")
        self._test_result_label.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
        self._test_result_label.setVisible(False)
        creds_btn_row.addWidget(self._test_result_label)

        creds_btn_row.addStretch()
        creds_layout.addRow(creds_btn_row)

        layout.addWidget(creds_group)

        # ── WarcraftLogs Account ──
        auth_group = QGroupBox("WarcraftLogs Account")
        auth_layout = QVBoxLayout(auth_group)

        auth_desc = QLabel(
            "User authentication is required to import reference reports "
            "from other guilds. This uses OAuth2 to securely connect your "
            "WarcraftLogs account."
        )
        auth_desc.setWordWrap(True)
        auth_desc.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
        auth_layout.addWidget(auth_desc)

        auth_status_row = QHBoxLayout()
        self._settings_auth_status = QLabel("")
        self._settings_auth_status.setStyleSheet("font-size: 13px;")
        auth_status_row.addWidget(self._settings_auth_status)
        auth_status_row.addStretch()

        self._settings_auth_btn = QPushButton("")
        self._settings_auth_btn.setFixedWidth(160)
        self._settings_auth_btn.setFixedHeight(32)
        self._settings_auth_btn.clicked.connect(self._toggle_auth)
        auth_status_row.addWidget(self._settings_auth_btn)
        auth_layout.addLayout(auth_status_row)

        layout.addWidget(auth_group)
        self._refresh_auth_status()

        # ── Discord account and raid eras ──
        self.identity_panel = self._make_identity_panel()
        layout.addWidget(self.identity_panel)
        self.hub_panel = self._make_hub_panel()
        layout.addWidget(self.hub_panel)
        self.profiles_panel = self._make_profiles_panel()
        layout.addWidget(self.profiles_panel)

        # ── Role Thresholds ──
        thresh_group = QGroupBox("Role Detection Thresholds")
        thresh_layout = QFormLayout(thresh_group)
        thresh_layout.setSpacing(12)
        thresh_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self.healer_threshold = QSpinBox()
        self.healer_threshold.setRange(0, 10_000_000)
        self.healer_threshold.setSingleStep(5000)
        self.healer_threshold.setSuffix(" healing")
        thresh_layout.addRow("Min Healer Healing:", self.healer_threshold)

        self.tank_min_taken = QSpinBox()
        self.tank_min_taken.setRange(0, 10_000_000)
        self.tank_min_taken.setSingleStep(10000)
        self.tank_min_taken.setSuffix(" damage")
        thresh_layout.addRow("Min Tank Damage Taken:", self.tank_min_taken)

        self.tank_min_mitigation = QSpinBox()
        self.tank_min_mitigation.setRange(0, 100)
        self.tank_min_mitigation.setSingleStep(5)
        self.tank_min_mitigation.setSuffix("%")
        thresh_layout.addRow("Min Tank Mitigation:", self.tank_min_mitigation)

        sep = QLabel("10-Man Raid Overrides")
        sep.setStyleSheet(f"color: {COLORS['accent']}; font-weight: bold; margin-top: 8px;")
        thresh_layout.addRow(sep)

        self.healer_threshold_10 = QSpinBox()
        self.healer_threshold_10.setRange(0, 10_000_000)
        self.healer_threshold_10.setSingleStep(50000)
        self.healer_threshold_10.setSuffix(" healing")
        thresh_layout.addRow("Min Healer Healing (10-man):", self.healer_threshold_10)

        self.tank_min_taken_10 = QSpinBox()
        self.tank_min_taken_10.setRange(0, 10_000_000)
        self.tank_min_taken_10.setSingleStep(50000)
        self.tank_min_taken_10.setSuffix(" damage")
        thresh_layout.addRow("Min Tank Damage Taken (10-man):", self.tank_min_taken_10)

        layout.addWidget(thresh_group)

        # ── Data Management ──
        data_group = QGroupBox("Data Management")
        data_layout = QVBoxLayout(data_group)

        db_path = str(self._paths.get_db_path())
        exists = os.path.exists(db_path)
        size = ""
        if exists:
            size_bytes = os.path.getsize(db_path)
            if size_bytes < 1024:
                size = f" ({size_bytes} bytes)"
            else:
                size = f" ({size_bytes / 1024:.1f} KB)"

        db_info = QLabel(f"Database: {db_path}{size}")
        db_info.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
        db_info.setWordWrap(True)
        data_layout.addWidget(db_info)

        data_note = QLabel(
            "Clears all raid history from the database and removes cached API responses.\n"
            "Raids will need to be re-downloaded and re-analyzed."
        )
        data_note.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
        data_note.setWordWrap(True)
        data_layout.addWidget(data_note)

        clear_all_btn = QPushButton("Clear All Data")
        clear_all_btn.setFixedWidth(160)
        clear_all_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS["danger"]};
                color: {COLORS["on_danger"]};
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {COLORS["danger_hover"]};
            }}
        """)
        clear_all_btn.clicked.connect(self._clear_all_data)
        data_layout.addWidget(clear_all_btn)

        layout.addWidget(data_group)

        # ── Application Updates ──
        update_group = QGroupBox("Application Updates")
        update_layout = QVBoxLayout(update_group)

        from ..version import __version__

        ver_label = QLabel(f"Current version: v{__version__}")
        ver_label.setStyleSheet(f"color: {COLORS['text']}; font-size: 13px;")
        update_layout.addWidget(ver_label)

        self.auto_update_check = QCheckBox("Check for updates automatically on startup")
        self.auto_update_check.setChecked(True)
        update_layout.addWidget(self.auto_update_check)

        from ..updater import manual_update_steps, self_update_supported

        if not self_update_supported():
            # The release zip is the Windows build; a source install updates itself from source.
            self.auto_update_check.setEnabled(False)
            manual = QLabel(f"To update, {manual_update_steps()}.")
            manual.setWordWrap(True)
            manual.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
            update_layout.addWidget(manual)

        check_btn_layout = QHBoxLayout()
        check_update_btn = QPushButton("Check for Updates")
        check_update_btn.setFixedWidth(180)
        check_update_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS["bg_card"]};
                color: {COLORS["text"]};
                border: 1px solid {COLORS["border"]};
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {COLORS["border"]};
            }}
        """)
        check_update_btn.clicked.connect(self._check_for_updates)
        check_btn_layout.addWidget(check_update_btn)
        check_btn_layout.addStretch()
        update_layout.addLayout(check_btn_layout)

        self._update_status_label = QLabel("")
        self._update_status_label.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
        self._update_status_label.setVisible(False)
        update_layout.addWidget(self._update_status_label)

        layout.addWidget(update_group)

        layout.addStretch()

    def _toggle_secret_visibility(self):
        if self.client_secret_input.echoMode() == QLineEdit.EchoMode.Password:
            self.client_secret_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.show_secret_btn.setText("Hide")
        else:
            self.client_secret_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.show_secret_btn.setText("Show")

    def _load_current_config(self):
        if not os.path.exists(self.CONFIG_PATH):
            self.healer_threshold.setValue(900000)
            self.tank_min_taken.setValue(150000)
            self.tank_min_mitigation.setValue(40)
            self.healer_threshold_10.setValue(400000)
            self.tank_min_taken_10.setValue(300000)
            self.guild_id_input.setText("774065")
            return

        try:
            with open(self.CONFIG_PATH) as f:
                config = json.load(f)

            # The template's YOUR_..._HERE stand-ins show as empty boxes with their hints.
            self.client_id_input.setText("" if is_placeholder(config.get("client_id")) else config["client_id"])
            secret = config.get("client_secret")
            self.client_secret_input.setText("" if is_placeholder(secret) else secret)
            report_id = config.get("report_id")
            self.report_id_input.setText("" if is_placeholder(report_id) else report_id)
            self.guild_id_input.setText(str(config.get("guild_id", 774065)))
            self.guild_name_input.setText(config.get("guild_name", ""))
            self.guild_server_input.setText(config.get("guild_server", ""))

            thresholds = config.get("role_thresholds", {})
            self.healer_threshold.setValue(thresholds.get("healer_min_healing", 900000))
            self.tank_min_taken.setValue(thresholds.get("tank_min_taken", 150000))
            self.tank_min_mitigation.setValue(thresholds.get("tank_min_mitigation", 40))
            self.healer_threshold_10.setValue(thresholds.get("healer_min_healing_10", 400000))
            self.tank_min_taken_10.setValue(thresholds.get("tank_min_taken_10", 300000))

            self.auto_update_check.setChecked(config.get("auto_check_updates", True))

        except (json.JSONDecodeError, OSError, KeyError, ValueError) as e:
            QMessageBox.warning(self, "Config Error", f"Could not load config.json:\n{e}")

    def _save_config(self):
        config = {}

        # Preserve existing values if present
        if os.path.exists(self.CONFIG_PATH):
            try:
                with open(self.CONFIG_PATH) as f:
                    config = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass

        client_id = self.client_id_input.text().strip()
        client_secret = self.client_secret_input.text().strip()

        if not client_id or not client_secret:
            QMessageBox.warning(self, "Missing Credentials", "Client ID and Client Secret are required.")
            return

        config["client_id"] = client_id
        config["client_secret"] = client_secret
        config["report_id"] = self.report_id_input.text().strip()
        try:
            config["guild_id"] = int(self.guild_id_input.text().strip())
        except ValueError:
            config["guild_id"] = 0
        config["guild_name"] = self.guild_name_input.text().strip()
        config["guild_server"] = self.guild_server_input.text().strip()
        found = self._found_guild
        if found is not None and found.get("guild_id") == config["guild_id"] and "wcl_api_url" in found:
            # The game toggle keeps the guild of the game being left (``wcl_app.game.remember_guild``).
            config.update({k: v for k, v in found.items() if k in (GAME_GUILDS, UNTAGGED_SITE)})
            config["wcl_api_url"] = found["wcl_api_url"]  # the guild is on another site: import from there
        config["role_thresholds"] = {
            "healer_min_healing": self.healer_threshold.value(),
            "tank_min_taken": self.tank_min_taken.value(),
            "tank_min_mitigation": self.tank_min_mitigation.value(),
            "healer_min_healing_10": self.healer_threshold_10.value(),
            "tank_min_taken_10": self.tank_min_taken_10.value(),
        }
        config["auto_check_updates"] = self.auto_update_check.isChecked()
        try:
            with open(self.CONFIG_PATH, "w") as f:
                json.dump(config, f, indent=4)

            # Reset the config manager so changes take effect immediately
            from wcl_core.config import get_config_manager

            get_config_manager(self.CONFIG_PATH)
            for name in ("identity_panel", "hub_panel"):
                panel = getattr(self, name, None)
                if panel is not None:
                    panel.use_config(config)

            QMessageBox.information(self, "Saved", "Settings saved successfully.")
            self.status_message.emit("Settings saved")
        except (json.JSONDecodeError, OSError) as e:
            QMessageBox.critical(self, "Save Error", f"Could not save config.json:\n{e}")

    def reload_config(self):
        """Show config.json as first-run setup just saved it."""
        self._found_guild = None
        self._load_current_config()
        try:
            with open(self.CONFIG_PATH) as f:
                config = json.load(f)
        except (json.JSONDecodeError, OSError):
            return
        for name in ("identity_panel", "hub_panel"):
            panel = getattr(self, name, None)
            if panel is not None:
                panel.use_config(config)

    def _find_guild(self):
        from ..services import OnboardingService
        from .setup_wizard import GuildFinderDialog

        service = OnboardingService.desktop()
        keys = (self.client_id_input.text(), self.client_secret_input.text())
        dlg = GuildFinderDialog(service, lambda: keys, parent=self)
        accepted = dlg.exec()
        guild = dlg.guild
        dlg.deleteLater()
        if not accepted or guild is None:
            return
        self.guild_id_input.setText(str(guild.id))
        self.guild_name_input.setText(guild.name)
        self.guild_server_input.setText(guild.server)
        self._found_guild = service.guild_settings(guild)
        self.status_message.emit(f"Found {guild.label}: Save Settings to keep it")

    def _clear_all_data(self):
        from PySide6.QtWidgets import QInputDialog

        dlg = QInputDialog(self)
        dlg.setWindowTitle("Confirm Clear All Data")
        dlg.setLabelText(
            "This will permanently delete ALL raid history, character data,\n"
            "and cached API responses.\n\n"
            "Type 'I am Toad' to confirm:"
        )
        dlg.setStyleSheet(f"""
            QInputDialog, QLabel, QLineEdit, QPushButton {{
                background-color: {COLORS["bg_card"]};
                color: {COLORS["text"]};
            }}
            QLineEdit {{
                background-color: {COLORS["bg_input"]};
                border: 1px solid {COLORS["border"]};
                border-radius: 4px;
                padding: 6px 10px;
            }}
        """)
        ok = dlg.exec()
        text = dlg.textValue()
        if not ok or text.strip() != "I am Toad":
            self.status_message.emit("Clear cancelled")
            return
        try:
            from ..database import PerformanceDB

            with PerformanceDB() as db:
                db.clear_all()

            from wcl_core.cache import clear_response_cache

            cache_count = clear_response_cache()

            QMessageBox.information(
                self, "Cleared", f"Database cleared and {cache_count} cached API responses removed."
            )
            self.status_message.emit(f"All data cleared ({cache_count} cache files)")
        except (sqlite3.Error, OSError) as e:
            QMessageBox.critical(self, "Error", f"Failed to clear data:\n{e}")

    def _check_for_updates(self):
        self._update_status_label.setText("Checking...")
        self._update_status_label.setVisible(True)
        self._update_status_label.repaint()

        from ..updater import check_for_update, manual_update_steps, self_update_supported

        try:
            info = check_for_update(force=True)
        except Exception as e:
            self._update_status_label.setText(f"Check failed: {e}")
            return

        if info and not self_update_supported():
            self._update_status_label.setText(f"v{info.version} is out: {manual_update_steps()}")
        elif info:
            self._update_status_label.setVisible(False)
            from .update_dialog import UpdateDialog

            dlg = UpdateDialog(info, parent=self)
            dlg.exec()
        else:
            from ..version import __version__

            self._update_status_label.setText(f"You're up to date (v{__version__})")
            self.status_message.emit("No updates available")

    def _identity(self, ctx) -> "IdentityService":
        """One Discord identity for every Settings panel, so they agree on who is linked."""
        if getattr(self, "_shared_identity", None) is None:
            from ..services import IdentityService

            self._shared_identity = IdentityService(config=ctx.config)
        return self._shared_identity

    def _make_appearance_panel(self) -> AppearancePanel:
        from ..services import AppearanceService
        from .home_view import desktop_context

        ctx = self._ctx if self._ctx is not None else desktop_context()
        panel = AppearancePanel(AppearanceService.desktop(ctx))
        panel.status_message.connect(self.status_message)
        return panel

    def _make_identity_panel(self) -> IdentityPanel:
        from ..services import ProfileService
        from .home_view import desktop_context

        ctx = self._ctx if self._ctx is not None else desktop_context()
        panel = IdentityPanel(self._identity(ctx), ProfileService.desktop(ctx))
        panel.status_message.connect(self.status_message)
        return panel

    def _make_profiles_panel(self) -> ProfilesPanel:
        from ..services import ProfileService
        from .home_view import desktop_context

        ctx = self._ctx if self._ctx is not None else desktop_context()
        panel = ProfilesPanel(ProfileService.desktop(ctx), self._identity(ctx))
        panel.status_message.connect(self.status_message)
        return panel

    def _make_hub_panel(self) -> HubPanel:
        from wcl_core.paths import get_profiles_path

        from ..services import BridgeService, JsonProfileStore, ProfileService
        from ..version import __version__
        from .home_view import desktop_context

        ctx = self._ctx if self._ctx is not None else desktop_context()
        bridge = BridgeService(
            config=ctx.config,
            identity=self._identity(ctx),  # the panel above's: a sign-in there reaches the IDENT-07 check here
            profiles=ProfileService(JsonProfileStore(get_profiles_path())),
            app_version=__version__,
        )
        panel = HubPanel(bridge)
        panel.status_message.connect(self.status_message)
        return panel

    def _refresh_auth_status(self):
        from ..user_auth import UserTokenManager

        user_tm = UserTokenManager()
        if user_tm.is_authenticated():
            self._settings_auth_status.setText("Connected to WarcraftLogs")
            self._settings_auth_status.setStyleSheet(f"color: {COLORS['success']}; font-size: 13px;")
            self._settings_auth_btn.setText("Disconnect")
        else:
            self._settings_auth_status.setText("Not connected")
            self._settings_auth_status.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 13px;")
            self._settings_auth_btn.setText("Authenticate")

    def _toggle_auth(self):
        from ..user_auth import UserTokenManager, start_oauth_flow

        user_tm = UserTokenManager()
        if user_tm.is_authenticated():
            user_tm.revoke()
            self._refresh_auth_status()
            self.status_message.emit("Disconnected from WarcraftLogs")
            return

        client_id = self.client_id_input.text().strip()
        if not client_id:
            QMessageBox.warning(self, "Missing Credentials", "Please enter a Client ID first.")
            return

        self._settings_auth_btn.setEnabled(False)
        self._settings_auth_btn.setText("Waiting...")
        self.status_message.emit("Opening browser for WarcraftLogs authentication...")

        self._oauth_server, self._oauth_state = start_oauth_flow(client_id)

        from .reference_view import _AuthWaitThread

        if getattr(self, "_auth_wait_thread", None) and self._auth_wait_thread.isRunning():
            return

        self._auth_wait_thread = _AuthWaitThread(self._oauth_server, self._oauth_state)
        self._auth_wait_thread.auth_complete.connect(self._on_settings_auth_complete)
        self._auth_wait_thread.auth_error.connect(self._on_settings_auth_error)
        self._auth_wait_thread.start()

    def _on_settings_auth_complete(self, code: str):
        from ..user_auth import UserTokenManager

        client_id = self.client_id_input.text().strip()
        client_secret = self.client_secret_input.text().strip()
        try:
            user_tm = UserTokenManager()
            user_tm.complete_auth(code, client_id, client_secret)
        except Exception as e:
            self._settings_auth_btn.setEnabled(True)
            self._refresh_auth_status()
            QMessageBox.warning(self, "Authentication Failed", f"Token exchange failed:\n{e}")
            return

        self._settings_auth_btn.setEnabled(True)
        self._refresh_auth_status()
        self.status_message.emit("Successfully authenticated with WarcraftLogs!")

    def _on_settings_auth_error(self, error: str):
        self._settings_auth_btn.setEnabled(True)
        self._refresh_auth_status()
        QMessageBox.warning(self, "Authentication Failed", error)

    def _test_connection(self):
        client_id = self.client_id_input.text().strip()
        client_secret = self.client_secret_input.text().strip()
        if not client_id or not client_secret:
            QMessageBox.warning(self, "Missing Credentials", "Enter Client ID and Client Secret before testing.")
            return

        self._test_auth_btn.setEnabled(False)
        self._test_auth_btn.setText("Testing...")
        self._test_result_label.setText("Connecting to WarcraftLogs...")
        self._test_result_label.setStyleSheet(f"color: {COLORS['text_dim']}; font-size: 12px;")
        self._test_result_label.setVisible(True)

        self._test_thread = _TestAuthThread(client_id, client_secret)
        self._test_thread.success.connect(self._on_test_success)
        self._test_thread.failed.connect(self._on_test_failed)
        self._test_thread.start()

    def _on_test_success(self):
        self._test_auth_btn.setEnabled(True)
        self._test_auth_btn.setText("Test Connection")
        self._test_result_label.setText("Connection successful")
        self._test_result_label.setStyleSheet(f"color: {COLORS['success']}; font-size: 12px; font-weight: bold;")
        self.status_message.emit("API connection test passed")

    def _on_test_failed(self, error: str):
        self._test_auth_btn.setEnabled(True)
        self._test_auth_btn.setText("Test Connection")
        self._test_result_label.setText(f"Failed: {error}")
        self._test_result_label.setStyleSheet(f"color: {COLORS['error']}; font-size: 12px; font-weight: bold;")
        self.status_message.emit("API connection test failed")


class _TestAuthThread(QThread):
    success = Signal()
    failed = Signal(str)

    def __init__(self, client_id: str, client_secret: str):
        super().__init__()
        self._client_id = client_id
        self._client_secret = client_secret

    def run(self):
        from wcl_core.auth import TokenManager
        from wcl_core.common.errors import AuthenticationError

        try:
            tm = TokenManager(self._client_id, self._client_secret)
            tm.get_token()
            self.success.emit()
        except AuthenticationError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(str(e))
