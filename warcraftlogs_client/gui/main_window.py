"""
Main application window with sidebar navigation and drill-down support.
"""

import os
import sqlite3
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCursor, QFont, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)
from wcl_core.common.errors import ConfigurationError

from ..database import PerformanceDB
from ..services import (
    AppContext,
    CharacterService,
    GameService,
    OnboardingService,
    ProfileService,
    SearchService,
    SetupError,
)
from ..version import __version__
from .characters_hub import CharactersHub
from .command_palette import CommandPalette
from .console_widget import ConsoleDock
from .export import ChartContextMenu, export_report_dialog, report_title, save_all_charts, view_charts
from .game_switcher import GameSwitcher
from .home_view import HomeView, default_home_service, desktop_context
from .insights_view import InsightsView
from .nav_stack import NavigationStack
from .profile_switcher import ProfileSwitcher
from .raid_analysis_widget import RaidAnalysisWidget
from .raid_group_view import RaidGroupView
from .raids_hub import RaidsHub
from .settings_view import SettingsView
from .setup_wizard import SetupWizard
from .styles import COLORS
from .welcome_tour import WELCOME_STEPS, TourStep, WelcomeTour


class _UpdateCheckWorker(QThread):
    """Runs the update check off the main thread."""

    update_available = Signal(object)  # UpdateInfo or None

    def __init__(self, force: bool = False, parent=None):
        super().__init__(parent)
        self._force = force

    def run(self):
        from ..updater import check_for_update

        info = check_for_update(force=self._force)
        if info:
            self.update_available.emit(info)


