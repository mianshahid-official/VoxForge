"""
Director Plan Preview Dialog.

Shows total visual count, modality mix, opening hook design, and every visual's
narration word span, duration, modality, framing, camera motion, transition, and
unique setup_id BEFORE any still-image prompt, map, or animation is generated.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.models.director_plan import DirectorPlan


class DirectorPlanPreviewDialog(QDialog):
    """Modal preview table for inspecting `director_plan.json` prior to Stage 3."""

    def __init__(self, plan: DirectorPlan, parent=None):
        super().__init__(parent)
        self.plan = plan
        self.setWindowTitle(f"Visual Director Plan Preview — {plan.total_visuals} Visuals")
        self.resize(1080, 640)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        mix_str = "  |  ".join(f"{k}: {v}" for k, v in sorted(self.plan.modality_counts.items()))
        status = "VALIDATED" if self.plan.validation_passed else f"FAILED ({len(self.plan.validation_errors)} error(s))"
        summary = QLabel(
            f"<b>Status:</b> {status} &nbsp;|&nbsp; "
            f"<b>Visuals:</b> {self.plan.total_visuals} &nbsp;|&nbsp; "
            f"<b>Words:</b> {self.plan.total_words} &nbsp;|&nbsp; "
            f"<b>Duration:</b> {self.plan.total_duration:.1f}s &nbsp;|&nbsp; "
            f"<b>Ratio:</b> {self.plan.animation_ratio:.2f}<br>"
            f"<b>Modality Mix:</b> {mix_str}"
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)

        if self.plan.hook_design:
            hk = QLabel(
                f"<b>Opening Hook:</b> Visual #{self.plan.hook_design.visual_id} "
                f"({self.plan.hook_design.strategy}) — {self.plan.hook_design.rationale}"
            )
            hk.setWordWrap(True)
            layout.addWidget(hk)

        table = QTableWidget(len(self.plan.visuals), 8, self)
        table.setHorizontalHeaderLabels([
            "ID", "Time / Dur", "Words", "Modality", "Framing", "Motion / Trans", "Setup ID", "Spoken Narration"
        ])
        table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)

        for row, v in enumerate(self.plan.visuals):
            vals = [
                f"#{v.visual_id}" + (" ★" if v.is_hook else ""),
                f"{v.start_time:.1f}-{v.end_time:.1f}s ({v.duration:.2f}s)",
                f"{v.start_word_idx}-{v.end_word_idx}",
                v.modality,
                v.framing,
                f"{v.camera_motion} / {v.transition_in}",
                v.setup_id,
                v.narration_text,
            ]
            for col, text in enumerate(vals):
                it = QTableWidgetItem(text)
                if col in (0, 2):
                    it.setTextAlignment(Qt.AlignCenter)
                table.setItem(row, col, it)

        layout.addWidget(table, 1)

        btns = QDialogButtonBox(QDialogButtonBox.Ok, self)
        btns.accepted.connect(self.accept)
        layout.addWidget(btns)
