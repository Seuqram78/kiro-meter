# kiro-meter

A personal, unofficial TUI (terminal UI) for visualizing [Kiro CLI](https://kiro.dev)
credit usage, meant to be run and read directly in a terminal. It reads Kiro's
local data for live spend and shows how your consumption tracks against your
billing cycle — with a plan gauge, pacing, and a per-folder/model breakdown.

## What this is

I built this **for my own needs** and I'm sharing it as-is. It is **not
affiliated with Kiro or AWS**. If you want it to behave differently, please
**open a PR** — maintenance is best-effort and feature requests may not be
picked up. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Scope

Works against **Kiro** (AWS's tool) only — both CLI and IDE are in scope, though
only the CLI is supported today (the IDE uses a different data location and
mechanism). Other AI tools/vendors are out of scope; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## What it shows

- **Plan gauge** — credits used vs your plan limit and the reset date, coloured
  green → amber → red by usage (official, when a valid Kiro session exists).
- **Today** — today's credit spend against two budgets: `even` (the flat
  allowance an even spender would have) and `actual` (what's genuinely left,
  spread over today and the days remaining). Only `actual` is colour-coded,
  since banking slack early and spending it later reads as far "over" the even
  line while sitting well inside the real one.
- **Pace** — `allowance` (even daily budget = limit ÷ cycle length) vs
  `can spend` (remaining ÷ days left).
- **Burn rate** — recent credits per minute.
- **Usage by folder & model** — a bar chart of where this cycle's credits went,
  every folder/model pair with a total row.
- **Live meter** — a "next reading" countdown so you can see the auto-refresh.

Every number is labelled by provenance: **`official`** (from Kiro's account
endpoint) or **`local`** (derived from local data). If the Kiro session is
expired, the monitor keeps running on local data and prompts you to re-login.

## Install

Installed straight from this repo with [uv](https://docs.astral.sh/uv/) — it is
not published to PyPI; you install it directly from the Git repository.

```sh
# install the command
uv tool install git+https://github.com/Seuqram78/kiro-meter

# run without installing
uvx --from git+https://github.com/Seuqram78/kiro-meter kiro-meter

# pin to a release
uv tool install git+https://github.com/Seuqram78/kiro-meter@v26.7.0
```

Needs **Python 3.14** (uv will provision it automatically).

### Updating (manual — it does not auto-update)

A git install pins to the commit resolved at install time; new commits on `main`
do not update you until you ask:

```sh
uv tool upgrade kiro-meter
# or force the latest main if upgrade doesn't move (cached revision):
uv tool install --force git+https://github.com/Seuqram78/kiro-meter
```

A `@v26.7.0`-pinned install won't cross the tag; install a newer tag to move.
Releases use calendar versioning: `YY.M.PATCH` (e.g. `26.7.0` = 2026-07, patch 0).

On first run it asks whether to pace against working days (and, if so, your
country/region for public holidays, suggested from a list) and saves the answer
to `~/.kiro-meter/config.toml`.

## Usage

```sh
kiro-meter                 # live monitor (Ctrl-C to quit)
kiro-meter --once          # print one snapshot and exit
kiro-meter --json          # machine-readable snapshot (implies --once)
kiro-meter --no-account    # local data only; skip the official-limit call
kiro-meter -report         # choose year, month, nesting; generate a PDF report
```

| Flag | Effect |
|------|--------|
| `--once` | Print a single snapshot and exit instead of the live view. |
| `--json` | Emit the snapshot as JSON (implies `--once`) — see [JSON schema](#json-schema---json) below. |
| `--no-account` | Skip the account call; render local spend only. |
| `--refresh N` | Live refresh interval in seconds. |
| `--timezone TZ` | Timezone for the "today" boundary (e.g. `America/Sao_Paulo`). Defaults to UTC if unset. |
| `--reconfigure` | Re-run the first-time setup. |
| `-report` / `--report` | Generate a standalone PDF license usage report. |

### License usage report

Run `kiro-meter -report`. Choose a year from the retained CLI sessions, a month
within that year, and a folder nesting level from 1 through the maximum depth
for that month's folders. Each nesting option previews the resulting groups.
Depth counts from the filesystem root, just like the dashboard: `/work/api/src`
at depth 2 belongs to `/work/api`.
Project labels retain that folder path in the allocation table and daily heatmap.

The tool saves a uniquely named `kiro-usage-YYYY-MM-nN-TIMESTAMP.pdf` in the
current directory and prints its path. It includes project allocation,
a daily credit heatmap by project, and daily totals. The PDF uses a single
page sized to its content, with small margins and all business days in one table.
Day headings include weekday initials. Fixed colour
bands (0, >0-10, >10-50, >50-100, >100-300, >300 credits) keep smaller days visible
when one day has a large spike. Each cell shows exact credits; future dates show
a dash. More dates or wider values increase the page width; more projects
increase its height. Text and tables keep their font sizes, with no shrink-to-fit.
No browser or external assets are required.

For the current month, the report also fetches official current billing-cycle
capacity and estimates exhaustion using average credits per elapsed business day.
The report excludes weekends and uses the dashboard's configured country/region
public holidays. "Before reset" counts business days after estimated exhaustion,
excluding the reset date. Remaining demand starts on the next business day;
the elapsed count includes today when it is a business day. If holidays cannot
be loaded, the report uses Monday-Friday and labels the missing holiday coverage.
Without a configured country, it uses Monday-Friday and states that holidays
are not configured. Business-day reporting applies even if calendar pacing is
selected for the live dashboard.
That panel states its own cycle dates; billing cycles may differ from calendar
months. Historical months contain local allocations only. `--no-account` skips
the account call; `--timezone` controls month and day boundaries. Report mode
uses saved settings without running first-time setup.

Local allocations are approximate: each session's cumulative credits follow
its last update date and recorded model. Sessions spanning months or changing
models can distort daily/monthly attribution. Zero heatmap cells mean no
retained business-day allocation, not confirmed inactivity. Official account
totals include all usage, while local allocations omit weekends and holidays.
Deleted sessions and IDE usage
are absent. The report does not measure productivity or investment returns.

### Exit codes (`--once`)

| Code | Meaning |
|------|---------|
| `0` | OK — below the near-limit threshold. |
| `10` | Near the plan limit (≥ 90%). |
| `11` | At or over the plan limit. |
| `20` | Indeterminate — no official limit available. |
| `30` | Error fetching the official limit. |

### Leave (absent days)

With working-day pacing, weekdays you don't work are **absent days**. They
come from two sources: public holidays (from your configured country/region)
and **leave** that you mark yourself. Pacing leaves absent days out whatever
their source, so a week of leave raises your allowance on the days you do
work. The Today line names the reason on an absent day (`public holiday` or
`on leave`).

Press `v` in the live view to open the leave calendar:

| Key | Effect |
|-----|--------|
| `←` `→` | Move one day |
| `↑` `↓` | Move one week |
| `[` `]` | Previous / next month |
| `space` | Toggle leave on the selected day (weekends and holidays can't be toggled) |
| `v` / `esc` | Close the calendar |

Each toggle is saved to `~/.kiro-meter/leave.toml` right away, and pacing
updates on the next frame. Leave has no effect in calendar pacing mode and
**does not affect the license usage report**, which still excludes only
weekends and public holidays.

### JSON schema (`--json`)

`--json` prints the full snapshot as one compact line — full parity with what the
live view renders, structured for scripts and AI agents rather than a terminal.
Pretty-printed here for readability:

```json
{
  "schema_version": 3,
  "generated_at": "2026-07-29T12:00:00+00:00",
  "account_status": "ok",
  "account": {
    "email": "user@example.com",
    "tier": "KIRO FREE",
    "sub_type": "FREE",
    "used": 11.21,
    "limit": 50.0,
    "currency": "USD",
    "next_reset": "2026-08-01T00:00:00+00:00",
    "overage_used": 0.0,
    "overage_cap": 10000.0,
    "overage_enabled": false
  },
  "today": { "credits": 0.31, "turns": 18, "flagged": false },
  "burn_rate_per_min": 0.02,
  "pace": {
    "mode": "calendar",
    "allowance_per_day": 1.61,
    "can_spend_credits": 11.37,
    "if_done_today_per_day": 1.72,
    "since_day_start_per_day": 1.69,
    "today_budget": 1.69,
    "days_gone": 26,
    "days_forecast": 3,
    "today_fraction": 0.15,
    "projection_runout": null,
    "non_working_today": false,
    "holidays_available": true,
    "absent_today": null
  },
  "usage": {
    "scope": "this cycle",
    "by_folder_model": [
      ["/home/me/proj-a", "sonnet-4.5", 8, 0.21],
      ["/home/me/proj-b", "haiku-4.5", 12, 0.10]
    ],
    "total_credits": 0.31,
    "total_turns": 20
  }
}
```

| Field | Type | Meaning |
|-------|------|---------|
| `schema_version` | integer | Increments on any breaking change to this shape; check it defensively. |
| `generated_at` | string (ISO-8601) | When this snapshot was taken. |
| `account_status` | string | `ok`, `needs_login`, `disabled`, or `error` — see exit codes above. |
| `account` | object or `null` | `null` unless `account_status` is `ok`. |
| `account.used` / `.limit` | number | Official credits used vs. plan limit. |
| `account.tier` / `.sub_type` | string | Plan name and subscription type. |
| `account.next_reset` | string (ISO-8601) | Start of the next billing cycle. |
| `account.overage_used` / `.overage_cap` / `.overage_enabled` | number / number / boolean | Overage state, if enabled. |
| `today.credits` / `.turns` | number / integer | Today's spend: the API-usage baseline diff when an account is available, else the local session-file sum (always present). |
| `today.flagged` | boolean | `true` when the local session-file sum exceeds the API-baseline figure, signalling the two sources disagree. |
| `burn_rate_per_min` | number or `null` | Recent local credits/minute. |
| `pace` | object or `null` | `null` whenever `account` is `null`. |
| `pace.mode` | string | `calendar` or `workday`. |
| `pace.allowance_per_day` | number or `null` | Flat even-budget daily rate: `limit / cycle length`. |
| `pace.can_spend_credits` | number or `null` | Schedule-adherence balance in credits: `(whole days into the cycle, today included) × allowance − used`. Positive means ahead of the ideal even-pace line (banked slack); negative means over it. |
| `pace.if_done_today_per_day` | number or `null` | Daily rate for the rest of the cycle **after today**, assuming no more spend happens today. Whole days only (tomorrow → reset). |
| `pace.since_day_start_per_day` | number or `null` | Rate for the rest of the cycle (today included, whole days), but with the numerator frozen to this morning's API-usage baseline instead of the current `used` — isolates today's actual spending from the rest of the calculation. `null` when no baseline is available yet. |
| `pace.today_budget` | number or `null` | **Today's actual ceiling**: what was still available at the start of today spread over today and every whole day left (`(limit − this morning's baseline) / days left including today`). Unlike `allowance_per_day` this counts banked slack, so an underspent cycle raises it. Frozen to this morning's baseline so it holds still all day; falls back to the live `used` total before the day's first baseline exists. `null` on the last day of the cycle. |
| `pace.days_gone` / `.days_forecast` | integer | Whole days fully completed before today, and whole days remaining after today until reset (today itself is neither — it's the in-progress day). `days_forecast` is the denominator `if_done_today_per_day` uses. Every day count in `pace` is a whole number — none of these are fractional. |
| `pace.projection_runout` | string (ISO-8601) or `null` | Projected credit-exhaustion date, if trending over. |
| `pace.non_working_today` | boolean | `true` when today is not a working day in workday mode (weekend, public holiday, or leave). |
| `pace.holidays_available` | boolean | `false` when public holidays could not be fetched; working days then exclude only weekends and leave. |
| `pace.absent_today` | string or `null` | Why today is an absent weekday in workday mode: `holiday` or `leave`; `null` otherwise. |
| `usage` | object or `null` | `null` when there's no local spend data yet. |
| `usage.scope` | string | `"this cycle"` when `account` is present, else `"recent"`. |
| `usage.by_folder_model` | array of `[folder, model, turns, credits]` | One row per folder/model pair, all of them (not truncated). Array-of-arrays rather than objects to avoid repeating 4 key names per row — cheaper in tokens for a script or AI agent parsing many rows. Field order is fixed as documented here. |
| `usage.total_credits` / `.total_turns` | number / integer | Sum across every row in `by_folder_model`. |

## How it works (and how auth is handled)

- **Spend** is read from Kiro CLI's **local session files**
  (`~/.kiro/sessions/cli/*.json`, one per conversation), opened **read-only**.
  Each turn's credit cost lives at
  `session_state.conversation_metadata.user_turn_metadatas[*].metering_usage`.
- **The official plan limit** is fetched by **reusing the bearer token that
  kiro-cli already stored** (in the `auth_kv` table of its local SQLite database,
  `~/.local/share/kiro-cli/data.sqlite3`) to call an **undocumented**
  AWS/CodeWhisperer endpoint (`getUsageLimits`).
- It **never logs you in and never refreshes tokens** — kiro-cli owns the entire
  auth lifecycle. Whatever you logged into kiro-cli with (Google/GitHub social,
  AWS Builder ID, or IAM Identity Center) simply works, because the tool only
  reuses the token kiro-cli put there. If the token is expired, the tool shows a
  banner asking you to run `kiro-cli` (or `kiro-cli user login`) and keeps
  rendering local spend in the meantime.

Nothing is sent anywhere except that one authenticated call to Kiro's own
account endpoint. No telemetry.

## ⚠️ This is a fragile implementation

It depends on **undocumented internals** of the Kiro CLI: the local session-file
JSON schema, the SQLite token-store format, and the `getUsageLimits`
request/response shape. **Any Kiro CLI update can change these and break the
tool** — either silently (wrong numbers) or loudly (errors).

It was built against the Kiro CLI as observed on **2026-07-29**, and there is
**no guarantee** it keeps working as Kiro evolves. If it breaks, that is
expected — please open an issue or, better, a PR.

## Contributing

Forks and pull requests are welcome. This is a personal project, so reviews and
releases are best-effort.

## License

[MIT](LICENSE).

## Development

Requires Python 3.14 (pinned via `.python-version`).

```sh
uv sync
./lint.sh           # the linting standard — run this before every commit
uv run pytest
```

- **`./lint.sh` is the linting standard.** It is the single entry point and the
  only thing that has to pass: `ruff check --fix`, `ruff check`, `ruff format
  --check`, `complexipy` cognitive-complexity limits, the
  `tests/test_code_quality.sh` escape-hatch gate, and a `pip-audit`
  vulnerability audit of the pinned dependency set. It exits non-zero on the
  first failure, so a green run means every gate passed. Don't run the
  individual `ruff` commands as a substitute — they are a subset.
- `tests/test_code_quality.sh` enforces what ruff structurally cannot: ruff has
  no rule forbidding *looser ruff configuration*. It fails on any inline
  `# noqa` and on any top-level ignore or `per-file-ignores` entry that isn't in
  its sanctioned baseline — so new escape hatches have to be added to the
  baseline deliberately rather than slipped into `pyproject.toml`. See
  [the design doc](docs/superpowers/specs/) for the policy it encodes.
- `uv run pytest` is the behavioural suite and is deliberately *not* part of
  `lint.sh` — linting and testing are separate gates. Run both.
