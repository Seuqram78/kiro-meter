"""Tests for absent days (holidays and leave) and their effect on pacing."""

from __future__ import annotations

import queue
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

import httpx
import readchar

from kiro_meter.absence import (
    AbsenceCalendar,
    load_leave,
    save_leave,
    toggled,
)
from kiro_meter.app import LeaveSession, RunContext, _drain_keys
from kiro_meter.interaction import LiveState
from kiro_meter.models import AppConfig
from kiro_meter.pace import HolidayUnavailableError, PaceExtras, compute_pace
from tests.conftest import account_info, db_snapshot

if TYPE_CHECKING:
    from pathlib import Path

_FIRST_WEEKEND_DAY = 5
# July 2026: Wed 1 .. Fri 31 has 23 weekdays; the 4th is a Saturday.
_MONDAY = date(2026, 7, 20)
_TUESDAY = date(2026, 7, 21)
_SATURDAY = date(2026, 7, 18)
_HOLIDAY = date(2026, 7, 9)
_JULY = (date(2026, 7, 1), date(2026, 8, 1))
_JULY_WEEKDAYS = 23
_JULY_DAYS = 31
_NOW = datetime(2026, 7, 20, 12, tzinfo=UTC)


class _Holidays:
    """Holiday fixture: weekdays minus a fixed set, optionally unavailable."""

    def __init__(self, excluded: set[date], *, unavailable: bool = False) -> None:
        """Keep known holidays and optionally simulate a provider outage."""
        self.excluded = excluded
        self.unavailable = unavailable

    def working_days_between(
        self, start: date, end: date, *, country: str, region: str | None
    ) -> int:
        """Count weekdays in ``[start, end)`` that are not fixture holidays."""
        del country, region
        if self.unavailable:
            raise HolidayUnavailableError
        days = (start + timedelta(days=offset) for offset in range((end - start).days))
        return sum(
            day.weekday() < _FIRST_WEEKEND_DAY and day not in self.excluded
            for day in days
        )


def _calendar(
    leave: frozenset[date] = frozenset(), *, unavailable: bool = False
) -> AbsenceCalendar:
    return AbsenceCalendar(
        _Holidays({_HOLIDAY}, unavailable=unavailable), "BR", None, leave
    )


def test_leave_round_trips_through_the_file(tmp_path: Path) -> None:
    """Saved leave dates load back unchanged."""
    path = tmp_path / "leave.toml"
    days = frozenset({_MONDAY, _TUESDAY})
    save_leave(days, path)
    assert load_leave(path) == days


def test_missing_leave_file_means_no_leave(tmp_path: Path) -> None:
    """No file (or no path at all) is simply no leave."""
    assert load_leave(tmp_path / "absent.toml") == frozenset()
    assert load_leave(None) == frozenset()


def test_toggled_adds_then_removes() -> None:
    """Toggling a date twice restores the original set."""
    once = toggled(frozenset(), _MONDAY)
    assert once == {_MONDAY}
    assert toggled(once, _MONDAY) == frozenset()


def test_leave_weekdays_are_not_working_days() -> None:
    """Each weekday on leave removes one working day."""
    count = _calendar(frozenset({_MONDAY, _TUESDAY})).count_working_days(*_JULY)
    assert count.days == _JULY_WEEKDAYS - 1 - 2
    assert count.holidays_available


def test_leave_on_weekend_or_holiday_is_not_counted_twice() -> None:
    """A weekend or holiday is already absent; leave on it changes nothing."""
    count = _calendar(frozenset({_SATURDAY, _HOLIDAY})).count_working_days(*_JULY)
    assert count.days == _JULY_WEEKDAYS - 1


def test_leave_still_applies_when_holidays_are_unavailable() -> None:
    """Without holidays the count is weekdays minus leave, flagged unavailable."""
    absences = _calendar(frozenset({_MONDAY}), unavailable=True)
    count = absences.count_working_days(*_JULY)
    assert count.days == _JULY_WEEKDAYS - 1
    assert not count.holidays_available


