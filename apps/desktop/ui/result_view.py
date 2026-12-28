"""Ranked results and an on-demand pose comparison."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from apps.desktop.i18n import normalize_lang, tr
from apps.desktop.ui.comparison import PoseComparisonWidget
from apps.desktop.ui.stage_widgets import (
    format_score,
    size_text,
    stage_card,
    stars_for_accuracy,
    text_size,
)
from apps.desktop.ui.theme import COLORS


class ResultView(QWidget):
    menu_requested = Signal()
    replay_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lang = "en"
        self._payload = {}
        self._cards = []
        self.pages = QStackedWidget()
        self.summary_page = QWidget()
        self.moves_page = QWidget()
        self.pages.addWidget(self.summary_page)
        self.pages.addWidget(self.moves_page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.pages)

        self.title_label = QLabel(objectName="title")
        self.title_label.setAlignment(Qt.AlignCenter)
        self.subtitle = QLabel(objectName="subtitle")
        self.subtitle.setAlignment(Qt.AlignCenter)
        self.subtitle.setTextFormat(Qt.PlainText)
        self.subtitle.setWordWrap(True)
        self.cards_row = QHBoxLayout()
        self.cards_row.setSpacing(14)
        self.replay_btn = QPushButton(objectName="primary")
        self.replay_btn.clicked.connect(self.replay_requested)
        self.menu_btn = QPushButton()
        self.menu_btn.clicked.connect(self.menu_requested)
        self.see_moves_btn = QPushButton(objectName="seeMovesButton")
        self.see_moves_btn.clicked.connect(self.open_moves)
        self.see_moves_btn.setEnabled(False)
        buttons = QHBoxLayout()
        buttons.addStretch()
        for button in (self.menu_btn, self.see_moves_btn, self.replay_btn):
            buttons.addWidget(button)
        buttons.addStretch()

        summary = QVBoxLayout(self.summary_page)
        summary.setContentsMargins(28, 22, 28, 24)
        summary.addStretch(1)
        summary.addWidget(self.title_label)
        summary.addWidget(self.subtitle)
        summary.addSpacing(24)
        summary.addLayout(self.cards_row)
        summary.addSpacing(24)
        summary.addLayout(buttons)
        summary.addStretch(2)

        self.comparison = PoseComparisonWidget(language=self._lang)
        self.moves_title = QLabel(objectName="title")
        self.moves_back = QPushButton()
        self.moves_back.clicked.connect(self.close_moves)
        moves = QVBoxLayout(self.moves_page)
        moves.setContentsMargins(24, 16, 24, 18)
        moves.addWidget(self.moves_title)
        moves.addWidget(self.comparison, 1)
        moves.addWidget(self.moves_back, 0, Qt.AlignLeft)
        self.retranslate()

    def retranslate(self, lang=None):
        if lang is not None:
            self._lang = normalize_lang(lang)
        for widget, key in (
            (self.title_label, "result.title"), (self.moves_title, "stage.see_moves"),
            (self.replay_btn, "result.replay"), (self.menu_btn, "result.menu"),
            (self.see_moves_btn, "stage.see_moves"), (self.moves_back, "songs.back"),
        ):
            widget.setText(tr(self._lang, key))
        self.comparison.retranslate(self._lang)
        self.comparison.left_canvas.set_title("")
        if self._payload:
            self.show_summary(self._payload)

    def show_summary(self, payload):
        self._payload = payload
        self.close_moves()
        self.see_moves_btn.setEnabled(payload.get("song") is not None)
        while self.cards_row.count():
            widget = self.cards_row.takeAt(0).widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._cards.clear()
        song = payload.get("song")
        self.subtitle.setText(song.title if song else "")
        self.subtitle.setVisible(song is not None)
        summary = payload.get("summary", payload)
        standings = summary.get("multi") or {1: summary}
        ranked = sorted(standings.items(), key=lambda item: (-item[1].get("score", 0), int(item[0])))
        numbers = {pid: index for index, pid in enumerate(sorted(standings, key=int), 1)}
        self.cards_row.addStretch(1)
        prior_score = None
        for position, (pid, stats) in enumerate(ranked, start=1):
            points = stats.get("score", 0)
            if points != prior_score:
                place = position
            prior_score = points
            self._add_card(numbers[pid], place, stats)
        self.cards_row.addStretch(1)
        self._scale_cards()

    def _add_card(self, pid, place, stats):
        card = QFrame(objectName=f"resultCard{pid}")
        card.setProperty("place", place)
        color = stage_card(card, pid)
        accuracy = stats.get("accuracy", 0)
        stars = stars_for_accuracy(accuracy)
        lines = (
            (tr(self._lang, "stage.place", n=place), color, 0.024, True),
            (tr(self._lang, "stage.player", n=pid), COLORS["text1"], 0.033, True),
            (format_score(stats.get("score", 0), self._lang), COLORS["text1"], 0.045, True),
            ("★" * stars + "☆" * (5 - stars), "#ffd582", 0.027, False),
            (tr(self._lang, "stage.best_combo", n=stats.get("max_combo", 0)),
             COLORS["text2"], 0.02, False),
            (tr(self._lang, "stage.accuracy", n=f"{accuracy:.1f}"),
             COLORS["text2"], 0.02, False),
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(8)
        labels = []
        for text, ink, ratio, bold in lines:
            label = QLabel(text)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
            labels.append((label, ink, ratio, bold))
        self._cards.append((card, labels))
        self.cards_row.addWidget(card, 3)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale_cards()

    def _scale_cards(self):
        h = self.height()
        for card, labels in self._cards:
            card.setMinimumHeight(round(h * 0.34))
            for label, color, ratio, bold in labels:
                size_text(label, text_size(h, ratio), color=color, bold=bold)

    def open_moves(self):
        recording = self._payload.get("recording") or []
        players = self._payload.get("player_manager") or []
        dancer = (recording[0].get("dancer_id") if recording
                  else players[0].get("referenceDancerId") if players else 0)
        self.comparison.set_data(self._payload["song"], recording, dancer or 0)
        self.pages.setCurrentWidget(self.moves_page)
        self.moves_back.setFocus()

    def close_moves(self):
        self.comparison.stop()
        self.comparison.right_canvas.close_video()
        was_open = self.pages.currentWidget() is self.moves_page
        self.pages.setCurrentWidget(self.summary_page)
        if was_open and self.see_moves_btn.isEnabled():
            self.see_moves_btn.setFocus()

    def hideEvent(self, event):
        self.close_moves()
        super().hideEvent(event)
