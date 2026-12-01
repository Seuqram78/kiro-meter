"""Pure keyboard-driven UI state for the live view (not persisted)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import TYPE_CHECKING, Literal

import readchar

from kiro_meter.db import FULL_NESTING

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import date

_MIN_NESTING = 1
# Terminals in "application cursor keys" mode (DECCKM) - common behind SSH
# clients like PuTTY - send arrows as SS3 sequences ("\x1bOA") instead of
# readchar's default CSI form ("\x1b[A"); recognize both so arrow keys work
# regardless of which mode the terminal happens to be in.
_SCROLL_DELTA = {readchar.key.UP: -1, "\x1bOA": -1, readchar.key.DOWN: 1, "\x1bOB": 1}
# left = collapse (less detail), right = expand (more detail)
_NESTING_DELTA = {
    readchar.key.LEFT: -1,
    "\x1bOD": -1,
    readchar.key.RIGHT: 1,
    "\x1bOC": 1,
}

_DAYS_PER_WEEK = 7
_MONTHS_PER_YEAR = 12
_LEAVE_KEY = "v"
_TOGGLE_KEY = " "
_QUIT_KEYS = frozenset({"q", readchar.key.CTRL_C})
# Inside the leave panel the arrows walk the calendar grid: left/right one
# day, up/down one week (both SS3 and CSI forms, as for the main view).
_CURSOR_DAYS = {
    readchar.key.LEFT: -1,
    "\x1bOD": -1,
    readchar.key.RIGHT: 1,
    "\x1bOC": 1,
    readchar.key.UP: -_DAYS_PER_WEEK,
    "\x1bOA": -_DAYS_PER_WEEK,
    readchar.key.DOWN: _DAYS_PER_WEEK,
    "\x1bOB": _DAYS_PER_WEEK,
}
_CURSOR_MONTHS = {"[": -1, "]": 1}
_CLOSE_KEYS = frozenset({_LEAVE_KEY, readchar.key.ESC})

TableSort = Literal["cr_desc", "cr_asc", "folder_asc", "folder_desc"]
"""Active sort order for the usage table.

Cycles through four states via the ``s`` key:
``cr_desc`` (default) → ``cr_asc`` → ``folder_asc`` → ``folder_desc`` → …
"""

_SORT_CYCLE: tuple[TableSort, ...] = (
    "cr_desc",
    "cr_asc",
    "folder_asc",
    "folder_desc",
)


def _next_sort(sort: TableSort) -> TableSort:
    """The next sort order in the cycle after ``sort``."""
    return _SORT_CYCLE[(_SORT_CYCLE.index(sort) + 1) % len(_SORT_CYCLE)]


@dataclass(frozen=True)
class LiveState:
    """Scroll position, folder nesting, local-visibility, and sort for one run.

    Reset to defaults every launch - this is deliberately not persisted to
    ``~/.kiro-meter/config.toml``.
    """

    nesting: int = FULL_NESTING
    scroll: int = 0
    show_local: bool = True
    quit: bool = False
    sort: TableSort = "cr_desc"
    by_model: bool = False
    leave_cursor: date | None = None
    """The date selected in the leave panel, or None while it is closed."""


# Keys whose effect doesn't depend on a delta, one transform each.
_KEY_TRANSFORM: dict[str, Callable[[LiveState], LiveState]] = {
    "l": lambda state: replace(state, show_local=not state.show_local),
    "s": lambda state: replace(state, sort=_next_sort(state.sort), scroll=0),
    "m": lambda state: replace(state, by_model=not state.by_model, scroll=0),
    "q": lambda state: replace(state, quit=True),
    readchar.key.CTRL_C: lambda state: replace(state, quit=True),
}


def apply_key(state: LiveState, key: str, *, today: date | None = None) -> LiveState:
    """Map one keypress to a new state.

    ``v`` opens the leave panel on ``today`` (it is ignored when ``today`` is
    not given); while the panel is open, keys drive its calendar cursor
    instead of the main view (see ``_apply_leave_key``).

    Only enforces the static invariants (``scroll >= 0``, ``nesting >= 1``);
    clamping nesting to what the current data actually supports is
    ``normalize``'s job, since that depends on data this function doesn't see.

    Nesting, sort and breakdown changes all reset scroll to the first row:
    each one changes the row count or the row order underneath a fixed scroll
    offset, which otherwise leaves the view parked somewhere arbitrary. The
    known cost is that toggling the breakdown back and forth to compare one
    folder loses the scroll position every press - taken for consistency
    across all three.
    """
    if state.leave_cursor is not None:
        return _apply_leave_key(state, key)
    if key == _LEAVE_KEY and today is not None:
        return replace(state, leave_cursor=today)
    if key in _SCROLL_DELTA:
        return replace(state, scroll=max(0, state.scroll + _SCROLL_DELTA[key]))
    if key in _NESTING_DELTA:
        nesting = max(_MIN_NESTING, state.nesting + _NESTING_DELTA[key])
        return replace(state, nesting=nesting, scroll=0)
    transform = _KEY_TRANSFORM.get(key)
    return transform(state) if transform is not None else state


def normalize(state: LiveState, *, max_nesting: int) -> LiveState:
    """Clamp nesting to the real depth of the current data.

    Run every tick so a Left-press always decrements from a real, meaningful
    number instead of the ``FULL_NESTING`` sentinel.
    """
    bound = max(max_nesting, _MIN_NESTING)
    return replace(state, nesting=max(_MIN_NESTING, min(state.nesting, bound)))


def leave_toggle_target(state: LiveState, key: str) -> date | None:
    """The date a keypress asks to toggle as leave, if any.

    Kept apart from ``apply_key`` because toggling changes saved leave, which
    the caller owns; this only says which date the user picked.
    """
    if state.leave_cursor is not None and key == _TOGGLE_KEY:
        return state.leave_cursor
    return None


def _apply_leave_key(state: LiveState, key: str) -> LiveState:
    """Move the leave cursor, close the panel, or quit."""
    cursor = state.leave_cursor
    if cursor is None:
        return state
    if key in _QUIT_KEYS:
        return replace(state, quit=True)
    if key in _CLOSE_KEYS:
        return replace(state, leave_cursor=None)
    if key in _CURSOR_DAYS:
        moved = cursor + timedelta(days=_CURSOR_DAYS[key])
        return replace(state, leave_cursor=moved)
    if key in _CURSOR_MONTHS:
        return replace(state, leave_cursor=_shift_month(cursor, _CURSOR_MONTHS[key]))
    return state


def _shift_month(day: date, months: int) -> date:
    """Move ``day`` by whole months, clamping to the target month's last day."""
    index = day.year * _MONTHS_PER_YEAR + day.month - 1 + months
    year, month = divmod(index, _MONTHS_PER_YEAR)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return day.replace(year=year, month=month, day=min(day.day, last))