def test_day_kinds_and_absence_reasons() -> None:
    """Holidays outrank leave; weekends are not absences."""
    absences = _calendar(frozenset({_MONDAY, _HOLIDAY}))
    assert absences.day_kind(_SATURDAY) == "weekend"
    assert absences.day_kind(_HOLIDAY) == "holiday"
    assert absences.day_kind(_MONDAY) == "leave"
    assert absences.day_kind(_TUESDAY) == "work"
    assert absences.absence(_SATURDAY) is None
    assert absences.absence(_HOLIDAY) == "holiday"
    assert absences.absence(_MONDAY) == "leave"


def test_month_classifies_every_date() -> None:
    """The month grid covers the cursor's whole month."""
    month = _calendar().month(_MONDAY)
    assert len(month) == _JULY_DAYS
    assert month[0][0] == date(2026, 7, 1)


def _pace(leave: frozenset[date]) -> tuple[float, int]:
    account = account_info()
    pace = compute_pace(
        account,
        db_snapshot(),
        AppConfig(workdays=True, country="BR"),
        now=_NOW,
        extras=PaceExtras(absences=_calendar(leave)),
    )
    assert pace.allowance_per_day is not None
    return pace.allowance_per_day, pace.days_forecast


def test_leave_raises_the_allowance_on_working_days() -> None:
    """Leave spreads the same limit over fewer working days."""
    allowance, forecast = _pace(frozenset())
    with_leave, forecast_with_leave = _pace(frozenset({_TUESDAY}))
    assert allowance == account_info().limit / (_JULY_WEEKDAYS - 1)
    assert with_leave == account_info().limit / (_JULY_WEEKDAYS - 2)
    assert forecast_with_leave == forecast - 1


def test_pace_reports_why_today_is_absent() -> None:
    """A leave day today is non-working and named as leave."""
    pace = compute_pace(
        account_info(),
        db_snapshot(),
        AppConfig(workdays=True, country="BR"),
        now=_NOW,
        extras=PaceExtras(absences=_calendar(frozenset({_MONDAY}))),
    )
    assert pace.non_working_today
    assert pace.absent_today == "leave"


def test_calendar_mode_ignores_leave() -> None:
    """Leave has no effect without workday pacing."""
    pace = compute_pace(
        account_info(),
        db_snapshot(),
        AppConfig(),
        now=_NOW,
        extras=PaceExtras(absences=_calendar(frozenset({_MONDAY}))),
    )
    assert pace.mode == "calendar"
    assert pace.absent_today is None


def _session(
    tmp_path: Path, client: httpx.Client, *, workdays: bool = True
) -> LeaveSession:
    ctx = RunContext(
        db_path=tmp_path / "db.sqlite3",
        sessions_dir=tmp_path / "sessions",
        client=client,
        tz=UTC,
        holidays=_Holidays({_HOLIDAY}),
        state_db_path=tmp_path / "state.sqlite3",
        leave_path=tmp_path / "leave.toml",
    )
    return LeaveSession(AppConfig(workdays=workdays, country="BR"), ctx, frozenset())


def test_toggle_saves_working_days_only(tmp_path: Path) -> None:
    """Working days toggle and persist; weekends and holidays are refused."""
    with httpx.Client() as client:
        session = _session(tmp_path, client)
        session.toggle(_MONDAY)
        session.toggle(_SATURDAY)
        session.toggle(_HOLIDAY)
    assert session.leave == {_MONDAY}
    assert load_leave(tmp_path / "leave.toml") == {_MONDAY}


def test_calendar_mode_panel_is_disabled(tmp_path: Path) -> None:
    """Without workday pacing the panel shows a note and toggles nothing."""
    with httpx.Client() as client:
        session = _session(tmp_path, client, workdays=False)
        session.toggle(_MONDAY)
        month = session.month(_MONDAY, _MONDAY)
    assert session.leave == frozenset()
    assert month is not None
    assert not month.enabled


def test_keys_open_the_panel_and_toggle_the_selected_day(tmp_path: Path) -> None:
    """V opens on today, right moves a day, space marks it as leave."""
    keys: queue.Queue[str] = queue.Queue()
    for key in ("v", readchar.key.RIGHT, " "):
        keys.put(key)
    with httpx.Client() as client:
        session = _session(tmp_path, client)
        ui = _drain_keys(keys, LiveState(), session, _MONDAY)
    assert ui.leave_cursor == _TUESDAY
    assert session.leave == {_TUESDAY}
