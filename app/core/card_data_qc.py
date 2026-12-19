"""
Deterministic card data arithmetic & formatting QC.

All percentages, deltas, and formatted numbers shown on documentary data cards
are computed here in Python code from raw plan numbers — never LLM-typed.
Stray unspecified badges (e.g. '0') are stripped automatically.
"""
from __future__ import annotations

from typing import Any, Dict, Optional


def compute_percent_change(start_value: float, end_value: float, decimals: int = 1) -> float:
    """Computes exact percentage change (negative = drop, positive = increase)."""
    s = float(start_value)
    e = float(end_value)
    if s == 0.0:
        return 0.0
    return round(((e - s) / abs(s)) * 100.0, decimals)


def compute_percent_drop(start_value: float, end_value: float, decimals: int = 1) -> float:
    """Computes exact percentage drop magnitude (e.g. 100000 -> 18400 returns 81.6)."""
    s = float(start_value)
    e = float(end_value)
    if s <= 0.0:
        return 0.0
    return round(((s - e) / s) * 100.0, decimals)


def format_number_with_units(value: float, unit: str = "", prefix: str = "") -> str:
    """Formats numbers consistently with commas and clean units."""
    v = float(value)
    if abs(v - round(v)) < 1e-6:
        num_str = f"{int(round(v)):,}"
    else:
        num_str = f"{v:,.1f}"
    unit_clean = f" {unit.strip()}" if unit and unit.strip() and unit.strip() != "%" else (unit.strip() if unit else "")
    return f"{prefix}{num_str}{unit_clean}"


def validate_and_fix_card_data(card_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Recomputes any percentage/delta fields strictly from `start_value`/`end_value`,
    normalizes number formatting, and removes stray empty/zero badges not explicitly requested.
    """
    if not isinstance(card_data, dict):
        return {}
    out = dict(card_data)
    if "start_value" in out and "end_value" in out:
        try:
            s_val = float(out["start_value"])
            e_val = float(out["end_value"])
            prefix = str(out.get("prefix", ""))
            unit = str(out.get("unit", ""))
            out["formatted_start"] = format_number_with_units(s_val, unit=unit, prefix=prefix)
            out["formatted_end"] = format_number_with_units(e_val, unit=unit, prefix=prefix)
            if e_val < s_val:
                drop = compute_percent_drop(s_val, e_val, decimals=1)
                out["percent_drop"] = drop
                out["computed_label"] = f"-{drop:.1f}%"
            else:
                chg = compute_percent_change(s_val, e_val, decimals=1)
                out["percent_change"] = chg
                out["computed_label"] = f"+{chg:.1f}%"
        except (TypeError, ValueError):
            pass

    # Strip stray zero/empty badges unless explicitly enabled
    badge = out.get("badge")
    if badge is not None and not out.get("badge_explicit", False):
        b_str = str(badge).strip()
        if not b_str or b_str == "0":
            out.pop("badge", None)
    return out
