import re
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


from scripts.auto_cheat_push import (
    EARLIEST_SCHEDULED_UTC,
    ROOT,
    author_date_in_utc,
    format_counter,
    has_commit_on_utc_date,
    latest_counter,
    prepare_commit,
)


class CounterTests(unittest.TestCase):
    def test_counter_keeps_one_bracket_per_digit(self) -> None:
        self.assertEqual(format_counter(84), "[8][4]")
        self.assertEqual(format_counter(99 + 1), "[1][0][0]")
        self.assertEqual(format_counter(999 + 1), "[1][0][0][0]")

    def test_latest_counter_is_incremented_as_decimal(self) -> None:
        subjects = ["docs: update status", "cheat[8][4]: katamad magcode ngayon"]
        current = latest_counter(subjects)
        self.assertEqual(current, 84)
        self.assertEqual(format_counter(current + 1), "[8][5]")

    def test_missing_counter_is_not_silently_reset(self) -> None:
        self.assertIsNone(latest_counter(["feat: start project"]))


class UtcContributionDateTests(unittest.TestCase):
    def test_manila_late_evening_maps_to_same_utc_date(self) -> None:
        self.assertEqual(
            author_date_in_utc("2026-11-29T23:30:00+08:00"), date(2026, 11, 29)
        )

    def test_manila_early_morning_maps_to_previous_utc_date(self) -> None:
        self.assertEqual(
            author_date_in_utc("2026-11-29T07:59:00+08:00"), date(2026, 11, 28)
        )

    def test_any_author_commit_counts_for_utc_date_check(self) -> None:
        records = [
            "2026-11-29T07:59:00+08:00",
            "2026-11-29T23:30:00+08:00",
        ]
        self.assertTrue(
            has_commit_on_utc_date(records, date(2026, 11, 29))
        )
        self.assertFalse(
            has_commit_on_utc_date(records[:1], date(2026, 11, 29))
        )


class PrepareCommitTests(unittest.TestCase):
    def test_existing_commit_skips_without_changing_site(self) -> None:
        site = "\n".join(
            (
                "<section>",
                "<!-- AUTO_CHEAT_STATUS_START -->",
                "<p>Baseline</p>",
                "<!-- AUTO_CHEAT_STATUS_END -->",
                "</section>",
                "",
            )
        )
        with TemporaryDirectory() as temp_dir:
            site_path = Path(temp_dir) / "index.html"
            site_path.write_text(site, encoding="utf-8")
            commit_records = [
                "2026-11-29T23:30:00+08:00\tig@example.com\t"
                "cheat[8][4]: pagod sa work"
            ]
            with (
                patch("scripts.auto_cheat_push.SITE_INDEX_PATH", site_path),
                patch("scripts.auto_cheat_push.git_lines", return_value=commit_records),
                patch.dict(
                    "os.environ",
                    {
                        "CHEAT_COMMIT_EMAIL": "ig@example.com",
                        "GH_PROFILE_READ_TOKEN": "test-token",
                    },
                ),
            ):
                should_commit, commit_message = prepare_commit(
                    datetime(2026, 11, 29, 15, 30, tzinfo=timezone.utc)
                )

            self.assertFalse(should_commit)
            self.assertIsNone(commit_message)
            self.assertEqual(site_path.read_text(encoding="utf-8"), site)

    def test_missing_commit_updates_only_the_status_panel(self) -> None:
        site = "\n".join(
            (
                "<section>",
                "<!-- AUTO_CHEAT_STATUS_START -->",
                "    <p>Baseline</p>",
                "<!-- AUTO_CHEAT_STATUS_END -->",
                "</section>",
                "",
            )
        )
        with TemporaryDirectory() as temp_dir:
            site_path = Path(temp_dir) / "index.html"
            site_path.write_text(site, encoding="utf-8")
            git_outputs = [
                [
                    "2026-11-29T07:59:00+08:00\tig@example.com\t"
                    "docs: update status"
                ],
                ["docs: update status", "cheat[8][4]: katamad magcode ngayon"],
            ]
            with (
                patch("scripts.auto_cheat_push.SITE_INDEX_PATH", site_path),
                patch("scripts.auto_cheat_push.git_lines", side_effect=git_outputs),
                patch(
                    "scripts.auto_cheat_push.github_contribution_count",
                    return_value=0,
                ),
                patch(
                    "scripts.auto_cheat_push.random.choice",
                    return_value="pagod sa work",
                ),
                patch.dict(
                    "os.environ",
                    {
                        "CHEAT_COMMIT_EMAIL": "ig@example.com",
                        "GH_PROFILE_READ_TOKEN": "test-token",
                    },
                ),
            ):
                should_commit, commit_message = prepare_commit(
                    datetime(2026, 11, 29, 15, 30, tzinfo=timezone.utc)
                )

            updated_site = site_path.read_text(encoding="utf-8")
            self.assertTrue(should_commit)
            self.assertEqual(commit_message, "cheat[8][5]: pagod sa work")
            self.assertEqual(updated_site.count("AUTO_CHEAT_STATUS_START"), 1)
            self.assertEqual(updated_site.count("AUTO_CHEAT_STATUS_END"), 1)
            self.assertIn('aria-label="Counter [8][5]"', updated_site)
            self.assertIn("[8]</span> <span class=\"counter-digit\"", updated_site)
            self.assertIn('<dd lang="fil">pagod sa work</dd>', updated_site)
            self.assertIn("2026-11-29", updated_site)
            self.assertIn("pagod sa work", updated_site)

    def test_missing_email_stops_before_site_changes(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ValueError, "CHEAT_COMMIT_EMAIL"):
                prepare_commit(datetime(2026, 11, 29, 15, 30, tzinfo=timezone.utc))


