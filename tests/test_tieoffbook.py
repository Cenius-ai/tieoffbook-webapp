"""End-to-end tests for TieOffBook.

Standard library only: `python3 -m unittest discover -s tests -v` runs them, and
pytest collects the same TestCases without any extra dependency.

Every test drives the real CLI in a subprocess against a throwaway
TIEOFFBOOK_HOME, so the store, the session marker and the exit codes are all
exercised exactly as a user would hit them.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tieoffbook.py"
README = ROOT / "README.md"

PASSPHRASE = "crimp-and-flag"
KNOTS_EMPTY = (
    "No knot entries yet — add one with: tieoffbook knots add "
    '--route "<route>" --grade 5.9 --knot clove-hitch'
)
ANCHORS_EMPTY = (
    "No anchor run in progress — start one with: tieoffbook anchors start "
    '--route "<route>"'
)
PARTNERS_EMPTY = (
    "No ascents logged yet — add one with: tieoffbook partners add "
    '--partner "<name>" --route "<route>" --date YYYY-MM-DD --style lead'
)


class CliTestCase(unittest.TestCase):
    """Boots every test with a private data directory and no account."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.home = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    # -- helpers ---------------------------------------------------------- #

    def run_cli(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["TIEOFFBOOK_HOME"] = str(self.home)
        env["NO_COLOR"] = "1"
        env.pop("PYTHONPATH", None)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            input=stdin,
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
            check=False,
        )

    def combined(self, proc: subprocess.CompletedProcess) -> str:
        return proc.stdout + proc.stderr

    def last_line(self, text: str) -> str:
        lines = [line for line in text.strip().splitlines() if line.strip()]
        return lines[-1] if lines else ""

    def init_passphrase(self, passphrase: str = PASSPHRASE) -> subprocess.CompletedProcess:
        return self.run_cli("auth", "init", stdin=f"{passphrase}\n{passphrase}\n")

    def login(self, passphrase: str = PASSPHRASE) -> subprocess.CompletedProcess:
        return self.run_cli("auth", "login", stdin=f"{passphrase}\n")

    def start_session(self) -> None:
        init = self.init_passphrase()
        self.assertEqual(init.returncode, 0, self.combined(init))
        login = self.login()
        self.assertEqual(login.returncode, 0, self.combined(login))

    def store(self) -> dict:
        return json.loads((self.home / "store.json").read_text(encoding="utf-8"))

    # -- auth ------------------------------------------------------------- #

    def test_data_command_requires_login(self) -> None:
        proc = self.run_cli("knots", "list")
        self.assertEqual(proc.returncode, 4)
        self.assertIn("Not logged in — run: tieoffbook auth login", self.combined(proc))

    def test_auth_init_stores_only_a_salted_hash(self) -> None:
        proc = self.init_passphrase()
        self.assertEqual(proc.returncode, 0, self.combined(proc))
        account = self.store()["account"]
        self.assertEqual(account["iterations"], 120000)
        self.assertEqual(len(account["salt_hex"]), 32)
        self.assertEqual(len(account["hash_hex"]), 64)
        raw = (self.home / "store.json").read_text(encoding="utf-8")
        self.assertNotIn(PASSPHRASE, raw)

    def test_auth_init_rejects_short_and_mismatched_passphrases(self) -> None:
        short = self.run_cli("auth", "init", stdin="short\nshort\n")
        self.assertEqual(short.returncode, 2)
        self.assertIn("at least 8 characters", self.combined(short))
        self.assertFalse((self.home / "store.json").exists())

        mismatch = self.run_cli("auth", "init", stdin="long-enough-one\nlong-enough-two\n")
        self.assertEqual(mismatch.returncode, 2)
        self.assertIn("did not match", self.combined(mismatch))

    def test_auth_init_refuses_a_second_account(self) -> None:
        self.init_passphrase()
        again = self.init_passphrase("another-passphrase")
        self.assertEqual(again.returncode, 2)
        self.assertIn("already set", self.combined(again))

    def test_auth_login_writes_a_twelve_hour_session(self) -> None:
        self.init_passphrase()
        before = dt.datetime.now().astimezone()
        proc = self.login()
        self.assertEqual(proc.returncode, 0, self.combined(proc))
        self.assertIn("Logged in until", proc.stdout)
        session = json.loads((self.home / "session.json").read_text(encoding="utf-8"))
        expires = dt.datetime.fromisoformat(session["expires_at"])
        hours = (expires - before).total_seconds() / 3600
        self.assertGreaterEqual(hours, 11.9)
        self.assertLessEqual(hours, 12.1)

    def test_auth_login_wrong_passphrase_is_one_plain_line(self) -> None:
        self.init_passphrase()
        proc = self.login("not-the-passphrase")
        self.assertEqual(proc.returncode, 1)
        # One non-enumerating line: nothing about which part failed, no stack trace.
        self.assertEqual(self.last_line(proc.stderr), "Passphrase did not match.")
        self.assertNotIn("Traceback", proc.stderr)
        self.assertFalse((self.home / "session.json").exists())

    def test_auth_login_without_an_account_points_at_init(self) -> None:
        proc = self.login()
        self.assertEqual(proc.returncode, 4)
        self.assertIn("No passphrase set — run: tieoffbook auth init", self.combined(proc))

    def test_logout_locks_the_store_again(self) -> None:
        self.start_session()
        self.assertEqual(self.run_cli("auth", "logout").returncode, 0)
        proc = self.run_cli("partners", "list")
        self.assertEqual(proc.returncode, 4)
        self.assertIn("Not logged in", self.combined(proc))

    def test_expired_session_is_refused(self) -> None:
        self.start_session()
        expired = {
            "token": "deadbeef",
            "created_at": "2024-01-01T06:00:00+00:00",
            "expires_at": "2024-01-01T18:00:00+00:00",
        }
        (self.home / "session.json").write_text(json.dumps(expired), encoding="utf-8")
        proc = self.run_cli("knots", "list")
        self.assertEqual(proc.returncode, 4)
        self.assertIn("Session expired — run: tieoffbook auth login", self.combined(proc))

    # -- knots ------------------------------------------------------------ #

    def test_knots_add_list_and_check(self) -> None:
        self.start_session()
        add = self.run_cli(
            "knots", "add", "--route", "Sunset Arete", "--grade", "5.9",
            "--knot", "clove-hitch",
        )
        self.assertEqual(add.returncode, 0, self.combined(add))

        listed = self.run_cli("knots", "list")
        self.assertEqual(listed.returncode, 0)
        rows = [line for line in listed.stdout.splitlines() if line.startswith("1  ")]
        self.assertEqual(len(rows), 1, listed.stdout)
        self.assertIn("Sunset Arete", rows[0])
        self.assertIn("5.9", rows[0])
        self.assertIn("clove-hitch", rows[0])
        self.assertIn("UNCHECKED", rows[0])
        self.assertEqual(listed.stdout.splitlines()[-1], "Run: tieoffbook knots check 1")

        check = self.run_cli("knots", "check", "1")
        self.assertEqual(check.returncode, 0)
        self.assertEqual(check.stdout.strip(), "Entry 1 is now CHECKED")
        self.assertTrue(self.store()["knots"][0]["tie_in_checked"])

        relisted = self.run_cli("knots", "list")
        self.assertIn("CHECKED", relisted.stdout)
        self.assertEqual(relisted.stdout.splitlines()[-1], "All tie-ins are checked.")

    def test_knots_add_check_does_not_uncheck_on_repeat(self) -> None:
        self.start_session()
        self.run_cli(
            "knots", "add", "--route", "Morning Glory", "--grade", "5.10a",
            "--knot", "water-knot",
        )
        self.run_cli("knots", "check", "1")
        second = self.run_cli("knots", "check", "1")
        self.assertEqual(second.returncode, 0)
        self.assertIn("Entry 1 is now CHECKED", second.stdout)
        self.assertTrue(self.store()["knots"][0]["tie_in_checked"])

    def test_knots_add_checked_flag_persists(self) -> None:
        self.start_session()
        proc = self.run_cli(
            "knots", "add", "--route", "Sunset Arete", "--grade", "5.9",
            "--knot", "clove-hitch", "--checked",
        )
        self.assertEqual(proc.returncode, 0, self.combined(proc))
        self.assertTrue(self.store()["knots"][0]["tie_in_checked"])
        listed = self.run_cli("knots", "list")
        self.assertIn("CHECKED", listed.stdout)
        self.assertNotIn("UNCHECKED", listed.stdout)

    def test_unknown_knot_is_rejected_with_the_allowlist(self) -> None:
        self.start_session()
        proc = self.run_cli(
            "knots", "add", "--route", "X", "--grade", "5.9", "--knot", "harpoon-hitch"
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(
            proc.stderr.strip(),
            "Unknown knot 'harpoon-hitch'. Allowed: figure-eight-follow-through, "
            "clove-hitch, munter-hitch, alpine-butterfly, double-fishermans, water-knot",
        )
        self.assertEqual(self.store()["knots"], [])

    def test_empty_route_is_rejected(self) -> None:
        self.start_session()
        proc = self.run_cli(
            "knots", "add", "--route", "", "--grade", "5.9", "--knot", "clove-hitch"
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("route must not be empty", proc.stderr)
        self.assertEqual(self.store()["knots"], [])

    def test_invalid_grade_is_rejected(self) -> None:
        self.start_session()
        proc = self.run_cli(
            "knots", "add", "--route", "X", "--grade", "5.9x", "--knot", "clove-hitch"
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Unknown grade '5.9x'", proc.stderr)
        self.assertEqual(self.store()["knots"], [])

    def test_v_scale_grade_and_accented_route_round_trip(self) -> None:
        self.start_session()
        proc = self.run_cli(
            "knots", "add", "--route", "Arête", "--grade", "V4", "--knot", "water-knot"
        )
        self.assertEqual(proc.returncode, 0, self.combined(proc))
        listed = self.run_cli("knots", "list")
        self.assertIn("Arête", listed.stdout)

    def test_knots_check_unknown_id(self) -> None:
        self.start_session()
        proc = self.run_cli("knots", "check", "99")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("No knot entry with id 99", proc.stderr)

    def test_knots_empty_state(self) -> None:
        self.start_session()
        proc = self.run_cli("knots", "list")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), KNOTS_EMPTY)

    # -- anchors ---------------------------------------------------------- #

    def test_anchor_run_lifecycle(self) -> None:
        self.start_session()
        start = self.run_cli("anchors", "start", "--route", "North Ridge")
        self.assertEqual(start.returncode, 0, self.combined(start))

        shown = self.run_cli("anchors", "show")
        self.assertEqual(shown.returncode, 0)
        self.assertIn("North Ridge", shown.stdout)
        self.assertEqual(shown.stdout.count("[ ]"), 5)
        self.assertIn("remaining: 5", shown.stdout)

        tick = self.run_cli("anchors", "tick", "knot-tied-and-dressed")
        self.assertEqual(tick.returncode, 0, self.combined(tick))
        after = self.run_cli("anchors", "show")
        self.assertEqual(after.stdout.count("[x]"), 1)
        self.assertIn("[x] knot-tied-and-dressed", after.stdout)
        self.assertRegex(after.stdout, r"ticked \d{4}-\d{2}-\d{2} \d{2}:\d{2}")
        self.assertIn("remaining: 4", after.stdout)

        done = self.run_cli("anchors", "complete")
        self.assertEqual(done.returncode, 0, self.combined(done))
        self.assertIn("1 of 5 items checked", done.stdout)

        restart = self.run_cli("anchors", "start", "--route", "East Slab")
        self.assertEqual(restart.returncode, 0, self.combined(restart))
        fresh = self.run_cli("anchors", "show")
        self.assertIn("East Slab", fresh.stdout)
        self.assertEqual(fresh.stdout.count("[ ]"), 5)

    def test_unknown_anchor_item_leaves_the_run_untouched(self) -> None:
        self.start_session()
        self.run_cli("anchors", "start", "--route", "North Ridge")
        self.run_cli("anchors", "tick", "knot-tied-and-dressed")
        before = (self.home / "store.json").read_text(encoding="utf-8")
        proc = self.run_cli("anchors", "tick", "rope-through-belay-device-2")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(
            proc.stderr.strip(),
            "Unknown checklist item 'rope-through-belay-device-2'. Valid items: "
            "harness-double-back, rope-through-belay-device, knot-tied-and-dressed, "
            "partner-check, helmet-and-weather-scan",
        )
        self.assertEqual((self.home / "store.json").read_text(encoding="utf-8"), before)
        shown = self.run_cli("anchors", "show")
        self.assertIn("remaining: 4", shown.stdout)

    def test_second_anchor_run_is_refused_while_one_is_open(self) -> None:
        self.start_session()
        self.run_cli("anchors", "start", "--route", "North Ridge")
        proc = self.run_cli("anchors", "start", "--route", "East Slab")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("already in progress", proc.stderr)

    def test_anchors_empty_state_and_tick_without_run(self) -> None:
        self.start_session()
        shown = self.run_cli("anchors", "show")
        self.assertEqual(shown.returncode, 0)
        self.assertEqual(shown.stdout.strip(), ANCHORS_EMPTY)

        tick = self.run_cli("anchors", "tick", "partner-check")
        self.assertEqual(tick.returncode, 2)
        self.assertIn(ANCHORS_EMPTY, tick.stderr)

        complete = self.run_cli("anchors", "complete")
        self.assertEqual(complete.returncode, 2)
        self.assertIn(ANCHORS_EMPTY, complete.stderr)

    def test_tick_marks_all_five_and_reports_zero_left(self) -> None:
        self.start_session()
        self.run_cli("anchors", "start", "--route", "North Ridge")
        for item in (
            "harness-double-back",
            "rope-through-belay-device",
            "knot-tied-and-dressed",
            "partner-check",
            "helmet-and-weather-scan",
        ):
            proc = self.run_cli("anchors", "tick", item)
            self.assertEqual(proc.returncode, 0, self.combined(proc))
        shown = self.run_cli("anchors", "show")
        self.assertIn("remaining: 0", shown.stdout)

    # -- partners --------------------------------------------------------- #

    def test_partner_ascent_log_and_filter(self) -> None:
        self.start_session()
        ascents = [
            ("Ana", "Sunset Arete", "2024-06-01", "lead"),
            ("Ben", "East Slab", "2024-05-01", "top-rope"),
            ("Ben", "North Ridge", "2024-07-01", "follow"),
        ]
        for partner, route, date, style in ascents:
            proc = self.run_cli(
                "partners", "add", "--partner", partner, "--route", route,
                "--date", date, "--style", style,
            )
            self.assertEqual(proc.returncode, 0, self.combined(proc))

        listed = self.run_cli("partners", "list")
        self.assertEqual(listed.returncode, 0)
        dates = re.findall(r"^(\d{4}-\d{2}-\d{2})", listed.stdout, flags=re.MULTILINE)
        self.assertEqual(dates, ["2024-07-01", "2024-06-01", "2024-05-01"])
        self.assertIn("Ana", listed.stdout)
        self.assertIn("Ben", listed.stdout)

        filtered = self.run_cli("partners", "list", "--partner", "ana")
        self.assertEqual(filtered.returncode, 0)
        self.assertIn("Ascents with ana", filtered.stdout)
        self.assertIn("Sunset Arete", filtered.stdout)
        self.assertNotIn("Ben", filtered.stdout)
        self.assertNotIn("East Slab", filtered.stdout)

    def test_partner_filter_with_no_match_is_not_the_empty_state(self) -> None:
        self.start_session()
        self.run_cli(
            "partners", "add", "--partner", "Ana", "--route", "Sunset Arete",
            "--date", "2024-06-01", "--style", "lead",
        )
        proc = self.run_cli("partners", "list", "--partner", "Nobody")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("No ascents with Nobody", proc.stdout)
        self.assertNotIn("No ascents logged yet", proc.stdout)

    def test_partner_date_defaults_to_today(self) -> None:
        self.start_session()
        proc = self.run_cli(
            "partners", "add", "--partner", "Ben", "--route", "East Slab",
            "--style", "top-rope",
        )
        self.assertEqual(proc.returncode, 0, self.combined(proc))
        today = dt.date.today().isoformat()
        self.assertEqual(self.store()["ascents"][0]["date"], today)
        self.assertIn(today, self.run_cli("partners", "list").stdout)

    def test_impossible_date_and_unknown_style_are_rejected(self) -> None:
        self.start_session()
        bad_date = self.run_cli(
            "partners", "add", "--partner", "Ana", "--route", "X",
            "--date", "2024-13-40", "--style", "lead",
        )
        self.assertEqual(bad_date.returncode, 2)
        self.assertIn("2024-13-40", bad_date.stderr)
        self.assertIn("YYYY-MM-DD", bad_date.stderr)

        bad_style = self.run_cli(
            "partners", "add", "--partner", "Ana", "--route", "X", "--style", "solo"
        )
        self.assertEqual(bad_style.returncode, 2)
        self.assertIn("Unknown style 'solo'. Allowed: lead, top-rope, follow", bad_style.stderr)
        self.assertEqual(self.store()["ascents"], [])
        self.assertIn(PARTNERS_EMPTY, self.run_cli("partners", "list").stdout)

    def test_partners_empty_state(self) -> None:
        self.start_session()
        proc = self.run_cli("partners", "list")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), PARTNERS_EMPTY)

    # -- store ------------------------------------------------------------ #

    def test_corrupt_store_is_one_actionable_line(self) -> None:
        self.start_session()
        path = self.home / "store.json"
        path.write_text("{ this is not json", encoding="utf-8")
        proc = self.run_cli("knots", "list")
        self.assertEqual(proc.returncode, 3)
        message = proc.stderr.strip()
        self.assertIn(str(path), message)
        self.assertIn(
            "store is not valid JSON — back it up and delete it to start fresh", message
        )
        self.assertNotIn("Traceback", proc.stderr)

    def test_store_write_is_atomic_and_leaves_no_temp_files(self) -> None:
        self.start_session()
        self.run_cli(
            "knots", "add", "--route", "Sunset Arete", "--grade", "5.9",
            "--knot", "clove-hitch",
        )
        leftovers = [p.name for p in self.home.iterdir() if p.suffix == ".tmp"]
        self.assertEqual(leftovers, [])
        self.assertEqual(self.store()["knots"][0]["route"], "Sunset Arete")

    def test_missing_counters_are_rebuilt_from_existing_rows(self) -> None:
        self.start_session()
        self.run_cli(
            "knots", "add", "--route", "Sunset Arete", "--grade", "5.9",
            "--knot", "clove-hitch",
        )
        data = self.store()
        data["counters"] = {}
        (self.home / "store.json").write_text(json.dumps(data), encoding="utf-8")
        self.run_cli(
            "knots", "add", "--route", "Morning Glory", "--grade", "5.10a",
            "--knot", "water-knot",
        )
        ids = [entry["id"] for entry in self.store()["knots"]]
        self.assertEqual(ids, [1, 2])

    # -- help surface ----------------------------------------------------- #

    def test_every_group_and_command_has_help(self) -> None:
        groups = {
            "auth": ["init", "login", "status", "logout"],
            "knots": ["add", "list", "check"],
            "anchors": ["start", "tick", "show", "complete"],
            "partners": ["add", "list"],
        }
        self.assertEqual(self.run_cli("--help").returncode, 0)
        for group, commands in groups.items():
            group_help = self.run_cli(group, "--help")
            self.assertEqual(group_help.returncode, 0)
            for command in commands:
                command_help = self.run_cli(group, command, "--help")
                self.assertEqual(command_help.returncode, 0, f"{group} {command}")
                self.assertIn(f"usage: tieoffbook.py {group} {command}", command_help.stdout)

    def test_readme_commands_all_exist_in_help(self) -> None:
        """T6: every documented command and flag is real, per --help."""

        text = README.read_text(encoding="utf-8")
        pattern = re.compile(r"tieoffbook\.py\s+([a-z]+)(?:\s+([a-z]+))?([^\n`|]*)")
        checked = 0
        for match in pattern.finditer(text):
            group = match.group(1)
            command = match.group(2)
            if command is None:
                continue
            help_proc = self.run_cli(group, command, "--help")
            self.assertEqual(
                help_proc.returncode,
                0,
                f"README documents {group} {command} but it is not a command",
            )
            for flag in re.findall(r"--[a-z][a-z-]*", match.group(3) or ""):
                self.assertIn(flag, help_proc.stdout, f"{group} {command} does not take {flag}")
            checked += 1
        self.assertGreater(checked, 8, "README should document the full command surface")


if __name__ == "__main__":
    unittest.main(verbosity=2)
