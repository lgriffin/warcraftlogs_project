"""
Game toggle for the top bar: WoW Forever (the default), Classic Era or TBC Anniversary.

The choices and the switch go through ``GameService``; it keeps each game's guild in config.json, so switching back
brings the guild back. While a raid profile that names its own game is active the toggle shows that game and is
disabled, because the profile's site wins.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMessageBox, QWidget

from ..services import GameService, SetupError
from .styles import COLORS

TOOLTIP = (
    "Game: the Warcraft Logs site raids are imported from, and the only game whose raids are listed."
    " Each game keeps its own guild, and the choice is kept for the next start."
)


def locked_tooltip(profile: str) -> str:
    return f"The {profile} profile names its own game. Switch profile to All raids to change game here."


class GameSwitcher(QWidget):
    """A combo of the games the app can import from, showing the one in use."""

    game_changed = Signal(str)  # the game's label

    def __init__(self, service: GameService, parent=None):
        super().__init__(parent)
        self._service = service
        self._loading = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        label = QLabel("Game")
        label.setStyleSheet(f"color: {COLORS['text_dim']}; background: transparent;")
        layout.addWidget(label)
        self.combo = QComboBox()
        self.combo.setMinimumWidth(140)
        self.combo.setStyleSheet(
            f"QComboBox {{ background-color: {COLORS['bg_input']}; color: {COLORS['text']};"
            f" border: 1px solid {COLORS['border']}; border-radius: 4px; padding: 4px 8px; }}"
        )
        for choice in service.choices():
            self.combo.addItem(choice.label, choice.game_version)
        layout.addWidget(self.combo)
        self.combo.currentIndexChanged.connect(self._on_index_changed)
        self.refresh()

    def refresh(self) -> None:
        """Show the game in use, and lock the toggle while the active profile names its own."""
        self._loading = True
        try:
            self._show_current()
        except SetupError as e:  # config.json does not read: Settings shows why
            self.combo.setEnabled(False)
            self.combo.setToolTip(f"Game unavailable: {e}")
        finally:
            self._loading = False

    def _show_current(self) -> None:
        current = self._service.current()
        index = self.combo.findData(current)
        if index < 0:  # a profile on a site the toggle does not offer (Season of Discovery, retail)
            self.combo.addItem(self._service.label(), current)
            index = self.combo.count() - 1
        self.combo.setCurrentIndex(index)
        locked = self._service.locked_by()
        self.combo.setEnabled(locked is None)
        self.combo.setToolTip(locked_tooltip(locked) if locked else TOOLTIP)

    def _on_index_changed(self, index: int) -> None:
        if self._loading or index < 0:
            return
        try:
            changed = self._service.switch(self.combo.itemData(index))
        except SetupError as e:
            QMessageBox.warning(self, "Game not switched", str(e))
            self.refresh()
            return
        if changed:
            self.game_changed.emit(self._service.label())
