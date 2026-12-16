#!/usr/bin/env python3
"""Commit a cheat push for yesterday or today when either has no activity."""

from __future__ import annotations

import html
import json
import os
import random
import re
import subprocess
import sys
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
SITE_INDEX_PATH = ROOT / "site" / "index.html"
STATUS_START = "<!-- AUTO_CHEAT_STATUS_START -->"
STATUS_END = "<!-- AUTO_CHEAT_STATUS_END -->"
CHEAT_SUBJECT = re.compile(r"^cheat((?:\[\d\])+):")
GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
CONTRIBUTION_QUERY = """
query ContributionsForDate($from: DateTime!, $to: DateTime!) {
  viewer {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
      }
    }
  }
}
"""
REASONS = (
    "pagod sa work",
    "tinatamad ako mag-code",
    "katamad magcode ngayon",
    "antok na pag-uwi",
    "pahinga muna, bukas ulit",
)


def format_counter(value: int) -> str:
    """Render a non-negative decimal counter with one bracket per digit."""
    if value < 0:
        raise ValueError("counter must be non-negative")
    return "".join(f"[{digit}]" for digit in str(value))


def latest_counter(subjects: Iterable[str]) -> int | None:
    """Return the counter from the newest matching cheat commit subject."""
    for subject in subjects:
        match = CHEAT_SUBJECT.match(subject)
        if match:
            digits = re.findall(r"\[(\d)\]", match.group(1))
            return int("".join(digits))
    return None


def author_date_in_utc(value: str) -> date:
    """Convert a Git author timestamp to its UTC calendar date."""
    timestamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        raise ValueError(f"git returned a timestamp without a timezone: {value}")
    return timestamp.astimezone(timezone.utc).date()


def has_commit_on_utc_date(author_dates: Iterable[str], target_date: date) -> bool:
    """Check whether any commit author date falls on the target UTC date."""
    return any(author_date_in_utc(value) == target_date for value in author_dates)


def has_own_cheat_commit_on_utc_date(
    records: Iterable[str], target_date: date, author_email: str
) -> bool:
    """Check for this account's cheat commit to make the scheduled retry safe."""
    expected_email = author_email.casefold()
    for record in records:
        author_timestamp, separator, remaining = record.partition("\t")
        if not separator:
            raise ValueError("git returned an invalid commit record")
        commit_email, separator, subject = remaining.partition("\t")
        if not separator:
            raise ValueError("git returned an invalid commit record")
        if (
            commit_email.casefold() == expected_email
            and CHEAT_SUBJECT.match(subject)
            and author_date_in_utc(author_timestamp) == target_date
        ):
            return True
    return False


def git_lines(*args: str, env: dict[str, str] | None = None) -> list[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **env} if env else None,
    )
    return result.stdout.splitlines()


