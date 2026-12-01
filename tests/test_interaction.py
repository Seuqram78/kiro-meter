"""Tests for the pure keyboard-driven live-view state reducer."""

from __future__ import annotations

from datetime import date

import readchar

from kiro_meter.db import FULL_NESTING
from kiro_meter.interaction import (
    LiveState,
    apply_key,
    leave_toggle_target,
    normalize,
)

_STARTING_NESTING = 3
_STARTING_SCROLL = 5
_MAX_NESTING = 6


def test_up_decreases_scroll() -> None:
    """UP scrolls up (toward the top)."""
    state = apply_key(LiveState(scroll=_STARTING_SCROLL), readchar.key.UP)
    assert state.scroll == _STARTING_SCROLL - 1


def test_up_floors_scroll_at_zero() -> None:
    """UP never takes scroll below 0."""
    state = apply_key(LiveState(scroll=0), readchar.key.UP)
    assert state.scroll == 0


def test_down_increases_scroll() -> None:
    """DOWN scrolls down."""
    state = apply_key(LiveState(scroll=0), readchar.key.DOWN)
    assert state.scroll == 1


def test_left_decreases_nesting() -> None:
    """LEFT collapses the folder grouping further."""
    state = apply_key(LiveState(nesting=_STARTING_NESTING), readchar.key.LEFT)
    assert state.nesting == _STARTING_NESTING - 1


def test_left_floors_nesting_at_one() -> None:
    """LEFT never takes nesting below 1 (a folder always shows something)."""
    state = apply_key(LiveState(nesting=1), readchar.key.LEFT)
    assert state.nesting == 1


def test_right_increases_nesting() -> None:
    """RIGHT shows more path detail."""
    state = apply_key(LiveState(nesting=_STARTING_NESTING), readchar.key.RIGHT)
    assert state.nesting == _STARTING_NESTING + 1


def test_application_mode_arrows_also_scroll_and_nest() -> None:
    """SS3-form arrows (DECCKM/application cursor keys mode) work too."""
    up = apply_key(LiveState(scroll=_STARTING_SCROLL), "\x1bOA")
    assert up.scroll == _STARTING_SCROLL - 1
    down = apply_key(LiveState(scroll=0), "\x1bOB")
    assert down.scroll == 1
    left = apply_key(LiveState(nesting=_STARTING_NESTING), "\x1bOD")
    assert left.nesting == _STARTING_NESTING - 1
    right = apply_key(LiveState(nesting=_STARTING_NESTING), "\x1bOC")
    assert right.nesting == _STARTING_NESTING + 1


def test_l_toggles_show_local() -> None:
    """The 'l' key hides, then re-shows, local-derived sections."""
    hidden = apply_key(LiveState(show_local=True), "l")
    assert hidden.show_local is False
    shown = apply_key(hidden, "l")
    assert shown.show_local is True


def test_q_quits() -> None:
    """'q' requests a clean quit."""
    assert apply_key(LiveState(), "q").quit is True


def test_ctrl_c_quits() -> None:
    """The Ctrl-C sentinel also requests a clean quit."""
    assert apply_key(LiveState(), readchar.key.CTRL_C).quit is True


def test_unrecognized_key_is_a_no_op() -> None:
    """An unmapped key leaves the state unchanged."""
    state = LiveState(nesting=2, scroll=3, show_local=False)
    assert apply_key(state, "x") == state


def test_normalize_clamps_nesting_down_to_data() -> None:
    """A nesting level beyond the real data is clamped down."""
    state = normalize(LiveState(nesting=FULL_NESTING), max_nesting=_MAX_NESTING)
    assert state.nesting == _MAX_NESTING


def test_normalize_leaves_in_bounds_nesting_unchanged() -> None:
    """A Left-press's progress isn't undone by the next tick's normalize."""
    state = normalize(LiveState(nesting=_STARTING_NESTING), max_nesting=_MAX_NESTING)
    assert state.nesting == _STARTING_NESTING


def test_normalize_with_no_data_still_yields_at_least_one() -> None:
    """An empty data set (max_nesting=0) still leaves nesting >= 1."""
    state = normalize(LiveState(nesting=FULL_NESTING), max_nesting=0)
    assert state.nesting == 1


