"""Tests for rendering snapshots to text."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

from rich.console import Console

from kiro_meter.interaction import LiveState
from kiro_meter.models import AppConfig, DbSnapshot, LeaveMonth, Snapshot, UsageRow

if TYPE_CHECKING:
    from rich.table import Table
from kiro_meter.render import (
    _EVEN_FILL_STYLE,
    _SCANNER_STEP_FRAMES,
    _SORT_COLUMN_STYLE,
    _TRACK_STYLE,
    _VISIBLE_ROWS,
    TableView,
    _bar,
    _folder_cell,
    _usage_table,
    render_snapshot,
)
from tests.conftest import account_info as _account
from tests.conftest import db_snapshot as _db
from tests.conftest import pace_info as _pace

_NOW = datetime(2026, 7, 28, 12, 0, tzinfo=UTC)
_CONSOLE_WIDTH = 80
_FIRST_WEEKEND_DAY = 5


def _render(snap: Snapshot) -> str:
    console = Console(width=_CONSOLE_WIDTH, record=True)
    console.print(render_snapshot(snap, AppConfig()))
    return console.export_text()


def test_official_gauge_rendered_when_account_present() -> None:
    """The plan gauge shows used/limit and an official label."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    assert "11.21" in text
    assert "50" in text
    assert "official" in text.lower()


def test_plan_gauge_shows_remaining_balance() -> None:
    """The Plan line states the cycle-wide balance left, not just used/limit."""
    account = replace(_account(), used=11.21, limit=50.0)
    snap = Snapshot(_db(), account, "ok", _pace(), _NOW)
    text = _render(snap)
    assert "38.79" in text
    assert "left this cycle" in text