def github_contribution_count(
    token: str, start: datetime, end: datetime
) -> int:
    """Return the authenticated GitHub account's contributions in a UTC range."""
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("contribution query timestamps must include a timezone")

    variables = {
        "from": start.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "to": end.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    request_body = json.dumps(
        {"query": CONTRIBUTION_QUERY, "variables": variables}
    ).encode("utf-8")
    request = Request(
        GITHUB_GRAPHQL_URL,
        data=request_body,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "github-cheat-push-streak-tracker",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=20) as response:
            response_body = response.read()
    except HTTPError as error:
        raise ValueError(
            f"GitHub GraphQL API returned HTTP {error.code}"
        ) from error
    except URLError as error:
        raise ValueError("Could not reach the GitHub GraphQL API") from error

    try:
        result = json.loads(response_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("GitHub GraphQL API returned invalid JSON") from error

    if not isinstance(result, dict):
        raise ValueError("GitHub GraphQL API returned an invalid response")
    errors = result.get("errors")
    if errors:
        messages = [
            error.get("message", "Unknown GraphQL error")
            for error in errors
            if isinstance(error, dict)
        ]
        detail = "; ".join(messages) or "Unknown GraphQL error"
        raise ValueError(f"GitHub GraphQL query failed: {detail}")

    data = result.get("data")
    viewer = data.get("viewer") if isinstance(data, dict) else None
    collection = (
        viewer.get("contributionsCollection") if isinstance(viewer, dict) else None
    )
    calendar = (
        collection.get("contributionCalendar")
        if isinstance(collection, dict)
        else None
    )
    count = calendar.get("totalContributions") if isinstance(calendar, dict) else None
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise ValueError(
            "GitHub GraphQL response did not include a valid contribution count"
        )
    return count


def update_status_panel(counter: str, contribution_date: date, reason: str) -> None:
    """Replace the marked HTML fragment with the latest auto-push details."""
    lines = SITE_INDEX_PATH.read_text(encoding="utf-8").splitlines()
    starts = [index for index, line in enumerate(lines) if line.strip() == STATUS_START]
    ends = [index for index, line in enumerate(lines) if line.strip() == STATUS_END]
    if len(starts) != 1 or len(ends) != 1 or ends[0] <= starts[0] + 1:
        raise ValueError(
            "site/index.html must contain one complete auto-cheat status block"
        )

    safe_counter = html.escape(counter)
    safe_reason = html.escape(reason, quote=True)
    digit_markup = " ".join(
        f'<span class="counter-digit" aria-hidden="true">[{digit}]</span>'
        for digit in counter
        if digit.isdecimal()
    )
    iso_date = contribution_date.isoformat()
    replacement = [
        '            <div class="status-summary">',
        '              <p class="status-source">Automated</p>',
        '              <p class="metric-label">Counter</p>',
        (
            '              <p class="counter-display" '
            f'aria-label="Counter {safe_counter}">'
            f"{digit_markup}</p>"
        ),
        '              <dl class="status-details">',
        '                <div>',
        '                  <dt>Contribution date (UTC)</dt>',
        f'                  <dd><time datetime="{iso_date}">{iso_date}</time></dd>',
        '                </div>',
        '                <div>',
        '                  <dt>Reason</dt>',
        f'                  <dd lang="fil">{safe_reason}</dd>',
        '                </div>',
        '              </dl>',
        '            </div>',
    ]
    lines[starts[0] + 1 : ends[0]] = replacement
    with SITE_INDEX_PATH.open("w", encoding="utf-8", newline="") as site_file:
        site_file.write("\n".join(lines) + "\n")


def set_output(key: str, value: str) -> None:
    """Write a step output for GitHub Actions or print it locally."""
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8", newline="") as output:
            output.write(f"{key}={value}\n")
    else:
        print(f"{key}={value}")


def prepare_commit(
    now: datetime | None = None, days_ago: int = 0
) -> tuple[bool, str | None]:
    """Skip existing account activity or prepare one dashboard update."""
    email = os.environ.get("CHEAT_COMMIT_EMAIL", "").strip()
    if not email or "@" not in email:
        raise ValueError(
            "Set the repository variable CHEAT_COMMIT_EMAIL to a GitHub-linked email"
        )

    token = os.environ.get("GH_PROFILE_READ_TOKEN", "").strip()
    if not token:
        raise ValueError(
            "Set the repository secret GH_PROFILE_READ_TOKEN with read:user access"
        )

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        raise ValueError("current time must include a timezone")
    current_utc = current_time.astimezone(timezone.utc)
    contribution_date = current_utc.date() - timedelta(days=days_ago)

    # This local guard keeps later runs idempotent if GitHub's graph lags.
    own_cheat_commits = git_lines("log", "--format=%aI%x09%ae%x09%s", "HEAD")
    if has_own_cheat_commit_on_utc_date(
        own_cheat_commits, contribution_date, email
    ):
        print(
            f"Skipping: Auto-cheat commit already exists on UTC date {contribution_date}."
        )
        return False, None

    start_of_day = datetime.combine(contribution_date, time.min, timezone.utc)
    end = current_utc
    if days_ago:
        end = datetime.combine(contribution_date, time(23, 59, 59), timezone.utc)
    contributions = github_contribution_count(token, start_of_day, end)
    if contributions > 0:
        print(
            f"Skipping: Found {contributions} GitHub contribution(s) on UTC date {contribution_date}."
        )
        return False, None

    subjects = git_lines("log", "--format=%s", "HEAD")
    current_counter = latest_counter(subjects)
    if current_counter is None:
        raise ValueError(
            "No existing cheat counter found in main history; refusing to reset it"
        )

    counter = format_counter(current_counter + 1)
    reason = random.choice(REASONS)
    commit_message = f"cheat{counter}: {reason}"
    print(f"Prepared cheat commit for UTC date {contribution_date}: {commit_message}")
    update_status_panel(counter, contribution_date, reason)
    return True, commit_message


def commit_day(now: datetime, days_ago: int) -> bool:
    """Commit the dashboard for one UTC day if that day has no activity."""
    should_commit, commit_message = prepare_commit(now, days_ago)
    if not should_commit or commit_message is None:
        return False

    dates = None
    if days_ago:
        # A late run still has to count on the day it missed.
        missed_day = now.astimezone(timezone.utc).date() - timedelta(days=days_ago)
        noon = f"{missed_day.isoformat()}T12:00:00Z"
        dates = {"GIT_AUTHOR_DATE": noon, "GIT_COMMITTER_DATE": noon}
    git_lines("add", "--", str(SITE_INDEX_PATH))
    git_lines("commit", "-m", commit_message, env=dates)
    return True


def main(now: datetime | None = None) -> int:
    """Cover yesterday, then today, and tell the workflow whether to push."""
    current_time = now or datetime.now(timezone.utc)
    committed = False
    try:
        # Oldest first, so the counter rises with the contribution date.
        for days_ago in (1, 0):
            if commit_day(current_time, days_ago):
                committed = True
                # Reported at once, so a later failure cannot drop this commit.
                set_output("should_commit", "true")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Daily cheat-push preparation failed: {error}", file=sys.stderr)
        return 1

    if not committed:
        set_output("should_commit", "false")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
