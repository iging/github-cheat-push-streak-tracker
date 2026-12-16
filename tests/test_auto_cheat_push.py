import os
import subprocess
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


from scripts.auto_cheat_push import (
    author_date_in_utc,
    format_counter,
    has_commit_on_utc_date,
    latest_counter,
    main,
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

    def test_late_scheduled_run_uses_the_date_it_starts_on(self) -> None:
        for hour, minute in ((0, 0), (3, 42), (15, 30), (23, 59)):
            now = datetime(2026, 12, 3, hour, minute, tzinfo=timezone.utc)
            with self.subTest(now=now):
                self.assertEqual(self.run_prepare("schedule", now), (True, 1, True))

    def test_manual_run_prepares_commit(self) -> None:
        now = datetime(2026, 12, 3, 3, 42, tzinfo=timezone.utc)
        self.assertEqual(
            self.run_prepare("workflow_dispatch", now), (True, 1, True)
        )

    def test_existing_account_contribution_skips(self) -> None:
        now = datetime(2026, 12, 1, 16, 0, tzinfo=timezone.utc)
        self.assertEqual(
            self.run_prepare("schedule", now, contributions=1), (False, 1, False)
        )


class BackfillTests(unittest.TestCase):
    """Run main() against a throwaway repository with real git commits."""

    NOW = datetime(2026, 12, 16, 7, 0, tzinfo=timezone.utc)

    def git(self, *args: str, env: dict[str, str] | None = None) -> str:
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, **(env or {})},
        ).stdout

    def setUp(self) -> None:
        temp_dir = TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.repo = Path(temp_dir.name)
        self.site = self.repo / "site" / "index.html"
        self.site.parent.mkdir()
        self.site.write_text(ScheduleWindowTests.SITE, encoding="utf-8")
        environment = patch.dict(
            "os.environ",
            {
                "CHEAT_COMMIT_EMAIL": "ig@example.com",
                "GH_PROFILE_READ_TOKEN": "test-token",
                "GIT_AUTHOR_NAME": "ig",
                "GIT_AUTHOR_EMAIL": "ig@example.com",
                "GIT_COMMITTER_NAME": "ig",
                "GIT_COMMITTER_EMAIL": "ig@example.com",
                "GITHUB_OUTPUT": str(self.repo / "output.txt"),
            },
        )
        environment.start()
        self.addCleanup(environment.stop)
        self.git("init", "-q")
        self.git("config", "commit.gpgsign", "false")

    def seed(self, when: str) -> None:
        self.git("add", "--", "site/index.html")
        self.git(
            "commit",
            "-qm",
            "cheat[9][3]: antok",
            env={"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when},
        )

    def run_main(self, contributions: list[int]) -> list[tuple]:
        """Run main() and return the (start, end) of each contribution query."""
        with (
            patch("scripts.auto_cheat_push.ROOT", self.repo),
            patch("scripts.auto_cheat_push.SITE_INDEX_PATH", self.site),
            patch(
                "scripts.auto_cheat_push.github_contribution_count",
                side_effect=contributions,
            ) as api,
            patch("scripts.auto_cheat_push.random.choice", return_value="antok"),
            patch("builtins.print"),
        ):
            self.assertEqual(main(self.NOW), 0)
        return [call.args[1:] for call in api.call_args_list]

    def history(self) -> list[str]:
        return self.git("log", "--format=%s|%aI|%cI").splitlines()

    def test_late_run_backfills_only_the_missed_day(self) -> None:
        self.seed("2026-12-16T00:14:34+00:00")
        queries = self.run_main([0])

        day = datetime(2026, 12, 15, tzinfo=timezone.utc)
        self.assertEqual(queries, [(day, day.replace(hour=23, minute=59, second=59))])
        history = self.history()
        self.assertEqual(len(history), 2)
        subject, authored, committed = history[0].split("|")
        self.assertEqual(subject, "cheat[9][4]: antok")
        self.assertTrue(authored.startswith("2026-12-15T12:00:00"))
        self.assertTrue(committed.startswith("2026-12-15T12:00:00"))

        self.run_main([])
        self.assertEqual(len(self.history()), 2)

    def test_both_missed_days_get_consecutive_counters(self) -> None:
        self.seed("2026-12-13T12:00:00+00:00")
        self.run_main([0, 0])

        subjects = [line.split("|")[0] for line in self.history()]
        self.assertEqual(
            subjects,
            ["cheat[9][5]: antok", "cheat[9][4]: antok", "cheat[9][3]: antok"],
        )
        self.assertFalse(self.history()[0].split("|")[1].startswith("2026-12-15"))
        self.assertEqual(self.git("status", "--porcelain", "site"), "")

    def test_failure_today_still_pushes_the_backfill(self) -> None:
        self.seed("2026-12-13T12:00:00+00:00")
        with (
            patch("scripts.auto_cheat_push.ROOT", self.repo),
            patch("scripts.auto_cheat_push.SITE_INDEX_PATH", self.site),
            patch(
                "scripts.auto_cheat_push.github_contribution_count",
                side_effect=[0, ValueError("HTTP 502")],
            ),
            patch("builtins.print"),
        ):
            self.assertEqual(main(self.NOW), 1)

        self.assertEqual(len(self.history()), 2)
        output = (self.repo / "output.txt").read_text(encoding="utf-8")
        self.assertIn("should_commit=true", output)

    def test_real_work_yesterday_is_not_backfilled(self) -> None:
        self.seed("2026-12-13T12:00:00+00:00")
        self.run_main([3, 0])

        self.assertEqual(len(self.history()), 2)
        self.assertNotIn("2026-12-15", self.history()[0])


if __name__ == "__main__":
    unittest.main()