def test_today_line_shows_remaining_today_budget() -> None:
    """Today's line states what's left of *today's* slice of the allowance."""
    pace = replace(_pace(), allowance_per_day=1.61, today_budget=1.61)
    db = replace(_db(), today_credits=0.31)
    snap = Snapshot(db, _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "1.30" in text
    assert "cr left of" in text


def test_today_line_flags_when_over_todays_budget() -> None:
    """Overspending today's slice reads as over-budget, not a negative "left"."""
    pace = replace(_pace(), allowance_per_day=1.61, today_budget=1.61)
    db = replace(_db(), today_credits=2.50)
    snap = Snapshot(db, _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "0.89" in text
    assert "cr over" in text
    assert "-0.89" not in text


def test_today_line_actual_is_the_primary_verdict_row() -> None:
    """The primary answer is `actual`; `even` is a muted reference, not a verdict."""
    pace = replace(_pace(), allowance_per_day=1.61, today_budget=10.0)
    db = replace(_db(), today_credits=2.50)
    snap = Snapshot(db, _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "even" in text
    assert "actual" in text
    # `actual` carries the "left of ... /day" balance against real credits.
    assert "7.50 cr left of 10.00/day" in text
    # `even` is a reference rate with a multiple, and never says "over" (A11).
    assert "ref 1.61/day" in text
    assert "1.6x today" in text  # 2.50 / 1.61


def test_even_reference_row_never_says_over() -> None:
    """`over` belongs only to the `actual` row, even when spend exceeds even (A11)."""
    pace = replace(_pace(), allowance_per_day=1.61, today_budget=10.0)
    db = replace(_db(), today_credits=9.00)  # under actual, way over even
    snap = Snapshot(db, _account(), "ok", pace, _NOW)
    even_line = next(
        line for line in _render(snap).splitlines() if "even" in line and "ref" in line
    )
    assert "over" not in even_line


def test_today_line_names_the_actual_horizon_inline() -> None:
    """The `actual` row names its denominator (today + N days) inline (A6/A18)."""
    pace = replace(_pace(), allowance_per_day=1.61, today_budget=1.69, days_forecast=3)
    db = replace(_db(), today_credits=0.31)
    snap = Snapshot(db, _account(), "ok", pace, _NOW)
    console = Console(width=160, record=True)
    console.print(render_snapshot(snap, AppConfig()))
    assert "today + 3 days" in console.export_text()


def test_today_line_omits_actual_row_without_a_budget() -> None:
    """No actual budget (last day of the cycle) leaves just the even row."""
    pace = replace(_pace(), allowance_per_day=1.61, today_budget=None)
    db = replace(_db(), today_credits=0.31)
    snap = Snapshot(db, _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "even" in text
    assert "actual" not in text


def test_bar_marks_overflow_above_full_scale() -> None:
    """A fraction over 1.0 gets a ▸ cap so 545% is distinct from 100% (A29)."""
    full_filled, _ = _bar(1.0)
    over_filled, _ = _bar(5.45)
    assert "▸" not in full_filled  # exactly full is a plain bar
    assert over_filled.endswith("▸")  # overflow is capped
    assert full_filled != over_filled


def test_even_bar_fill_and_track_have_distinct_values() -> None:
    """The even bar's fill and track differ in value, not just texture (A30)."""
    assert _EVEN_FILL_STYLE != _TRACK_STYLE

    """The Pace block states headroom as capacity and phrases the days clearly."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    assert "cr/day of headroom" in text
    assert "days done" in text
    assert "left after today" in text


def test_pace_reads_as_capacity_not_an_instruction() -> None:
    """Pace never uses the imperative "spend ..."; it states headroom (A8)."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    pace_line = next(line for line in _render(snap).splitlines() if "Pace" in line)
    assert "spend" not in pace_line.lower()
    assert "headroom" in pace_line


def test_pace_days_line_pluralises_correctly() -> None:
    """A one-day forecast reads "1 day", never "1 days" (A19)."""
    pace = replace(_pace(), days_gone=1, days_forecast=1)
    snap = Snapshot(_db(), _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "1 day done" in text
    assert "1 day left after today" in text
    assert "1 days" not in text


def test_pace_headline_shows_the_forward_rate() -> None:
    """The forward daily-headroom rate is shown."""
    pace = replace(_pace(), allowance_per_day=1.61, if_done_today_per_day=1.72)
    snap = Snapshot(_db(), _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "1.72" in text


def test_pace_headline_handles_last_day_of_cycle() -> None:
    """With no forecast days left, the headline says so instead of dividing by zero."""
    pace = replace(_pace(), if_done_today_per_day=None)
    snap = Snapshot(_db(), _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "last day of the cycle" in text


def test_projection_runout_surfaced_when_present() -> None:
    """A projected runout date renders a Level-3 exhaustion warning (A13)."""
    runout = datetime(2026, 7, 30, 12, 0, tzinfo=UTC)
    pace = replace(_pace(), projection_runout=runout)
    snap = Snapshot(_db(), _account(), "ok", pace, _NOW)
    text = _render(snap)
    assert "run out" in text.lower()
    assert "before reset" in text.lower()


def test_today_flagged_shows_warning_marker() -> None:
    """A flagged Today line warns that the local sum exceeds the API total."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW, today_flagged=True)
    text = _render(snap)
    assert "exceeds api total" in text.lower()


def test_today_not_flagged_has_no_warning_marker() -> None:
    """A non-flagged snapshot's Today line has no warning marker."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW, today_flagged=False)
    text = _render(snap)
    assert "exceeds" not in text.lower()


def test_usage_table_aggregates_folder_and_model() -> None:
    """The per-model view shows each folder, its model, credits, and turns."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(by_model=True))
    assert "proj-a" in text
    assert "sonnet-4.5" in text
    assert "0.21" in text
    assert "12" in text  # turn count for proj-b/haiku


def test_usage_table_defaults_to_folder_merged() -> None:
    """The default view is folder-merged: no per-model rows shown (A16)."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    assert "proj-a" in text
    assert "sonnet-4.5" not in text  # merged away by default


def test_usage_table_shows_total_row() -> None:
    """A Total row sums credits and turns across every folder/model group."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    assert "Total" in text
    assert "0.31" in text  # 0.21 + 0.10
    assert "20" in text  # 8 + 12


def test_total_row_names_the_plan_used_identity_when_scoped() -> None:
    """A scoped table labels its Total as equal to the Plan gauge's used (A22)."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    assert "Plan used" in text


def test_usage_table_fills_console_width() -> None:
    """The usage table expands to the full panel width, not just its content."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    lines = [line for line in text.splitlines() if "proj-a" in line]
    assert len(lines[0].rstrip()) >= _CONSOLE_WIDTH - 1


def test_needs_login_banner_shown_and_local_still_rendered() -> None:
    """Expired session shows a banner but keeps local spend."""
    snap = Snapshot(_db(), None, "needs_login", None, _NOW)
    text = _render(snap)
    assert "kiro-cli" in text.lower()
    assert "0.31" in text


def _footer_of(snap: Snapshot, frame: int) -> str:
    console = Console(width=_CONSOLE_WIDTH, record=True)
    console.print(render_snapshot(snap, AppConfig(), frame=frame))
    lines = [line for line in console.export_text().splitlines() if "next in" in line]
    return lines[0]


def test_footer_shows_live_status_and_next_reading() -> None:
    """A frame count renders the live status line with the countdown."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    footer = _footer_of(snap, 0)
    assert "live" in footer
    assert "next in" in footer
    assert "updated" in footer


def test_no_footer_without_frame() -> None:
    """One-shot rendering (no frame) has no live footer."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    assert "next in" not in _render(snap)


def _marker_column(footer: str) -> int:
    """Index of the sweeping marker, ignoring the leading "● live" dot."""
    return footer.index("•", footer.index("next"))


def test_scanner_marker_advances_one_column_per_step() -> None:
    """The marker moves one column every _SCANNER_STEP_FRAMES redraws (slowed, A39)."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    early = _marker_column(_footer_of(snap, _SCANNER_STEP_FRAMES))
    late = _marker_column(_footer_of(snap, 2 * _SCANNER_STEP_FRAMES))
    assert late == early + 1


def test_scanner_holds_position_within_a_step() -> None:
    """Frames inside one step share a marker column (the sweep is slowed)."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    first = _marker_column(_footer_of(snap, _SCANNER_STEP_FRAMES))
    same_step = _marker_column(_footer_of(snap, _SCANNER_STEP_FRAMES + 1))
    assert first == same_step


_MANY_ROWS = 20


def _db_many(count: int) -> DbSnapshot:
    """A DbSnapshot with `count` distinct, descending-credit folder rows."""
    rows = tuple(
        UsageRow(f"/proj-{i}", "haiku-4.5", 1, float(count - i)) for i in range(count)
    )
    return DbSnapshot(
        today_credits=0.31,
        today_turns=18,
        burn_rate_per_min=0.02,
        by_folder_model=rows,
        recent=(),
        approx=True,
    )


def _render_windowed(snap: Snapshot, *, ui: LiveState) -> tuple[str, Console]:
    console = Console(width=_CONSOLE_WIDTH, record=True)
    console.print(render_snapshot(snap, AppConfig(), frame=0, ui=ui))
    return console.export_text(), console


def test_ui_none_renders_full_table_regardless_of_row_count() -> None:
    """Without ui, one-shot mode never truncates, even with hundreds of rows."""
    snap = Snapshot(_db_many(_MANY_ROWS), _account(), "ok", _pace(), _NOW)
    console = Console(width=_CONSOLE_WIDTH, record=True)
    console.print(render_snapshot(snap, AppConfig()))
    text = console.export_text()
    for i in range(_MANY_ROWS):
        assert f"proj-{i}" in text


def test_live_view_windows_to_a_fixed_row_count_and_shows_row_hint() -> None:
    """The live view always shows a fixed row count, regardless of terminal size.

    This is deliberate, not derived from the console's reported height: some
    environments pin COLUMNS/LINES to a stale value, and a height-derived row
    count either over- or under-shoots the real screen in that case - most
    visibly with hundreds of folders, where an over-generous count ran the
    table past the bottom of the terminal.
    """
    snap = Snapshot(_db_many(_MANY_ROWS), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState())
    shown = sum(f"proj-{i}" in text for i in range(_MANY_ROWS))
    assert shown == _VISIBLE_ROWS
    assert f"of {_MANY_ROWS}" in text


def test_scroll_shifts_the_visible_window() -> None:
    """Increasing scroll changes which folder names are visible."""
    snap = Snapshot(_db_many(_MANY_ROWS), _account(), "ok", _pace(), _NOW)
    top_text, _ = _render_windowed(snap, ui=LiveState(scroll=0))
    scrolled_text, _ = _render_windowed(snap, ui=LiveState(scroll=5))
    assert "proj-0" in top_text
    assert "proj-0" not in scrolled_text


def test_total_and_bars_stable_while_scrolled() -> None:
    """The Total row and bar proportions use the full data, not the visible slice."""
    snap = Snapshot(_db_many(_MANY_ROWS), _account(), "ok", _pace(), _NOW)
    top_text, _ = _render_windowed(snap, ui=LiveState(scroll=0))
    scrolled_text, _ = _render_windowed(snap, ui=LiveState(scroll=5))
    total_line = next(line for line in top_text.splitlines() if "Total" in line)
    scrolled_total_line = next(
        line for line in scrolled_text.splitlines() if "Total" in line
    )
    assert total_line == scrolled_total_line


def test_show_local_false_hides_today_burn_and_table_but_keeps_gauge() -> None:
    """Hiding local sections leaves only the official plan gauge."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(show_local=False))
    assert "official" in text.lower()
    assert "Today" not in text
    assert "Burn" not in text
    assert "proj-a" not in text


def test_show_local_false_with_no_account_shows_only_banner() -> None:
    """The degenerate case: no account and local hidden leaves just the banner."""
    snap = Snapshot(_db(), None, "needs_login", None, _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(show_local=False))
    assert "kiro-cli" in text.lower()
    assert "0.31" not in text  # today's local spend is hidden


def test_key_hints_show_nesting_and_bindings() -> None:
    """The footer's key-hints line reports nesting and the key bindings."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(nesting=2))
    assert "nesting 2" in text
    assert "scroll" in text
    assert "nesting" in text.lower()
    assert "quit" in text


def test_key_hints_show_active_sort() -> None:
    """The key-hints line shows the currently active sort next to [s]."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(sort="folder_asc"))
    assert "sort" in text
    assert "folder ↑" in text


def test_share_column_shows_percentage_of_total() -> None:
    """The share % is each row's portion of the column total, not of the peak row."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    # proj-a 0.21 / 0.31 total = 68%, proj-b 0.10 / 0.31 total = 32%
    assert "68%" in text
    assert "32%" in text


def test_default_sort_is_credits_descending_with_arrow_header() -> None:
    """One-shot rendering (no ui) defaults to cr-descending, with the arrow shown."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text = _render(snap)
    assert "cr ↓" in text
    lines = [line for line in text.splitlines() if "proj-a" in line or "proj-b" in line]
    assert "proj-a" in lines[0]  # higher credits (0.21) sorts first


def test_sort_folder_asc_reorders_rows_and_flips_header() -> None:
    """Cycling to folder_asc sorts rows alphabetically and updates the header."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(sort="folder_asc"))
    assert "folder ↑" in text
    assert "cr ↓" not in text
    assert "cr ↑" not in text
    lines = [line for line in text.splitlines() if "proj-a" in line or "proj-b" in line]
    assert "proj-a" in lines[0]  # "proj-a" < "proj-b" alphabetically


def test_sort_folder_desc_reverses_row_order() -> None:
    """folder_desc puts alphabetically-later folders first."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(sort="folder_desc"))
    assert "folder ↓" in text
    lines = [line for line in text.splitlines() if "proj-a" in line or "proj-b" in line]
    assert "proj-b" in lines[0]


def _db_mixed_depth() -> DbSnapshot:
    """Rows at different path depths, where alphabetical order disagrees with depth."""
    return DbSnapshot(
        today_credits=0.31,
        today_turns=18,
        burn_rate_per_min=0.02,
        by_folder_model=(
            UsageRow(
                "/home/a/b/c", "sonnet-4.5", 4, 0.05
            ),  # depth 4, alphabetically first
            UsageRow("/home/z", "haiku-4.5", 2, 0.02),  # depth 2, alphabetically last
        ),
        recent=(),
        approx=True,
    )


def test_sort_folder_asc_groups_by_nesting_depth_before_alphabetical() -> None:
    """A shallower folder sorts first even when it's alphabetically later."""
    snap = Snapshot(_db_mixed_depth(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(sort="folder_asc"))
    lines = [line for line in text.splitlines() if "] c/" in line or "] z/" in line]
    assert "] z/" in lines[0]  # depth 2 sorts before depth 4, despite "z" > "a"


def test_sort_folder_desc_groups_by_nesting_depth_before_alphabetical() -> None:
    """The deepest folder sorts first in descending order, regardless of spelling."""
    snap = Snapshot(_db_mixed_depth(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(sort="folder_desc"))
    lines = [line for line in text.splitlines() if "] c/" in line or "] z/" in line]
    assert "] c/" in lines[0]  # depth 4 sorts before depth 2


def test_sort_cr_asc_reverses_credit_order() -> None:
    """cr_asc puts the lowest-credit row first."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(sort="cr_asc"))
    assert "cr ↑" in text
    lines = [line for line in text.splitlines() if "proj-a" in line or "proj-b" in line]
    assert "proj-b" in lines[0]  # lower credits (0.10) sorts first


def test_sort_does_not_change_total_row_or_shares() -> None:
    """Sort is purely presentational: Total and per-row shares stay stable."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    default_text, _ = _render_windowed(snap, ui=LiveState())
    sorted_text, _ = _render_windowed(snap, ui=LiveState(sort="folder_desc"))
    default_total = next(line for line in default_text.splitlines() if "Total" in line)
    sorted_total = next(line for line in sorted_text.splitlines() if "Total" in line)
    assert default_total == sorted_total
    assert "68%" in sorted_text
    assert "32%" in sorted_text


def test_folder_column_is_not_truncated_on_wide_terminal() -> None:
    """A long folder path isn't cut off or folded when there's ample width."""
    long_folder = "/home/me/a-genuinely-long-project-folder-name-for-testing"
    db = DbSnapshot(
        today_credits=0.31,
        today_turns=18,
        burn_rate_per_min=0.02,
        by_folder_model=(UsageRow(long_folder, "sonnet-4.5", 8, 0.21),),
        recent=(),
        approx=True,
    )
    snap = Snapshot(db, _account(), "ok", _pace(), _NOW)
    console = Console(width=160, record=True)
    console.print(render_snapshot(snap, AppConfig()))
    text = console.export_text()
    # The distinguishing leaf segment renders intact on a single line (folders
    # are now depth-tagged segment-by-segment, so the raw slash path no longer
    # appears verbatim); on a wide terminal it is neither truncated nor folded.
    leaf = "a-genuinely-long-project-folder-name-for-testing/"
    assert any(leaf in line for line in text.splitlines())


def _merged_db() -> DbSnapshot:
    """Two folders, one of them split across two models."""
    return DbSnapshot(
        today_credits=0.31,
        today_turns=18,
        burn_rate_per_min=0.02,
        by_folder_model=(
            UsageRow("/home/me/proj-a", "sonnet-4.5", 8, 0.21),
            UsageRow("/home/me/proj-a", "haiku-4.5", 4, 0.09),
            UsageRow("/home/me/proj-b", "haiku-4.5", 12, 0.10),
        ),
        recent=(),
        approx=True,
    )


def _table_of(
    db: DbSnapshot,
    *,
    row_window: tuple[int, int, int] | None = None,
    **view: object,
) -> Table:
    """Build the usage table directly, to inspect its columns and row styles."""
    return _usage_table(
        db.by_folder_model,
        scoped=True,
        row_window=row_window,
        view=TableView(**view),
    )


def _row_cells(table: Table) -> list[list[object]]:
    """Every row's cells, as a list per row."""
    return [
        list(row)
        for row in zip(*(list(col.cells) for col in table.columns), strict=True)
    ]


def test_model_column_is_omitted_when_models_are_merged() -> None:
    """Folder-only view drops the model column instead of showing it blank."""
    headers = [col.header for col in _table_of(_merged_db(), by_model=False).columns]
    assert not any("model" in str(header) for header in headers)
    per_model = _table_of(_merged_db(), by_model=True)
    assert any("model" in str(col.header) for col in per_model.columns)


def test_merged_view_shows_one_summed_row_per_folder() -> None:
    """Each folder appears once, with its per-model turns and credits summed."""
    snap = Snapshot(_merged_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(by_model=False))
    rows = [line for line in text.splitlines() if "proj-a" in line]
    assert len(rows) == 1
    assert "0.30" in rows[0]  # 0.21 + 0.09
    assert "12" in rows[0]  # 8 + 4 turns
    assert "sonnet-4.5" not in text


def test_per_model_rows_are_restored_when_the_breakdown_is_on() -> None:
    """The default view keeps each model's own row and values."""
    snap = Snapshot(_merged_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(by_model=True))
    assert "sonnet-4.5" in text
    assert "0.21" in text
    assert "0.09" in text


def test_every_row_has_the_same_cell_count_as_the_header() -> None:
    """Columns and row cells come from one decision, in both breakdown modes."""
    for by_model in (True, False):
        table = _table_of(_merged_db(), by_model=by_model)
        widths = {len(cells) for cells in _row_cells(table)}
        assert widths == {len(table.columns)}


def test_data_rows_are_not_striped() -> None:
    """Striping was removed (A31); no data row carries a background fill style."""
    db = _db_many(_MANY_ROWS)
    table = _table_of(db, row_window=(0, 4, _MANY_ROWS))
    for row in table.rows[:4]:
        assert "on " not in str(row.style)


def test_rule_row_precedes_the_total_row() -> None:
    """A ── rule row separates the Total from the data it summarises (A37)."""
    table = _table_of(_merged_db())
    rule, total = table.rows[-2], table.rows[-1]
    folder_cells = list(table.columns[0].cells)
    assert "─" in str(folder_cells[-2])  # the rule row's folder cell
    assert "bold" in str(total.style)
    assert "on " not in str(rule.style)  # the rule is not a background fill


def test_active_sort_column_is_highlighted() -> None:
    """The sorted column is styled, and the other sortable one isn't."""
    by_cr = {col.header: col for col in _table_of(_merged_db(), sort="cr_desc").columns}
    cr_col = next(col for header, col in by_cr.items() if "cr" in str(header))
    folder_col = next(col for header, col in by_cr.items() if "folder" in str(header))
    assert _SORT_COLUMN_STYLE in str(cr_col.style)
    assert _SORT_COLUMN_STYLE in str(cr_col.header_style)
    assert _SORT_COLUMN_STYLE not in str(folder_col.style)


def test_highlight_follows_the_sort_to_the_folder_column() -> None:
    """Sorting by folder moves the highlight off the cr column."""
    cols = {
        str(col.header): col
        for col in _table_of(_merged_db(), sort="folder_asc").columns
    }
    folder_col = next(col for header, col in cols.items() if "folder" in header)
    cr_col = next(col for header, col in cols.items() if "cr" in header)
    assert _SORT_COLUMN_STYLE in str(folder_col.style)
    assert _SORT_COLUMN_STYLE not in str(cr_col.style)


def test_total_row_keeps_the_sort_highlight_distinct_from_its_own_emphasis() -> None:
    """The Total row's sorted cell reads as sorted, not just as bold like its peers."""
    table = _table_of(_merged_db(), sort="cr_desc")
    cr_col = next(col for col in table.columns if "cr" in str(col.header))
    total_style = str(table.rows[-1].style)
    assert _SORT_COLUMN_STYLE not in total_style  # Total's own emphasis is plain bold
    assert _SORT_COLUMN_STYLE in str(cr_col.style)  # ...the column adds the highlight


def test_single_row_table_renders() -> None:
    """One data row: nothing to alternate against, and nothing breaks."""
    snap = Snapshot(_db_many(1), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState())
    assert "proj-0" in text


def test_empty_table_with_breakdown_toggled_off_renders() -> None:
    """No usage rows at all, models merged: the table section is simply skipped."""
    db = DbSnapshot(0.0, 0, None, (), (), approx=True)
    snap = Snapshot(db, _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(by_model=False))
    assert "Total" not in text


def test_key_hints_include_the_model_toggle_and_wrap_at_eighty_columns() -> None:
    """The [m] hint is present and the hint line still wraps rather than truncates."""
    snap = Snapshot(_merged_db(), _account(), "ok", _pace(), _NOW)
    text, _ = _render_windowed(snap, ui=LiveState(sort="folder_desc"))
    assert "[m]" in text
    assert "model" in text


def _ansi(style: str) -> str:
    r"""The full ANSI SGR escape rich emits for a style string.

    E.g. ``"\x1b[1;36m"`` for ``"cyan bold"`` or ``"\x1b[7m"`` for
    ``"reverse"`` - generic over truecolor, named-color, and attribute-only
    styles alike. Returns the whole escape (not just its body) so a short
    numeric code like ``"7"`` can't false-positive match against an
    unrelated digit elsewhere in the rendered text.
    """
    console = Console(width=10, record=True)
    console.print("x", style=style)
    rendered = console.export_text(styles=True)
    start = rendered.index("\x1b[")
    end = rendered.index("m", start) + 1
    return rendered[start:end]


def test_one_shot_output_has_no_sort_highlight() -> None:
    """The sort highlight is live-view only; one-shot output carries no highlight."""
    snap = Snapshot(_merged_db(), _account(), "ok", _pace(), _NOW)
    console = Console(width=_CONSOLE_WIDTH, record=True)
    console.print(render_snapshot(snap, AppConfig()))
    styled = console.export_text(styles=True)
    assert _ansi(_SORT_COLUMN_STYLE) not in styled
    assert "cr ↓" in styled  # the pre-existing header arrow still shows


def test_live_view_output_highlights_the_sorted_column() -> None:
    """The live view carries the active-sort-column highlight."""
    snap = Snapshot(_merged_db(), _account(), "ok", _pace(), _NOW)
    console = Console(width=_CONSOLE_WIDTH, record=True)
    console.print(render_snapshot(snap, AppConfig(), frame=0, ui=LiveState()))
    styled = console.export_text(styles=True)
    assert _ansi(_SORT_COLUMN_STYLE) in styled


def test_no_bright_ansi_colour_is_ever_emitted() -> None:
    """The palette never uses a bright_* colour as a foreground or a fill (A25/A26).

    Bright ANSI variants (SGR 90-97 foreground, 100-107 background) are
    high-luminance and collapse toward a light background - the design's
    contrast root cause - so the render must not emit any of them.
    """
    snap = Snapshot(_merged_db(), _account(), "ok", _pace(), _NOW)
    console = Console(width=_CONSOLE_WIDTH, record=True, color_system="standard")
    console.print(render_snapshot(snap, AppConfig(), frame=0, ui=LiveState()))
    styled = console.export_text(styles=True)
    bright_codes = [str(n) for n in (*range(90, 98), *range(100, 108))]
    emitted = re.findall(r"\x1b\[([0-9;]+)m", styled)
    codes = {part for seq in emitted for part in seq.split(";")}
    assert not codes.intersection(bright_codes)


def test_folder_cell_tags_each_tail_segment_with_its_depth() -> None:
    """A multi-segment tail depth-tags every segment inline, space-separated."""
    cell = _folder_cell(
        "/home/rodrigo/workspace/kiro-meter/src/deep",
        "/home/rodrigo/workspace",
    )
    assert cell.plain == "…/[4] kiro-meter/ [5] src/ [6] deep/"


def test_folder_cell_single_tail_segment_has_no_separator() -> None:
    """A one-segment tail is just the marker, tag, name, and trailing slash."""
    cell = _folder_cell("/home/rodrigo/workspace/kiro-meter", "/home/rodrigo/workspace")
    assert cell.plain == "…/[4] kiro-meter/"


def test_folder_cell_without_prefix_tags_from_the_root() -> None:
    """With no shared prefix, every segment is tagged from depth 1, no cut marker."""
    cell = _folder_cell("/home/me/proj", "")
    assert cell.plain == "[1] home/ [2] me/ [3] proj/"


def test_folder_cell_bare_folder_is_tagged_at_depth_one() -> None:
    """A folder with a single segment (session-id fallback) is tagged [1]name/."""
    cell = _folder_cell("bare-id", "")
    assert cell.plain == "[1] bare-id/"


_LEAVE_DAY = date(2026, 7, 21)
_WIDE_CONSOLE = 160


def _render_live(snap: Snapshot, ui: LiveState) -> str:
    console = Console(width=_WIDE_CONSOLE, record=True)
    console.print(render_snapshot(snap, AppConfig(workdays=True), frame=0, ui=ui))
    return console.export_text()


def _july(*, enabled: bool = True) -> LeaveMonth:
    first = date(2026, 7, 1)
    days = tuple(
        (
            day,
            "weekend"
            if day.weekday() >= _FIRST_WEEKEND_DAY
            else "leave"
            if day == _LEAVE_DAY
            else "work",
        )
        for day in (first + timedelta(days=offset) for offset in range(31))
    )
    return LeaveMonth(_LEAVE_DAY, _LEAVE_DAY, days if enabled else (), enabled=enabled)


def test_leave_panel_replaces_the_table_with_a_marked_calendar() -> None:
    """An open panel draws the month, marks leave with L, and lists its keys."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW, leave_month=_july())
    text = _render_live(snap, LiveState(leave_cursor=_LEAVE_DAY))
    assert "Leave  July 2026" in text
    assert "21L" in text
    assert "L leave (1 this month)" in text
    assert "[space] toggle leave" in text
    assert "[ ] month" in text
    assert "[[" not in text
    assert "proj-a" not in text


def test_leave_panel_explains_calendar_mode() -> None:
    """In calendar pacing the panel shows a note instead of a grid."""
    month = _july(enabled=False)
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW, leave_month=month)
    text = _render_live(snap, LiveState(leave_cursor=_LEAVE_DAY))
    assert "Leave only applies to working-day pacing" in text


def test_main_key_hints_offer_the_leave_panel() -> None:
    """The view key group advertises [v] leave."""
    snap = Snapshot(_db(), _account(), "ok", _pace(), _NOW)
    assert "[v] leave" in _render_live(snap, LiveState())


def test_today_line_names_an_absent_day() -> None:
    """A leave day today is named on the Today line."""
    pace = replace(_pace(), non_working_today=True, absent_today="leave")
    snap = Snapshot(_db(), _account(), "ok", pace, _NOW)
    assert "on leave" in _render(snap)