def test_s_cycles_through_sort_states() -> None:
    """'s' advances cr desc -> cr asc -> folder asc -> folder desc -> cr desc."""
    state = LiveState()
    assert state.sort == "cr_desc"
    state = apply_key(state, "s")
    assert state.sort == "cr_asc"
    state = apply_key(state, "s")
    assert state.sort == "folder_asc"
    state = apply_key(state, "s")
    assert state.sort == "folder_desc"
    state = apply_key(state, "s")
    assert state.sort == "cr_desc"


def test_m_toggles_model_breakdown() -> None:
    """'m' merges the per-model rows, then breaks them out again."""
    merged = apply_key(LiveState(by_model=True), "m")
    assert merged.by_model is False
    assert apply_key(merged, "m").by_model is True


def test_m_leaves_the_rest_of_the_state_alone() -> None:
    """Toggling the breakdown doesn't disturb nesting, sort or local visibility."""
    state = LiveState(nesting=_STARTING_NESTING, sort="folder_asc", show_local=False)
    toggled = apply_key(state, "m")
    assert (toggled.nesting, toggled.sort, toggled.show_local) == (
        state.nesting,
        state.sort,
        state.show_local,
    )


def test_m_resets_scroll_to_the_first_row() -> None:
    """The row count changes under the scroll offset, so scrolling restarts."""
    assert apply_key(LiveState(scroll=_STARTING_SCROLL), "m").scroll == 0


def test_s_resets_scroll_to_the_first_row() -> None:
    """Re-sorting reorders rows under the scroll offset, so scrolling restarts."""
    state = apply_key(LiveState(scroll=_STARTING_SCROLL), "s")
    assert state.scroll == 0
    assert state.sort == "cr_asc"


def test_nesting_keys_reset_scroll_to_the_first_row() -> None:
    """Re-nesting changes the row count, so scrolling restarts either way."""
    left = apply_key(
        LiveState(nesting=_STARTING_NESTING, scroll=_STARTING_SCROLL), readchar.key.LEFT
    )
    right = apply_key(
        LiveState(nesting=_STARTING_NESTING, scroll=_STARTING_SCROLL),
        readchar.key.RIGHT,
    )
    assert (left.scroll, right.scroll) == (0, 0)


_TODAY = date(2026, 1, 31)


def test_v_opens_the_leave_panel_on_today() -> None:
    """V puts the leave cursor on today."""
    state = apply_key(LiveState(), "v", today=_TODAY)
    assert state.leave_cursor == _TODAY


def test_v_without_today_does_nothing() -> None:
    """Without a date to anchor on, the panel stays closed."""
    assert apply_key(LiveState(), "v").leave_cursor is None


def test_leave_panel_arrows_move_by_day_and_week() -> None:
    """Left/right move one day, up/down one week."""
    state = LiveState(leave_cursor=_TODAY)
    assert apply_key(state, readchar.key.LEFT).leave_cursor == date(2026, 1, 30)
    assert apply_key(state, readchar.key.DOWN).leave_cursor == date(2026, 2, 7)
    assert apply_key(state, readchar.key.UP).leave_cursor == date(2026, 1, 24)


def test_leave_panel_brackets_change_month_and_clamp_the_day() -> None:
    """] from Jan 31 lands on Feb 28; [ from Jan wraps to the previous December."""
    state = LiveState(leave_cursor=_TODAY)
    assert apply_key(state, "]").leave_cursor == date(2026, 2, 28)
    assert apply_key(state, "[").leave_cursor == date(2025, 12, 31)


def test_leave_panel_closes_on_v_or_escape() -> None:
    """V and Esc both close the panel."""
    state = LiveState(leave_cursor=_TODAY)
    assert apply_key(state, "v").leave_cursor is None
    assert apply_key(state, readchar.key.ESC).leave_cursor is None


def test_leave_panel_captures_main_view_keys_but_still_quits() -> None:
    """While open, s does not re-sort, but q still quits."""
    state = LiveState(leave_cursor=_TODAY)
    assert apply_key(state, "s").sort == state.sort
    assert apply_key(state, "q").quit


def test_space_targets_the_cursor_only_while_open() -> None:
    """Space picks the cursor date in the panel and nothing outside it."""
    assert leave_toggle_target(LiveState(leave_cursor=_TODAY), " ") == _TODAY
    assert leave_toggle_target(LiveState(leave_cursor=_TODAY), "x") is None
    assert leave_toggle_target(LiveState(), " ") is None