class ScheduleWindowTests(unittest.TestCase):
    SITE = "\n".join(
        (
            "<!-- AUTO_CHEAT_STATUS_START -->",
            "<p>Baseline</p>",
            "<!-- AUTO_CHEAT_STATUS_END -->",
            "",
        )
    )

    def run_prepare(
        self, event: str, now: datetime, contributions: int = 0
    ) -> tuple[bool, int, bool]:
        """Return whether it commits, the API call count, and if the site changed."""
        history = [
            ["2026-11-20T12:00:00+00:00\tig@example.com\tcheat[8][4]: antok"],
            ["cheat[8][4]: antok"],
        ]
        with TemporaryDirectory() as temp_dir:
            site_path = Path(temp_dir) / "index.html"
            site_path.write_text(self.SITE, encoding="utf-8")
            with (
                patch("scripts.auto_cheat_push.SITE_INDEX_PATH", site_path),
                patch("scripts.auto_cheat_push.git_lines", side_effect=history),
                patch(
                    "scripts.auto_cheat_push.github_contribution_count",
                    return_value=contributions,
                ) as api,
                patch("builtins.print"),
                patch.dict(
                    "os.environ",
                    {
                        "CHEAT_COMMIT_EMAIL": "ig@example.com",
                        "GH_PROFILE_READ_TOKEN": "test-token",
                        "GITHUB_EVENT_NAME": event,
                    },
                ),
            ):
                should_commit, _ = prepare_commit(now)
            changed = site_path.read_text(encoding="utf-8") != self.SITE
        return should_commit, api.call_count, changed

    def test_scheduled_run_before_window_skips_without_side_effects(self) -> None:
        now = datetime(2026, 12, 1, 4, 6, 59, tzinfo=timezone.utc)
        self.assertEqual(self.run_prepare("schedule", now), (False, 0, False))

    def test_scheduled_run_inside_window_prepares_commit(self) -> None:
        for hour, minute in ((4, 7), (12, 26), (15, 11), (23, 59)):
            now = datetime(2026, 12, 1, hour, minute, tzinfo=timezone.utc)
            with self.subTest(now=now):
                self.assertEqual(self.run_prepare("schedule", now), (True, 1, True))

    def test_scheduled_run_after_utc_midnight_skips_the_new_date(self) -> None:
        now = datetime(2026, 12, 2, 0, 30, tzinfo=timezone.utc)
        self.assertEqual(self.run_prepare("schedule", now), (False, 0, False))

    def test_window_uses_utc_for_a_manila_timestamp(self) -> None:
        manila = timezone(timedelta(hours=8))
        now = datetime(2026, 12, 1, 12, 6, tzinfo=manila)
        self.assertEqual(self.run_prepare("schedule", now), (False, 0, False))
        now = datetime(2026, 12, 1, 12, 7, tzinfo=manila)
        self.assertEqual(self.run_prepare("schedule", now), (True, 1, True))

    def test_manual_run_ignores_the_window(self) -> None:
        now = datetime(2026, 12, 2, 0, 30, tzinfo=timezone.utc)
        self.assertEqual(
            self.run_prepare("workflow_dispatch", now), (True, 1, True)
        )

    def test_existing_account_contribution_skips(self) -> None:
        now = datetime(2026, 12, 1, 16, 0, tzinfo=timezone.utc)
        self.assertEqual(
            self.run_prepare("schedule", now, contributions=1), (False, 1, False)
        )

    def test_cron_matches_the_earliest_scheduled_time(self) -> None:
        workflow = ROOT / ".github" / "workflows" / "daily-cheat-push.yml"
        crons = re.findall(
            r'- cron: "(\d+) (\d+) \* \* \*"', workflow.read_text(encoding="utf-8")
        )
        expected = (
            str(EARLIEST_SCHEDULED_UTC.minute),
            str(EARLIEST_SCHEDULED_UTC.hour),
        )
        self.assertEqual(crons, [expected])


if __name__ == "__main__":
    unittest.main()