class MainWindow(QMainWindow):
    theme_changed = Signal(object)  # Theme: Settings applied a new one; the app rebuilds the window in it

    def __init__(self):
        super().__init__()
        self.setWindowTitle("WarcraftLogs Analyzer")
        self.setMinimumSize(1440, 960)
        self.resize(1800, 1140)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Sidebar ──
        self._sidebar = QWidget()
        self._sidebar.setFixedWidth(200)
        self._sidebar.setStyleSheet(f"QWidget {{ background-color: {COLORS['bg_mid']}; }}")
        self._sidebar_expanded = True
        sidebar_layout = QVBoxLayout(self._sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        title_row = QWidget()
        title_row.setFixedHeight(60)
        title_row.setStyleSheet(f"background-color: {COLORS['bg_card']};")
        title_row_layout = QHBoxLayout(title_row)
        title_row_layout.setContentsMargins(0, 0, 4, 0)
        title_row_layout.setSpacing(0)

        self._sidebar_title = QLabel("WCL Analyzer")
        self._sidebar_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sidebar_title.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        self._sidebar_title.setStyleSheet(f"color: {COLORS['text_gold']}; background: transparent; padding: 10px;")
        title_row_layout.addWidget(self._sidebar_title, 1)

        self._sidebar_toggle = QPushButton("«")
        self._sidebar_toggle.setFixedSize(28, 28)
        self._sidebar_toggle.setToolTip("Toggle sidebar (Ctrl+B)")
        self._sidebar_toggle.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {COLORS["text_dim"]};
                border: 1px solid {COLORS["border"]};
                border-radius: 4px;
                font-size: 14px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {COLORS["bg_hover"]};
                color: {COLORS["text"]};
            }}
        """)
        self._sidebar_toggle.clicked.connect(self._toggle_sidebar)
        title_row_layout.addWidget(self._sidebar_toggle)

        sidebar_layout.addWidget(title_row)

        self.nav_list = QListWidget()
        self.nav_list.setIconSize(QSize(20, 20))
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {COLORS["bg_mid"]};
                color: {COLORS["text"]};
                border: none;
                font-size: 13px;
                padding-top: 10px;
            }}
            QListWidget::item {{
                padding: 14px 20px;
                border-left: 3px solid transparent;
            }}
            QListWidget::item:selected {{
                background-color: {COLORS["bg_card"]};
                border-left: 3px solid {COLORS["accent"]};
                color: {COLORS["text_gold"]};
            }}
            QListWidget::item:hover:!selected {{
                background-color: {COLORS["bg_card"]};
            }}
        """)

        nav_items = [
            ("Home", "Your customisable home page (Ctrl+1)"),
            ("Raids", "Download, browse, diff, and compare raids (Ctrl+2)"),
            ("Characters", "Search, profile, and compare characters (Ctrl+3)"),
            ("Insights", "Performance trends and boss analytics (Ctrl+4)"),
            ("Raid Groups", "Manage raid groups and members (Ctrl+5)"),
        ]
        for name, tooltip in nav_items:
            item = QListWidgetItem(name)
            item.setToolTip(tooltip)
            item.setSizeHint(QSize(200, 48))
            self.nav_list.addItem(item)

        sidebar_layout.addWidget(self.nav_list, 1)

        self._settings_btn = QPushButton("Settings")
        self._settings_btn.setToolTip("Settings (Ctrl+,)")
        self._settings_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS["bg_card"]};
                color: {COLORS["text_dim"]};
                border: none;
                border-top: 1px solid {COLORS["border"]};
                padding: 14px 20px;
                font-size: 13px;
                font-weight: normal;
                text-align: left;
                border-radius: 0;
            }}
            QPushButton:hover {{
                background-color: {COLORS["bg_hover"]};
                color: {COLORS["text"]};
            }}
        """)
        self._settings_btn.clicked.connect(self._show_settings)
        sidebar_layout.addWidget(self._settings_btn)

        self._version_label = QLabel(f"v{__version__}")
        self._version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._version_label.setStyleSheet(f"color: {COLORS['text_dim']}; padding: 10px; font-size: 11px;")
        sidebar_layout.addWidget(self._version_label)

        layout.addWidget(self._sidebar)

        # ── Content area ──
        content_wrapper = QWidget()
        content_layout = QVBoxLayout(content_wrapper)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        top_bar = QWidget()
        top_bar.setFixedHeight(60)
        top_bar.setStyleSheet(f"background-color: {COLORS['bg_card']};")
        top_bar_layout = QHBoxLayout(top_bar)
        top_bar_layout.setContentsMargins(16, 8, 16, 8)

        # One desktop context for the window, so switching profile reaches every view built on it.
        self._ctx = desktop_context()
        profiles = ProfileService.desktop(self._ctx)
        # Raids stored before eras were tagged would show under every game; tag them before anything is listed.
        profiles.tag_untagged_raids()
        self.profile_switcher = ProfileSwitcher(profiles)
        top_bar_layout.addWidget(self.profile_switcher)
        self.game_switcher = GameSwitcher(GameService.desktop(self._ctx))
        top_bar_layout.addWidget(self.game_switcher)

        self._guild_name_label = QLabel()
        self._guild_name_label.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        self._guild_name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._guild_name_label.setStyleSheet(f"color: {COLORS['text_gold']}; background: transparent;")
        top_bar_layout.addWidget(self._guild_name_label, 1)

        self._search_btn = QPushButton("Search")
        self._search_btn.setProperty("secondary", True)
        self._search_btn.setFixedHeight(32)
        self._search_btn.setToolTip("Find a view, a raid, or a tab of a raid such as kara healing (Ctrl+F)")
        self._search_btn.clicked.connect(self._open_command_palette)
        top_bar_layout.addWidget(self._search_btn)

        self._export_btn = QPushButton("Export")
        self._export_btn.setProperty("secondary", True)
        self._export_btn.setFixedHeight(32)
        self._export_btn.setToolTip("Export this page as a report, or its charts as images (Ctrl+E)")
        self._export_menu = QMenu(self._export_btn)
        self._export_menu.addAction("Report as PDF…", lambda: self.export_report("pdf"))
        self._export_menu.addAction("Report as Markdown…", lambda: self.export_report("md"))
        self._export_menu.addAction("Report as JSON…", lambda: self.export_report("json"))
        self._export_menu.addSeparator()
        self._export_menu.addAction("Charts as images (PNG + SVG)…", self.export_charts)
        self._export_btn.setMenu(self._export_menu)
        top_bar_layout.addWidget(self._export_btn)

        self.guild_logo_label = QLabel()
        self.guild_logo_label.setFixedSize(44, 44)
        self.guild_logo_label.setScaledContents(True)
        self.guild_logo_label.setStyleSheet("background: transparent;")
        self._load_guild_logo()
        top_bar_layout.addWidget(self.guild_logo_label)

        content_layout.addWidget(top_bar)

        # ── Navigation stack (replaces plain QStackedWidget) ──
        self.stack = NavigationStack()
        self.stack.setStyleSheet(f"QStackedWidget {{ background-color: {COLORS['bg_dark']}; }}")

        self.home_view = HomeView(default_home_service(self._ctx))
        self.raids_hub = RaidsHub()
        self._characters = CharacterService(self._ctx)
        self.characters_hub = CharactersHub(characters=self._characters)
        self.insights_view = InsightsView()
        self.raid_group_view = RaidGroupView()
        self.settings_view = SettingsView(ctx=self._ctx)

        self.stack.addWidget(self.home_view)
        self.stack.addWidget(self.raids_hub)
        self.stack.addWidget(self.characters_hub)
        self.stack.addWidget(self.insights_view)
        self.stack.addWidget(self.raid_group_view)
        self.stack.set_base_count(5)

        # Settings is outside the main nav — shown via _show_settings
        self.stack.addWidget(self.settings_view)

        content_layout.addWidget(self.stack, 1)
        layout.addWidget(content_wrapper, 1)

        # ── Status bar ──
        self.status_bar = QStatusBar()
        self.status_bar.setStyleSheet(f"""
            QStatusBar {{
                background-color: {COLORS["bg_card"]};
                color: {COLORS["text_dim"]};
                font-size: 11px;
                padding: 2px 10px;
            }}
        """)
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready")

        # ── Console dock ──
        self._console_dock = ConsoleDock(self)
        self._console_dock.setVisible(False)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self._console_dock)

        self._console_btn = QPushButton("Console")
        self._console_btn.setFixedSize(70, 20)
        self._console_btn.setToolTip("Toggle console log (Ctrl+`)")
        self._console_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS["bg_input"]};
                color: {COLORS["text_dim"]};
                border: 1px solid {COLORS["border"]};
                border-radius: 3px;
                font-size: 11px;
                font-weight: bold;
                padding: 0;
            }}
            QPushButton:hover {{
                background-color: {COLORS["bg_hover"]};
                color: {COLORS["text"]};
            }}
        """)
        self._console_btn.clicked.connect(self._toggle_console)
        self.status_bar.addPermanentWidget(self._console_btn)

        # Right-click any chart, in any view, to save it as PNG or SVG or copy it.
        self._chart_menu = ChartContextMenu(on_saved=self.status_bar.showMessage, parent=self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._chart_menu)

        # ── Connect signals ──
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        self.nav_list.setCurrentRow(0)

        self.home_view.status_message.connect(self.status_bar.showMessage)
        self.home_view.open_raid.connect(self._drill_into_raid)
        self.home_view.open_character.connect(self._drill_into_character_history)
        self.home_view.open_player_page.connect(self._open_player_page)
        self.home_view.run_action.connect(self._handle_palette_command)

        self.raids_hub.status_message.connect(self.status_bar.showMessage)
        self.raids_hub.open_raid.connect(self._drill_into_raid)
        self.raids_hub.raid_downloaded.connect(self._on_raid_downloaded)

        self.characters_hub.status_message.connect(self.status_bar.showMessage)
        self.characters_hub.analyze_report.connect(self._analyze_report)
        self.characters_hub.open_raid.connect(self._drill_into_raid)

        self.insights_view.status_message.connect(self.status_bar.showMessage)

        self.raid_group_view.status_message.connect(self.status_bar.showMessage)
        self.raid_group_view.open_raid.connect(self._drill_into_raid)

        self.settings_view.status_message.connect(self._on_settings_saved)
        self.settings_view.setup_requested.connect(self.open_setup)
        self.settings_view.tour_requested.connect(self.start_tour)
        self.settings_view.appearance_panel.theme_applied.connect(self.theme_changed)
        self.settings_view.identity_panel.eras_changed.connect(self._on_eras_changed)
        self.settings_view.profiles_panel.profiles_changed.connect(self._on_profiles_edited)
        self.profile_switcher.profile_changed.connect(self._on_profile_changed)
        self.game_switcher.game_changed.connect(self._on_game_changed)

        self._load_guild_info()

        self._pending_update = None
        self._update_label = None
        self._auto_check_updates()
        self._setup_shortcuts()

    def _setup_shortcuts(self):
        for i in range(5):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            shortcut.activated.connect(lambda idx=i: self.nav_list.setCurrentRow(idx))
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self._show_settings)
        QShortcut(QKeySequence("Ctrl+B"), self).activated.connect(self._toggle_sidebar)
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(self._open_command_palette)
        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(self._open_command_palette)
        QShortcut(QKeySequence("Ctrl+`"), self).activated.connect(self._toggle_console)
        QShortcut(QKeySequence("Ctrl+E"), self).activated.connect(self._show_export_menu)

    def _show_export_menu(self):
        self._export_menu.exec(self._export_btn.mapToGlobal(self._export_btn.rect().bottomLeft()))

    def _export_title(self) -> str:
        """The page's name for a report: the sidebar section, or a drilled-in view's own heading."""
        view = self.stack.currentWidget()
        if self.stack.current_depth() == 0:
            item = self.nav_list.currentItem()
            return item.text() if item is not None and item.isSelected() else "Settings"
        return report_title(view, fallback="Report")

    def export_report(self, fmt: str):
        view = self.stack.currentWidget()
        try:
            path = export_report_dialog(self, view, self._export_title(), fmt)
        except (OSError, ValueError) as e:
            self.status_bar.showMessage(f"Export failed: {e}")
            return
        if path:
            self.status_bar.showMessage(f"Report exported to {path}")

    def export_charts(self):
        view = self.stack.currentWidget()
        if not view_charts(view):
            self.status_bar.showMessage("This page has no charts to export")
            return
        folder = QFileDialog.getExistingDirectory(self, "Export Charts To")
        if not folder:
            return
        try:
            written = save_all_charts(view, Path(folder))
        except OSError as e:
            self.status_bar.showMessage(f"Export failed: {e}")
            return
        self.status_bar.showMessage(f"Exported {len(written)} chart images to {folder}")

    def _open_command_palette(self):
        reports = SearchService(self._ctx).index()
        if reports.error:
            self.status_bar.showMessage(f"Raid search unavailable: {reports.error}")
        palette = CommandPalette(self, reports=reports)
        palette.navigate.connect(self._handle_palette_command)
        palette.open_report.connect(self._open_report_tab)
        palette.analyze_report.connect(self._analyze_report)
        palette.exec()

    def _open_report_tab(self, report_id: str, tab: str):
        widget = self._drill_into_raid(report_id)
        if widget is not None and tab and not widget.show_tab(tab):
            self.status_bar.showMessage(f"This raid has no {tab} data")

    def _handle_palette_command(self, key: str):
        commands = {
            "home": lambda: self.nav_list.setCurrentRow(0),
            "raids": lambda: self.nav_list.setCurrentRow(1),
            "raids.download": lambda: (self.nav_list.setCurrentRow(1), self.raids_hub._tabs.setCurrentIndex(0)),
            "raids.browse": lambda: (self.nav_list.setCurrentRow(1), self.raids_hub._tabs.setCurrentIndex(1)),
            "raids.diff": lambda: (self.nav_list.setCurrentRow(1), self.raids_hub._tabs.setCurrentIndex(2)),
            "raids.reference": lambda: (self.nav_list.setCurrentRow(1), self.raids_hub._tabs.setCurrentIndex(3)),
            "characters": lambda: self.nav_list.setCurrentRow(2),
            "characters.my": lambda: (self.nav_list.setCurrentRow(2), self.characters_hub._show_my_character()),
            "characters.compare": lambda: (self.nav_list.setCurrentRow(2), self.characters_hub._show_compare()),
            "characters.player": lambda: (self.nav_list.setCurrentRow(2), self.characters_hub._show_player_page()),
            "insights": lambda: self.nav_list.setCurrentRow(3),
            "raid_groups": lambda: self.nav_list.setCurrentRow(4),
            "settings": self._show_settings,
            "setup": self.open_setup,
            "tour": self.start_tour,
            "toggle_sidebar": self._toggle_sidebar,
            "export.pdf": lambda: self.export_report("pdf"),
            "export.md": lambda: self.export_report("md"),
            "export.json": lambda: self.export_report("json"),
            "export.charts": self.export_charts,
        }
        action = commands.get(key)
        if action:
            action()

    def _toggle_sidebar(self):
        self._sidebar_expanded = not self._sidebar_expanded
        if self._sidebar_expanded:
            self._sidebar.setFixedWidth(200)
            self._sidebar_toggle.setText("«")
            self._sidebar_title.setVisible(True)
            self._settings_btn.setText("Settings")
            self._version_label.setVisible(True)
        else:
            self._sidebar.setFixedWidth(48)
            self._sidebar_toggle.setText("»")
            self._sidebar_title.setVisible(False)
            self._settings_btn.setText("")
            self._version_label.setVisible(False)

    def _auto_check_updates(self):
        from ..updater import self_update_supported, take_update_failure

        if not self_update_supported():
            return
        failure = take_update_failure()
        if failure:
            self.status_bar.showMessage(failure)
        if not self._ctx.config.get("auto_check_updates", True):
            return
        QTimer.singleShot(3000, self._run_update_check)

    def _run_update_check(self, force: bool = False):
        if getattr(self, "_update_worker", None) and self._update_worker.isRunning():
            return

        self._update_worker = _UpdateCheckWorker(force=force, parent=self)
        self._update_worker.update_available.connect(self._on_update_available)
        self._update_worker.start()

    def _on_update_available(self, info):
        self._pending_update = info
        if self._update_label:
            self._update_label.deleteLater()

        self._update_label = QLabel(f"  Update available: v{info.version} — click to update  ")
        self._update_label.setStyleSheet(f"""
            QLabel {{
                color: {COLORS["accent"]};
                font-size: 11px;
                font-weight: bold;
                padding: 2px 8px;
                background: transparent;
            }}
            QLabel:hover {{
                color: {COLORS["accent_hover"]};
                text-decoration: underline;
            }}
        """)
        self._update_label.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._update_label.mousePressEvent = lambda _: self._show_update_dialog()
        self.status_bar.addPermanentWidget(self._update_label)

    def _show_update_dialog(self):
        if not self._pending_update:
            return
        from .update_dialog import UpdateDialog

        dlg = UpdateDialog(self._pending_update, parent=self)
        dlg.exec()

    def _open_player_page(self, name: str, server: str, region: str):
        self._handle_palette_command("characters.player")
        self.characters_hub.player_page_view.prefill(name, server, region)

    def _on_nav_changed(self, index: int):
        self.stack.show_base_page(index)

    def _drill_into_raid(self, report_id: str) -> RaidAnalysisWidget | None:
        try:
            with PerformanceDB() as db:
                analysis = db.get_raid_analysis(report_id)
        except (sqlite3.Error, OSError) as e:
            self.status_bar.showMessage(f"Failed to load raid: {e}")
            return None

        if not analysis:
            self.status_bar.showMessage(f"Raid {report_id} not found in database")
            return None

        widget = RaidAnalysisWidget(analysis)
        widget.status_message.connect(self.status_bar.showMessage)
        widget.request_back.connect(self.stack.pop_view)
        widget.navigate_to_character.connect(self._drill_into_character_history)
        widget.raid_deleted.connect(self._on_raid_deleted)
        widget.raid_refreshed.connect(self._on_raid_refreshed)
        widget.cross_analyze.connect(self._drill_into_cross_analysis)
        widget.deep_dive.connect(self._drill_into_deep_dive)
        self.stack.push_view(widget)
        return widget

    def _drill_into_deep_dive(self, report_id: str, encounter_index: int):
        from .encounter_deep_dive_view import EncounterDeepDiveView

        try:
            with PerformanceDB() as db:
                analysis = db.get_raid_analysis(report_id)
        except (sqlite3.Error, OSError) as e:
            self.status_bar.showMessage(f"Failed to load raid: {e}")
            return

        if not analysis or not analysis.encounters:
            self.status_bar.showMessage("No encounter data available for deep dive")
            return

        try:
            # A fresh context, so credentials saved since start-up apply; the raid's own site, whatever profile is on.
            client = AppContext.desktop().client_for(analysis.metadata.game_version)
        except Exception as e:
            self.status_bar.showMessage(f"Failed to create API client: {e}")
            return

        widget = EncounterDeepDiveView(
            client=client,
            report_id=report_id,
            encounters=analysis.encounters,
            composition=analysis.composition,
            consumable_usage=analysis.consumables,
            initial_index=encounter_index,
        )
        widget.status_message.connect(self.status_bar.showMessage)
        widget.request_back.connect(self.stack.pop_view)
        self.stack.push_view(widget)

    def _drill_into_cross_analysis(self, report_id: str):
        from .raid_cross_analysis_widget import RaidCrossAnalysisWidget

        widget = RaidCrossAnalysisWidget(report_id)
        widget.status_message.connect(self.status_bar.showMessage)
        widget.request_back.connect(self.stack.pop_view)
        widget.open_raid.connect(self._drill_into_raid)
        self.stack.push_view(widget)

    def _drill_into_character_history(self, name: str):
        from .character_history_widget import CharacterHistoryWidget

        widget = CharacterHistoryWidget(name, characters=self._characters)
        widget.status_message.connect(self.status_bar.showMessage)
        widget.request_back.connect(self.stack.pop_view)
        self.stack.push_view(widget)

    def _on_raid_downloaded(self):
        pass

    def _on_game_changed(self, label: str):
        # The site and guild changed in config.json; the views, the header and Settings read them again, so an
        # unrelated save there cannot write the old game's guild or site back. Reports queued for the old site stop.
        self._reload_config()
        self.settings_view.reload_config()
        self.characters_hub.character_view.reload_config()
        self.raids_hub.download_view.stop_batch()
        self.raids_hub.download_view.profile_changed()
        self.profile_switcher.reload()  # the raid count is the new game's
        self._refresh_scoped_views()
        self._guild_name_label.setText("")
        self._load_guild_info()
        self.status_bar.showMessage(
            f"Game: {label}. Its raids are shown, and imports come from its Warcraft Logs site."
        )

    def _on_profile_changed(self, name: str):
        self.game_switcher.refresh()  # a profile naming its own game locks the toggle on that game
        self._refresh_scoped_views()
        self.raids_hub.download_view.profile_changed()
        self._load_guild_info()
        # The top bar keeps showing the profile and its count; the status bar only notes the switch, after the
        # views' own messages.
        self.status_bar.showMessage(f"Raid profile: {name}")

    def _on_profiles_edited(self):
        # Settings added or deleted a profile; deleting the active one switches the app back to all raids.
        before = self.profile_switcher.combo.currentData()
        self.profile_switcher.reload()
        if self.profile_switcher.combo.currentData() != before:
            self._on_profile_changed(self.profile_switcher.active_name())

    def _on_raid_deleted(self, report_id: str):
        pass

    def _on_raid_refreshed(self, report_id: str):
        self.stack.pop_view()
        self._drill_into_raid(report_id)

    def _toggle_console(self):
        visible = not self._console_dock.isVisible()
        self._console_dock.setVisible(visible)

    def _show_settings(self):
        self.nav_list.clearSelection()
        self.stack.show_base_page(5)

    def _analyze_report(self, report_code: str):
        self.nav_list.setCurrentRow(1)
        self.raids_hub.download_view._report_input.setText(report_code)
        self.raids_hub.download_view._analyze_single()

    def _load_guild_logo(self):
        from wcl_core import paths

        logo_path = str(paths.get_logo_path())

        if os.path.exists(logo_path):
            pixmap = QPixmap(logo_path)
            self.guild_logo_label.setPixmap(pixmap)
        else:
            self.guild_logo_label.setText("")

    def _refresh_scoped_views(self):
        """Re-read every view that counts only the active profile's raids, including pushed history views."""
        from .character_history_widget import CharacterHistoryWidget

        self.home_view.refresh()
        self.raids_hub.raids_view.refresh()
        self.characters_hub.refresh()
        for view in self.stack.drill_views():
            if isinstance(view, CharacterHistoryWidget):
                view.refresh()

    def _on_eras_changed(self):
        # Tagged raids leave the profiles they don't belong to, so the count and the scoped views change.
        self.profile_switcher.reload()
        self._refresh_scoped_views()

    def _on_settings_saved(self, msg: str):
        self.status_bar.showMessage(msg)
        if "saved" in msg.lower():
            self._reload_config()
            self.game_switcher.refresh()  # Settings or setup may have moved the guild to another game
            self._load_guild_info()

    def offer_setup(self) -> bool:
        """Open first-run setup when there are no Warcraft Logs API keys yet; True when it opened.

        Saving setup then offers the welcome tour once; "Set up later" leaves the offer for the run that saves it.
        """
        try:
            needed = OnboardingService.desktop().needs_setup()
        except SetupError as e:  # a broken config.json: Settings says what is wrong with it
            self.status_bar.showMessage(str(e))
            return False
        if needed and self.open_setup():
            self.offer_tour()
        return needed

    def offer_tour(self) -> bool:
        """Start the welcome tour unless it has been offered before; True when it started."""
        onboarding = OnboardingService.desktop()
        try:
            if not onboarding.tour_due():
                return False
            onboarding.mark_tour_seen()  # offered once, whether it is taken or skipped
        except SetupError as e:
            self.status_bar.showMessage(str(e))
            return False
        self.start_tour()
        return True

    def start_tour(self) -> None:
        """Walk through the main parts of the window; it ends on the section and Raids tab it started on.

        The window's shortcuts are off while it runs, so only the tour's own keys move between its steps.
        """
        if getattr(self, "_tour", None) is not None:
            return
        row = -1 if self.stack.currentWidget() is self.settings_view else self.nav_list.currentRow()
        raids_tab = self.raids_hub._tabs.currentIndex()
        shortcuts = [s for s in self.findChildren(QShortcut) if s.isEnabled()]
        for shortcut in shortcuts:
            shortcut.setEnabled(False)
        self._tour = WelcomeTour(self, self._tour_steps())
        self._tour.finished.connect(lambda _completed: self._end_tour(row, raids_tab, shortcuts))
        self._tour.start()

    def _end_tour(self, row: int, raids_tab: int, shortcuts: list[QShortcut]) -> None:
        self._tour = None
        for shortcut in shortcuts:
            shortcut.setEnabled(True)
        self.raids_hub._tabs.setCurrentIndex(raids_tab)
        if row >= 0:
            self.nav_list.setCurrentRow(row)
        else:
            self._show_settings()

    def _tour_steps(self) -> list[TourStep]:
        """Each step of ``WELCOME_STEPS`` with the page it opens and the part of the window it points at."""
        download = self.raids_hub.download_view
        view = self.characters_hub.character_view
        bindings = {
            "welcome": (None, lambda: self.nav_list.setCurrentRow(0)),
            "settings": (lambda: self._settings_btn, self._show_settings),
            "download": (
                lambda: [download._report_input, download._fetch_btn, download._analyze_new_btn],
                lambda: self._handle_palette_command("raids.download"),
            ),
            "browse": (lambda: self.raids_hub._tabs.tabBar(), lambda: self._handle_palette_command("raids.browse")),
            "search": (lambda: self._search_btn, None),
            "character": (
                lambda: [view._my_characters_section, view._config_section],
                lambda: self._handle_palette_command("characters.my"),
            ),
            "profile": (lambda: self.profile_switcher, lambda: self.nav_list.setCurrentRow(0)),
            "export": (lambda: self._export_btn, None),
            "navigate": (lambda: self.nav_list, None),
        }
        return [TourStep(copy, *bindings[copy.key]) for copy in WELCOME_STEPS]

    def open_setup(self) -> bool:
        """The setup window: API keys, then the guild. Saving reloads config and the guild header; True when saved."""
        wizard = SetupWizard(OnboardingService.desktop(), parent=self)
        wizard.saved.connect(self._on_setup_saved)
        saved = wizard.exec() == SetupWizard.DialogCode.Accepted
        wizard.deleteLater()
        return saved

    def _on_setup_saved(self, msg: str) -> None:
        self.settings_view.reload_config()
        self._on_settings_saved(msg)

    def _reload_config(self) -> None:
        """Give the window's context the config just saved, so its next Warcraft Logs call uses the new keys."""
        try:
            self._ctx.reload_config()
        except ConfigurationError as e:
            self.status_bar.showMessage(f"Saved, but config.json does not load: {e}")

    def _load_guild_info(self):
        """Show the guild imports come from: the active profile's, else the configured one."""
        from .worker import GuildInfoWorker, import_guild

        guild_id = import_guild()
        if guild_id is None:
            return
        if getattr(self, "_guild_info_worker", None) and self._guild_info_worker.isRunning():
            self._guild_info_stale = True  # a switch while it runs: ask again when it lands
            return

        self._guild_info_stale = False
        self._guild_info_worker = GuildInfoWorker(guild_id)
        self._guild_info_worker.finished.connect(self._on_guild_info_loaded)
        self._guild_info_worker.start()

    def closeEvent(self, event):
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self._chart_menu)
        self._console_dock.cleanup()
        self.profile_switcher.wait_for_counts()
        self.settings_view.identity_panel.wait_for_tagging()
        worker_attrs = ("_worker", "_guild_worker", "_wowhead_worker", "_auth_wait_thread")
        views = [
            self,
            self.home_view,
            self.raids_hub.download_view,
            self.characters_hub.character_view,
            self.raids_hub.reference_view,
            self.settings_view,
        ]
        workers = []
        for view in views:
            for attr in worker_attrs:
                w = getattr(view, attr, None)
                if w and w.isRunning():
                    w.quit()
                    workers.append(w)
        for attr in ("_guild_info_worker", "_update_worker"):
            w = getattr(self, attr, None)
            if w and w.isRunning():
                w.quit()
                workers.append(w)
        for w in workers:
            w.wait(5000)
        super().closeEvent(event)

    def _on_guild_info_loaded(self, info: dict):
        if getattr(self, "_guild_info_stale", False):
            QTimer.singleShot(0, self._load_guild_info)
        name = info.get("name", "")
        server = info.get("server", "")
        if name and server:
            self._guild_name_label.setText(f"<{name}>  {server}")
        elif name:
            self._guild_name_label.setText(f"<{name}>")
        else:
            self._guild_name_label.setText("")
