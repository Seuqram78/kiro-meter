"""Shared, immutable data types passed between kiro-meter modules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, NamedTuple

if TYPE_CHECKING:
    from datetime import date, datetime

AccountStatus = Literal["ok", "needs_login", "disabled", "error"]
"""Outcome of trying to obtain the official account limit."""

PaceMode = Literal["calendar", "workday"]
"""Whether pacing counts every calendar day or only working days."""

AbsenceKind = Literal["holiday", "leave"]
"""Why a weekday is an absent (non-working) day."""

DayKind = Literal["work", "weekend", "holiday", "leave"]
"""How one calendar date is classified for workday pacing."""


@dataclass(frozen=True)
class ConversationRow:
    """One Kiro conversation's spend, as read from a local session file."""

    folder: str
    model_id: str | None
    credits: float
    updated_at_ms: int


class UsageRow(NamedTuple):
    """One aggregated usage group: a folder, a model, and their totals.

    A NamedTuple rather than a dataclass so the several places that already
    unpack or index these rows positionally (JSON export included) keep
    working unchanged, while new code can read them by field name.
    """

    folder: str
    model: str
    turns: int
    credits: float


@dataclass(frozen=True)
class DbSnapshot:
    """Aggregated local spend for the current view."""

    today_credits: float
    today_turns: int
    burn_rate_per_min: float | None
    by_folder_model: tuple[UsageRow, ...]
    recent: tuple[ConversationRow, ...]
    approx: bool


@dataclass(frozen=True)
class AccountInfo:
    """Official plan usage returned by the getUsageLimits endpoint."""

    email: str
    tier: str
    sub_type: str
    used: float
    limit: float
    overage_used: float
    overage_cap: float
    overage_rate: float
    overage_enabled: bool
    next_reset: datetime
    currency: str
    fetched_at: datetime


@dataclass(frozen=True)
class PaceInfo:
    """Derived pacing numbers comparing spend against the billing cycle."""

    mode: PaceMode
    allowance_per_day: float | None
    can_spend_credits: float | None
    if_done_today_per_day: float | None
    since_day_start_per_day: float | None
    today_budget: float | None
    days_gone: int
    days_forecast: int
    today_fraction: float | None
    projection_runout: datetime | None
    non_working_today: bool
    holidays_available: bool
    absent_today: AbsenceKind | None = None
    """Why today is an absent weekday, or None on a working day or weekend."""


@dataclass(frozen=True)
class LeaveMonth:
    """One month of the in-app leave calendar, classified for rendering."""

    cursor: date
    """The selected date; its month is the one displayed."""
    today: date
    days: tuple[tuple[date, DayKind], ...]
    """Every date of the cursor's month with its classification."""
    enabled: bool = True
    """False in calendar pacing mode, where leave has no effect."""


@dataclass(frozen=True)
class AppConfig:
    """User-facing runtime configuration."""

    refresh_seconds: int = 30
    use_account: bool = True
    workdays: bool = False
    country: str | None = None
    region: str | None = None
    timezone: str | None = None


@dataclass(frozen=True)
class Snapshot:
    """Everything render needs for one frame."""

    db: DbSnapshot
    account: AccountInfo | None
    account_status: AccountStatus
    pace: PaceInfo | None
    generated_at: datetime
    today_flagged: bool = False
    """Whether the local session-file sum for today exceeds the API-baseline diff."""
    leave_month: LeaveMonth | None = None
    """The leave calendar to draw while the live view's leave panel is open."""
