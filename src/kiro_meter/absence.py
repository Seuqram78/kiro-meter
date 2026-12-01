"""Absent days: weekdays taken out of workday pacing, from holidays or leave.

Weekends are the base non-working rule. An *absent day* is a weekday that is
also not worked, and it has one of two sources: a public holiday (from the
holiday provider) or a leave day the user marked in the live view. Pacing
counts working days as weekdays minus absent days, whatever their source.

Leave only feeds the dashboard's pacing. The license usage report keeps using
the holiday provider directly and never sees leave.
"""

from __future__ import annotations

import calendar
import tomllib
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from kiro_meter.config import CONFIG_PATH
from kiro_meter.pace import HolidayUnavailableError

if TYPE_CHECKING:
    from pathlib import Path

    from kiro_meter.models import AbsenceKind, DayKind
    from kiro_meter.pace import HolidayProvider

LEAVE_PATH: Path = CONFIG_PATH.parent / "leave.toml"

_FIRST_WEEKEND_DAY = 5
_ONE_DAY = timedelta(days=1)


def load_leave(path: Path | None) -> frozenset[date]:
    """Read the saved leave dates, or none when there is no file."""
    if path is None or not path.exists():
        return frozenset()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return frozenset(date.fromisoformat(str(value)) for value in data.get("days", []))


def save_leave(days: frozenset[date], path: Path) -> None:
    """Write the leave dates to ``path`` as a sorted TOML list."""
    entries = "".join(f'  "{day.isoformat()}",\n' for day in sorted(days))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"days = [\n{entries}]\n", encoding="utf-8")


def toggled(days: frozenset[date], day: date) -> frozenset[date]:
    """Return ``days`` with ``day`` added, or removed if already present."""
    return days - {day} if day in days else days | {day}


@dataclass(frozen=True)
class WorkdayCount:
    """Working days in a span, and whether public holidays were known."""

    days: int
    holidays_available: bool


@dataclass(frozen=True)
class AbsenceCalendar:
    """Classify dates and count working days, merging holidays and leave."""

    holidays: HolidayProvider
    country: str
    region: str | None
    leave: frozenset[date] = frozenset()

    def count_working_days(self, start: date, end: date) -> WorkdayCount:
        """Count weekdays in ``[start, end)`` that are not absent days.

        When holidays cannot be fetched, the count falls back to weekdays
        minus leave and reports ``holidays_available=False``; leave still
        applies, since it does not depend on the holiday source.
        """
        try:
            base = self.holidays.working_days_between(
                start, end, country=self.country, region=self.region
            )
            available = True
        except HolidayUnavailableError:
            base = _weekdays_between(start, end)
            available = False
        on_leave = sum(
            1
            for day in self.leave
            if start <= day < end and self.day_kind(day) == "leave"
        )
        return WorkdayCount(base - on_leave, available)

    def absence(self, day: date) -> AbsenceKind | None:
        """Return why ``day`` is absent, or None for a working day or weekend."""
        match self.day_kind(day):
            case "holiday":
                return "holiday"
            case "leave":
                return "leave"
            case _:
                return None

    def day_kind(self, day: date) -> DayKind:
        """Classify ``day``: a holiday outranks leave on the same weekday."""
        if day.weekday() >= _FIRST_WEEKEND_DAY:
            return "weekend"
        return self._absence_kind(day)

    def month(self, cursor: date) -> tuple[tuple[date, DayKind], ...]:
        """Classify every date in ``cursor``'s month."""
        first = cursor.replace(day=1)
        length = calendar.monthrange(cursor.year, cursor.month)[1]
        return tuple(
            (day, self.day_kind(day))
            for day in (first + timedelta(days=offset) for offset in range(length))
        )

    def _absence_kind(self, day: date) -> DayKind:
        """Classify a weekday as holiday, leave, or work."""
        if self._is_holiday(day):
            return "holiday"
        return "leave" if day in self.leave else "work"

    def _is_holiday(self, day: date) -> bool:
        """Whether a weekday is a public holiday; unknown counts as not."""
        try:
            return (
                self.holidays.working_days_between(
                    day, day + _ONE_DAY, country=self.country, region=self.region
                )
                == 0
            )
        except HolidayUnavailableError:
            return False


def _weekdays_between(start: date, end: date) -> int:
    """Count Monday to Friday days in ``[start, end)``."""
    count = 0
    day = start
    while day < end:
        if day.weekday() < _FIRST_WEEKEND_DAY:
            count += 1
        day += _ONE_DAY
    return count
