# GitHub Cheat Push Streak Tracker

## Overview

This repository contains a static HTML and CSS dashboard and GitHub Actions workflows for a personal, scheduled fallback commit. The dashboard has no JavaScript, application backend, database, or frontend package dependencies.

The workflow labels automated commits with the `cheat[...]` prefix. These commits are not records of actual coding work.

Dashboard: [iging.github.io/github-cheat-push-streak-tracker](https://iging.github.io/github-cheat-push-streak-tracker/)

## Features

- Schedules one check daily at 04:07 UTC (12:07 PM in `Asia/Manila`). The early slot absorbs late starts of almost 20 hours before the UTC date changes.
- Checks your GitHub contribution calendar for activity across your account on the current UTC date. It also checks `main` for today's own auto-cheat commit so a later run cannot duplicate it while GitHub updates the graph.
- Otherwise, increments the latest `cheat[...]` counter, chooses a random reason from a fixed Filipino phrase list, and updates the dashboard status.
- Pushes one commit to `main` and publishes the updated dashboard.
- Supports manual runs through `workflow_dispatch`.

Each counter digit has its own bracket: `84` becomes `[8][4]`, `100` becomes `[1][0][0]`, and `1000` becomes `[1][0][0][0]`.

GitHub timestamps contribution graph activity in UTC. GitHub may delay a scheduled Actions run or drop it during periods of high load, so the schedule is best effort. See [GitHub schedule events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) and [contribution dates](https://docs.github.com/en/account-and-profile/concepts/contributions-on-your-profile).

## Tech Stack

- Python 3.10 or newer for the automation helper and tests. The helper uses only the Python standard library.
- HTML and CSS for the static dashboard.
- GitHub Actions for scheduling, commits, and GitHub Pages deployment.
- GitHub GraphQL API for the account-wide contribution calendar check.
- `unittest` for tests. `pyproject.toml` contains Ruff and Mypy configuration; the Python code has no third-party dependencies.

The repository has no application framework or frontend build step.

## Architecture

The project has no request lifecycle or backend service. The browser loads `site/index.html` and its relative stylesheet, `site/styles.css`. The Python script runs in the daily workflow and changes the marked status block in the HTML file.

### Daily workflow

1. `.github/workflows/daily-cheat-push.yml` runs on its schedule or when manually dispatched.
2. The workflow checks out the full `main` history and refreshes from `origin/main`.
3. `scripts/auto_cheat_push.py` exits early if a scheduled run starts before 04:07 UTC. Otherwise, it checks `main` for an auto-cheat commit from your configured email today, then queries your account-wide GitHub contribution calendar through GraphQL for the current UTC date. If either check finds activity, it exits without changing the dashboard.
4. If neither check finds activity, the script increments the latest counter and selects a Filipino reason. The workflow commits and pushes only `site/index.html`.
5. A dependent job publishes the dashboard when a new commit was created.

Repeated runs are safe because each one refreshes `main` and checks the date again before making a commit. A run that slips past 00:00 UTC is skipped, so it cannot commit for the new date too early.

### Dashboard publishing

`.github/workflows/deploy-pages.yml` publishes the `site/` directory when files under `site/` change on `main`, when the publishing workflow changes, or when manually dispatched. The daily workflow has its own publishing job for status commits.

## Prerequisites

- Git.
- Python 3.10 or newer to run the project tests or local preview server.
- A GitHub repository with Actions and GitHub Pages enabled.

## Installation

Clone the repository. There are no packages to install.

```powershell
git clone https://github.com/iging/github-cheat-push-streak-tracker.git
Set-Location github-cheat-push-streak-tracker
```

## Configuration

Set up the repository before expecting the scheduled workflow to check your account, push, or publish:

1. Under **Settings > Secrets and variables > Actions > Variables**, add `CHEAT_COMMIT_EMAIL`. Use an email connected to your GitHub account or your GitHub-provided `noreply` email.
2. Create a personal access token (classic) with only the `read:user` scope. Add it as the `GH_PROFILE_READ_TOKEN` Actions secret under **Settings > Secrets and variables > Actions > Secrets**. The token is used only to read your contribution calendar. GitHub includes private and internal contributions in this query when the token has `read:user` access.
3. Under **Settings > Pages**, choose **GitHub Actions** as the publishing source.
4. Under **Settings > Actions > General > Workflow permissions**, use the read-only default. The workflow files request `contents: write` only for the commit job; Pages jobs request `pages: write` and `id-token: write`.

The daily helper exits without committing if either configuration value is missing, the GraphQL query fails, or the history has no existing cheat counter. Keep `main` as the repository's default branch so the generated commit can count toward your profile. GitHub may take up to 24 hours to update the contribution calendar, so activity from another repository may not appear in the API immediately. See [GitHub's contribution calendar API](https://docs.github.com/en/graphql/reference/users) and [contribution requirements](https://docs.github.com/en/account-and-profile/reference/profile-contributions-reference#contribution-criteria-for-commits).

## Running the Project

To preview the dashboard locally from the repository root, start Python's static file server:

```powershell
python -m http.server 8000 --directory site
```

Open `http://localhost:8000` in your browser. Stop the server with `Ctrl+C`.

## Usage

To trigger an immediate check, open **Actions > Daily Cheat Push > Run workflow**. A manual run uses the same activity checks but can commit at any hour. It always applies to the current UTC date.

The generated subject follows this format:

```text
cheat[8][5]: pagod sa work
```

The reason list stays in Filipino. This README and the dashboard interface use English.

## Development

- Edit the static page in `site/index.html` and styles in `site/styles.css`.
- Keep the status block markers in the HTML. The Python helper replaces only the content between them.
- Update the counter logic or reason list in `scripts/auto_cheat_push.py`.
- Run the unit tests before changing the automation workflow.

## Testing

Run the standard-library test suite from the repository root:

```powershell
python -B -m unittest discover -s tests -v
```

The tests cover counter formatting and rollover, UTC date conversion, skipping an existing repository commit, dashboard updates, and missing email configuration.

## Deployment

GitHub Pages serves the `site/` directory at [https://iging.github.io/github-cheat-push-streak-tracker/](https://iging.github.io/github-cheat-push-streak-tracker/) after you set the Pages source to **GitHub Actions**. The publishing workflow uses GitHub's Pages artifact and deployment actions.

## Project Structure

```text
.
├── .github/
│   └── workflows/
│       ├── daily-cheat-push.yml
│       └── deploy-pages.yml
├── site/
│   ├── index.html
│   └── styles.css
├── scripts/
│   └── auto_cheat_push.py
├── tests/
│   └── test_auto_cheat_push.py
├── .gitattributes
├── pyproject.toml
├── LICENSE
└── README.md
```

## License

This project uses the [MIT License](LICENSE).
