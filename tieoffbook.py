#!/usr/bin/env python3
"""TieOffBook — a local climbing log.

Three records in one crash-safe JSON store:
  * knot entries      routes climbed, the knot tied at the tie-in, and whether
                      that tie-in was verified,
  * anchor runs       one fixed five-item anchor/tie-in checklist per route,
  * partner ascents   who climbed what with you, when, and on what style.

Standard library only. Data lives in ~/.tieoffbook/ (override with TIEOFFBOOK_HOME).
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

VERSION = "1.0.0"
TOOL = "tieoffbook"
STORE_VERSION = 1

# Closed vocabularies — the single source for both validation and the error text
# that lists the allowed values, so the two can never drift apart.
KNOT_TYPES: tuple[str, ...] = (
    "figure-eight-follow-through",
    "clove-hitch",
    "munter-hitch",
    "alpine-butterfly",
    "double-fishermans",
    "water-knot",
)
ANCHOR_ITEMS: tuple[str, ...] = (
    "harness-double-back",
    "rope-through-belay-device",
    "knot-tied-and-dressed",
    "partner-check",
    "helmet-and-weather-scan",
)
ASCENT_STYLES: tuple[str, ...] = ("lead", "top-rope", "follow")

SESSION_HOURS = 12
PBKDF2_ITERATIONS = 120_000
MIN_PASSPHRASE_LEN = 8
SALT_BYTES = 16

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_INPUT = 2
EXIT_STORE = 3
EXIT_AUTH = 4

GRADE_PATTERN = re.compile(r"^(?:V(?:[0-9]|1[0-9])[+-]?|5\.[0-9]{1,2}[abc]?[+-]?)$")

HINT_KNOTS_EMPTY = (
    "No knot entries yet — add one with: "
    f'{TOOL} knots add --route "<route>" --grade 5.9 --knot clove-hitch'
)
HINT_ANCHORS_IDLE = (
    "No anchor run in progress — start one with: "
    f'{TOOL} anchors start --route "<route>"'
)
HINT_PARTNERS_EMPTY = (
    "No ascents logged yet — add one with: "
    f'{TOOL} partners add --partner "<name>" --route "<route>" '
    "--date YYYY-MM-DD --style lead"
)
LOGIN_COMMAND = f"{TOOL} auth login"


# Errors ---------------------------------------------------------------------


class TieOffError(Exception):
    """An error with a user-facing message and its own process exit code."""

    exit_code = EXIT_INPUT


class InputError(TieOffError):
    """Invalid user input (bad flag value, unknown item, empty field)."""

    exit_code = EXIT_INPUT


class StoreError(TieOffError):
    """The local store is unreadable, corrupt or not writable."""

    exit_code = EXIT_STORE


class AuthRequired(TieOffError):
    """No valid session — the data commands refuse to run."""

    exit_code = EXIT_AUTH


class PassphraseMismatch(TieOffError):
    """Wrong passphrase: one non-enumerating line, exit code 1."""

    exit_code = EXIT_MISMATCH


# Time helpers ---------------------------------------------------------------


def now_local() -> dt.datetime:
    """Current local time as a timezone-aware datetime."""

    return dt.datetime.now().astimezone()


def now_iso() -> str:
    return now_local().isoformat(timespec="seconds")


def parse_iso(value: Any) -> dt.datetime | None:
    """Parse a stored ISO-8601 timestamp; naive values are read as local time."""

    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone() if parsed.tzinfo is None else parsed


def human_stamp(value: Any) -> str:
    parsed = parse_iso(value)
    return parsed.strftime("%Y-%m-%d %H:%M") if parsed else "unknown time"


# Store: one atomic JSON document --------------------------------------------


def data_dir() -> Path:
    """Directory holding the store and the session marker."""

    override = os.environ.get("TIEOFFBOOK_HOME", "").strip()
    return Path(override).expanduser() if override else Path.home() / ".tieoffbook"


def store_path() -> Path:
    return data_dir() / "store.json"


def session_path() -> Path:
    return data_dir() / "session.json"


def new_store() -> dict[str, Any]:
    return {
        "version": STORE_VERSION,
        "created_at": now_iso(),
        "account": None,
        "knots": [],
        "anchor_runs": [],
        "ascents": [],
        "counters": {"knot_id": 0, "anchor_id": 0, "ascent_id": 0, "ascent_seq": 0},
    }


def _store_shape_error(path: Path, detail: str) -> StoreError:
    return StoreError(f"{path}: {detail} — back it up and delete it to start fresh")


def _highest_existing(data: dict[str, Any], counter_key: str) -> int:
    """Rebuild a missing counter from the rows already in the store."""

    field = "seq" if counter_key == "ascent_seq" else "id"
    collection: Sequence[Any] = (
        data.get("knots", [])
        if counter_key == "knot_id"
        else data.get("anchor_runs", [])
        if counter_key == "anchor_id"
        else data.get("ascents", [])
    )
    numbers = [
        row.get(field)
        for row in collection
        if isinstance(row, dict) and isinstance(row.get(field), int)
    ]
    return max(numbers, default=0)


def load_store() -> dict[str, Any]:
    """Read the store. Missing means "empty"; anything corrupt is a store error."""

    path = store_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return new_store()
    except OSError as exc:
        raise StoreError(
            f"{path}: cannot read the store ({exc.strerror or exc}) — "
            f"check the permissions on {path.parent}"
        ) from exc

    if not raw.strip():
        raise _store_shape_error(path, "store is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _store_shape_error(path, "store is not valid JSON") from exc
    if not isinstance(data, dict):
        raise _store_shape_error(path, "store is not a TieOffBook store")
    if data.get("version") != STORE_VERSION:
        raise _store_shape_error(
            path,
            f"store version {data.get('version')!r} is not the supported version "
            f"{STORE_VERSION}",
        )

    # A hand-edited file may miss a collection; an empty one is honest.
    data.setdefault("account", None)
    for key in ("knots", "anchor_runs", "ascents"):
        if not isinstance(data.get(key), list):
            raise _store_shape_error(path, f'store field "{key}" is not a list')
    counters = data.get("counters")
    if not isinstance(counters, dict):
        counters = {}
        data["counters"] = counters
    for key in ("knot_id", "anchor_id", "ascent_id", "ascent_seq"):
        if not isinstance(counters.get(key), int):
            counters[key] = _highest_existing(data, key)
    return data


def atomic_write_json(path: Path, payload: Any) -> None:
    """Write JSON through a temp file plus os.replace so Ctrl-C cannot corrupt it."""

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StoreError(
            f"{path.parent}: cannot create the data directory ({exc.strerror or exc})"
        ) from exc

    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    temp_path: Path | None = None
    try:
        handle_fd, temp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=f".{path.stem}-", suffix=".tmp"
        )
        temp_path = Path(temp_name)
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
        temp_path = None
    except OSError as exc:
        raise StoreError(
            f"{path}: could not write the store ({exc.strerror or exc})"
        ) from exc
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except OSError as exc:
                # Cleanup must never mask the write error the caller is about to see.
                print(
                    f"warning: could not remove the temporary file {temp_path} "
                    f"({exc.strerror or exc})",
                    file=sys.stderr,
                )

    if os.name == "posix":
        try:
            os.chmod(path, 0o600)
        except OSError as exc:
            print(
                f"warning: could not restrict permissions on {path} "
                f"({exc.strerror or exc})",
                file=sys.stderr,
            )


def save_store(data: dict[str, Any]) -> None:
    atomic_write_json(store_path(), data)


# Passphrase gate ------------------------------------------------------------


def hash_passphrase(passphrase: str, salt: bytes, iterations: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, iterations).hex()


def read_secret(prompt: str) -> str:
    """Read one secret line: hidden on a TTY, plain when stdin is piped."""

    if sys.stdin.isatty():
        return getpass.getpass(prompt)

    # Piped input: echo the prompt ourselves so a transcript reads in order, then
    # close the line so whatever prints next starts on its own row.
    sys.stderr.write(prompt)
    sys.stderr.flush()
    line = sys.stdin.readline()
    sys.stderr.write("\n")
    sys.stderr.flush()
    if not line:
        raise InputError(
            "No passphrase arrived on standard input — nothing was saved. "
            "Run this from a terminal, or pipe the passphrase in."
        )
    return line.rstrip("\r\n")


def write_session(expires_at: dt.datetime) -> dict[str, Any]:
    session = {
        "token": secrets.token_hex(16),
        "created_at": now_iso(),
        "expires_at": expires_at.isoformat(timespec="seconds"),
    }
    atomic_write_json(session_path(), session)
    return session


def read_session() -> dict[str, Any] | None:
    path = session_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StoreError(
            f"{path}: cannot read the session marker ({exc.strerror or exc})"
        ) from exc
    try:
        session = json.loads(raw)
    except json.JSONDecodeError:
        # A damaged session marker only means "logged out": fail closed rather than
        # grant access because the file cannot be parsed.
        return None
    return session if isinstance(session, dict) else None


def require_session() -> dict[str, Any]:
    """The single guard every data command passes through."""

    session = read_session()
    if session is None:
        raise AuthRequired(f"Not logged in — run: {LOGIN_COMMAND}")
    expires_at = parse_iso(session.get("expires_at"))
    if expires_at is None:
        raise AuthRequired(f"Session marker is unreadable — run: {LOGIN_COMMAND}")
    if expires_at <= now_local():
        raise AuthRequired(f"Session expired — run: {LOGIN_COMMAND}")
    return session


# Output helpers -------------------------------------------------------------

ANSI_RESET = "\x1b[0m"
ANSI_ACCENT = "\x1b[38;2;34;143;97m"  # #228f61, the committed accent
ANSI_DIM = "\x1b[2m"
_use_color = False


def configure_color(requested_off: bool) -> None:
    global _use_color
    _use_color = (
        sys.stdout.isatty()
        and not requested_off
        and not os.environ.get("NO_COLOR")
        and os.environ.get("TERM", "") != "dumb"
    )


def paint(text: str, code: str) -> str:
    return f"{code}{text}{ANSI_RESET}" if _use_color and code else text


def state_label(checked: bool) -> str:
    return paint("CHECKED", ANSI_ACCENT) if checked else paint("UNCHECKED", ANSI_DIM)


def render_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Pad every column to its widest cell so the output stays pipe-readable."""

    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = [
        "  ".join(header.ljust(widths[index]) for index, header in enumerate(headers)).rstrip(),
        "  ".join("─" * width for width in widths),
    ]
    lines.extend(
        "  ".join(str(cell).ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        for row in rows
    )
    return lines


def emit(lines: Sequence[str]) -> None:
    for line in lines:
        print(line)


def emit_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


# Validation helpers ---------------------------------------------------------


def require_text(value: str | None, field: str) -> str:
    text = (value or "").strip()
    if not text:
        raise InputError(f"{field} must not be empty")
    return text


def require_knot(value: str) -> str:
    knot = (value or "").strip()
    if knot not in KNOT_TYPES:
        raise InputError(f"Unknown knot '{knot}'. Allowed: {', '.join(KNOT_TYPES)}")
    return knot


def require_grade(value: str) -> str:
    grade = (value or "").strip()
    if not GRADE_PATTERN.match(grade):
        raise InputError(
            f"Unknown grade '{grade}'. Expected a V-scale grade (V0–V16) "
            "or a Yosemite decimal grade such as 5.9 or 5.10a"
        )
    return grade


def require_style(value: str) -> str:
    style = (value or "").strip().lower()
    if style not in ASCENT_STYLES:
        raise InputError(f"Unknown style '{value}'. Allowed: {', '.join(ASCENT_STYLES)}")
    return style


DATE_EXPECTATION = "Expected YYYY-MM-DD, a real calendar date such as 2024-06-01"


def require_date(value: str | None) -> str:
    if value is None or not str(value).strip():
        return now_local().date().isoformat()
    text = str(value).strip()
    if len(text) != 10:
        raise InputError(f"Invalid date '{text}'. {DATE_EXPECTATION}")
    try:
        parsed = dt.date.fromisoformat(text)
    except ValueError as exc:
        raise InputError(f"Invalid date '{text}'. {DATE_EXPECTATION}") from exc
    return parsed.isoformat()


def require_anchor_item(value: str) -> str:
    item = (value or "").strip()
    if item not in ANCHOR_ITEMS:
        raise InputError(
            f"Unknown checklist item '{item}'. Valid items: {', '.join(ANCHOR_ITEMS)}"
        )
    return item


def next_counter(data: dict[str, Any], key: str) -> int:
    counters = data["counters"]
    counters[key] = int(counters.get(key, 0)) + 1
    return counters[key]


# auth -----------------------------------------------------------------------


def cmd_auth_init(_: argparse.Namespace) -> int:
    store = load_store()
    if store.get("account"):
        raise InputError(
            f"A passphrase is already set — {TOOL} keeps one local account. "
            f"To start over, back up and delete {store_path()}"
        )

    first = read_secret(f"Set a passphrase (at least {MIN_PASSPHRASE_LEN} characters): ")
    if len(first) < MIN_PASSPHRASE_LEN:
        raise InputError(
            f"Passphrase must be at least {MIN_PASSPHRASE_LEN} characters — "
            "nothing was saved."
        )
    second = read_secret("Repeat the passphrase: ")
    if first != second:
        raise InputError("Passphrases did not match — nothing was saved.")

    salt = secrets.token_bytes(SALT_BYTES)
    store["account"] = {
        "salt_hex": salt.hex(),
        "hash_hex": hash_passphrase(first, salt, PBKDF2_ITERATIONS),
        "iterations": PBKDF2_ITERATIONS,
        "created_at": now_iso(),
    }
    save_store(store)
    print(
        "Passphrase set — stored as a salted PBKDF2-HMAC-SHA256 hash "
        f"({PBKDF2_ITERATIONS} iterations) in {store_path()}"
    )
    print(f"Next: {LOGIN_COMMAND}")
    return EXIT_OK


def cmd_auth_login(_: argparse.Namespace) -> int:
    store = load_store()
    account = store.get("account")
    if not isinstance(account, dict) or not account.get("hash_hex"):
        raise AuthRequired(f"No passphrase set — run: {TOOL} auth init")

    passphrase = read_secret("Passphrase: ")
    try:
        salt = bytes.fromhex(str(account.get("salt_hex", "")))
        iterations = int(account.get("iterations", PBKDF2_ITERATIONS))
    except (TypeError, ValueError) as exc:
        raise StoreError(
            f"{store_path()}: the stored account is damaged — back it up and delete it "
            "to start fresh"
        ) from exc

    if not hmac.compare_digest(
        hash_passphrase(passphrase, salt, iterations), str(account.get("hash_hex", ""))
    ):
        raise PassphraseMismatch("Passphrase did not match.")

    expires_at = now_local() + dt.timedelta(hours=SESSION_HOURS)
    write_session(expires_at)
    print(f"Logged in until {expires_at.strftime('%Y-%m-%d %H:%M')}")
    return EXIT_OK


def cmd_auth_status(_: argparse.Namespace) -> int:
    session = read_session()
    if session is None:
        print(f"Not logged in — run: {LOGIN_COMMAND}")
        return EXIT_AUTH
    expires_at = parse_iso(session.get("expires_at"))
    if expires_at is None or expires_at <= now_local():
        print(f"Session expired — run: {LOGIN_COMMAND}")
        return EXIT_AUTH
    print(f"Logged in until {expires_at.strftime('%Y-%m-%d %H:%M')}")
    return EXIT_OK


def cmd_auth_logout(_: argparse.Namespace) -> int:
    path = session_path()
    try:
        path.unlink()
    except FileNotFoundError:
        print("No session to clear — you are already logged out.")
        return EXIT_OK
    except OSError as exc:
        raise StoreError(
            f"{path}: could not clear the session marker ({exc.strerror or exc})"
        ) from exc
    print("Logged out — the session marker was deleted.")
    return EXIT_OK


# knots ----------------------------------------------------------------------


def cmd_knots_add(args: argparse.Namespace) -> int:
    require_session()
    route = require_text(args.route, "route")
    grade = require_grade(args.grade)
    knot = require_knot(args.knot)

    store = load_store()
    entry = {
        "id": next_counter(store, "knot_id"),
        "route": route,
        "grade": grade,
        "knot": knot,
        "tie_in_checked": bool(args.checked),
        "tie_in_checked_at": now_iso() if args.checked else None,
        "created_at": now_iso(),
    }
    store["knots"].append(entry)
    save_store(store)
    print(
        f"Entry {entry['id']} logged: {route} {grade} on a {knot} "
        f"({state_label(entry['tie_in_checked'])})"
    )
    if not entry["tie_in_checked"]:
        print(f"Run: {TOOL} knots check {entry['id']}")
    return EXIT_OK


def cmd_knots_list(args: argparse.Namespace) -> int:
    require_session()
    store = load_store()
    entries = sorted(
        (row for row in store["knots"] if isinstance(row, dict)),
        key=lambda row: row.get("id", 0),
    )
    unchecked = [entry for entry in entries if not entry.get("tie_in_checked")]

    if args.json:
        emit_json(
            {
                "entries": [
                    {
                        "id": entry.get("id"),
                        "route": entry.get("route"),
                        "grade": entry.get("grade"),
                        "knot": entry.get("knot"),
                        "tie_in_checked": bool(entry.get("tie_in_checked")),
                        "created_at": entry.get("created_at"),
                    }
                    for entry in entries
                ],
                "unchecked": [entry.get("id") for entry in unchecked],
            }
        )
        return EXIT_OK

    if not entries:
        print(HINT_KNOTS_EMPTY)
        return EXIT_OK

    rows = [
        [
            str(entry.get("id", "")),
            str(entry.get("route", "")),
            str(entry.get("grade", "")),
            str(entry.get("knot", "")),
            state_label(bool(entry.get("tie_in_checked"))),
        ]
        for entry in entries
    ]
    emit(render_table(["ID", "ROUTE", "GRADE", "KNOT", "STATE"], rows))
    print()
    if unchecked:
        print(f"Run: {TOOL} knots check {unchecked[0].get('id')}")
    else:
        print("All tie-ins are checked.")
    return EXIT_OK


def cmd_knots_check(args: argparse.Namespace) -> int:
    require_session()
    store = load_store()
    for entry in store["knots"]:
        if isinstance(entry, dict) and entry.get("id") == args.id:
            entry["tie_in_checked"] = True
            entry["tie_in_checked_at"] = entry.get("tie_in_checked_at") or now_iso()
            save_store(store)
            print(f"Entry {args.id} is now {state_label(True)}")
            return EXIT_OK
    raise InputError(
        f"No knot entry with id {args.id} — run: {TOOL} knots list to see the ids"
    )


# anchors --------------------------------------------------------------------


def open_run(store: dict[str, Any]) -> dict[str, Any] | None:
    for run in store["anchor_runs"]:
        if isinstance(run, dict) and not run.get("completed_at"):
            return run
    return None


def run_items(run: dict[str, Any]) -> dict[str, Any]:
    items = run.get("items")
    return items if isinstance(items, dict) else {}


def is_checked(run: dict[str, Any], name: str) -> bool:
    slot = run_items(run).get(name)
    return bool(isinstance(slot, dict) and slot.get("checked"))


def run_remaining(run: dict[str, Any]) -> int:
    return sum(1 for name in ANCHOR_ITEMS if not is_checked(run, name))


def cmd_anchors_start(args: argparse.Namespace) -> int:
    require_session()
    route = require_text(args.route, "route")
    store = load_store()
    running = open_run(store)
    if running is not None:
        raise InputError(
            f"An anchor run for '{running.get('route', 'unknown route')}' is already in "
            f"progress — finish it with: {TOOL} anchors complete"
        )

    store["anchor_runs"].append(
        {
            "id": next_counter(store, "anchor_id"),
            "route": route,
            "started_at": now_iso(),
            "completed_at": None,
            "items": {name: {"checked": False, "checked_at": None} for name in ANCHOR_ITEMS},
        }
    )
    save_store(store)
    print(f"Anchor run started for {route} — {len(ANCHOR_ITEMS)} items to check.")
    print(f"First: {TOOL} anchors tick {ANCHOR_ITEMS[0]}")
    return EXIT_OK


def cmd_anchors_tick(args: argparse.Namespace) -> int:
    require_session()
    store = load_store()
    run = open_run(store)
    if run is None:
        raise InputError(HINT_ANCHORS_IDLE)

    item = require_anchor_item(args.item)
    slot = run_items(run).setdefault(item, {"checked": False, "checked_at": None})
    already = bool(slot.get("checked"))
    if not already:
        slot["checked"] = True
        slot["checked_at"] = now_iso()
        save_store(store)
    remaining = run_remaining(run)
    print(f"{'Already checked' if already else 'Checked'} {item} — remaining: {remaining}")
    if remaining == 0:
        print(f"All five items are checked. Close the run: {TOOL} anchors complete")
    return EXIT_OK


def cmd_anchors_show(args: argparse.Namespace) -> int:
    require_session()
    store = load_store()
    run = open_run(store)

    if args.json:
        if run is None:
            emit_json({"run": None})
            return EXIT_OK
        emit_json(
            {
                "run": {
                    "id": run.get("id"),
                    "route": run.get("route"),
                    "started_at": run.get("started_at"),
                    "items": [
                        {
                            "item": name,
                            "checked": is_checked(run, name),
                            "checked_at": (run_items(run).get(name) or {}).get("checked_at"),
                        }
                        for name in ANCHOR_ITEMS
                    ],
                    "remaining": run_remaining(run),
                }
            }
        )
        return EXIT_OK

    if run is None:
        print(HINT_ANCHORS_IDLE)
        return EXIT_OK

    remaining = run_remaining(run)
    print(
        f"Anchor run — {run.get('route', 'unknown route')} "
        f"(started {human_stamp(run.get('started_at'))})"
    )
    width = max(len(name) for name in ANCHOR_ITEMS)
    for name in ANCHOR_ITEMS:
        slot = run_items(run).get(name)
        if isinstance(slot, dict) and slot.get("checked"):
            line = (
                f"{paint('[x]', ANSI_ACCENT)} {name.ljust(width)}  "
                f"ticked {human_stamp(slot.get('checked_at'))}"
            )
        else:
            line = f"[ ] {name.ljust(width)}"
        print(line.rstrip())
    print(f"remaining: {remaining}")
    print()
    if remaining:
        next_item = next(name for name in ANCHOR_ITEMS if not is_checked(run, name))
        print(f"Tick one: {TOOL} anchors tick {next_item}")
        print(f"Finish:   {TOOL} anchors complete")
    else:
        print(f"Finish: {TOOL} anchors complete")
    return EXIT_OK


def cmd_anchors_complete(_: argparse.Namespace) -> int:
    require_session()
    store = load_store()
    run = open_run(store)
    if run is None:
        raise InputError(HINT_ANCHORS_IDLE)

    remaining = run_remaining(run)
    run["completed_at"] = now_iso()
    save_store(store)
    checked = len(ANCHOR_ITEMS) - remaining
    print(
        f"Anchor run for {run.get('route', 'unknown route')} closed — "
        f"{checked} of {len(ANCHOR_ITEMS)} items checked."
    )
    if remaining:
        print("Items left unchecked were not confirmed before the run was closed.")
    print(f'Start the next one: {TOOL} anchors start --route "<route>"')
    return EXIT_OK


# partners -------------------------------------------------------------------


def cmd_partners_add(args: argparse.Namespace) -> int:
    require_session()
    partner = require_text(args.partner, "partner")
    route = require_text(args.route, "route")
    date = require_date(args.date)
    style = require_style(args.style)

    store = load_store()
    store["ascents"].append(
        {
            "id": next_counter(store, "ascent_id"),
            "seq": next_counter(store, "ascent_seq"),
            "partner": partner,
            "route": route,
            "date": date,
            "style": style,
            "created_at": now_iso(),
        }
    )
    save_store(store)
    print(f"Ascent logged: {date}  {partner}  {route}  {style}")
    print(f'See it: {TOOL} partners list --partner "{partner}"')
    return EXIT_OK


def sorted_ascents(ascents: Sequence[Any]) -> list[dict[str, Any]]:
    """Newest first by (date, seq), so same-day entries keep insertion order."""

    return sorted(
        (row for row in ascents if isinstance(row, dict)),
        key=lambda row: (str(row.get("date", "")), int(row.get("seq", 0))),
        reverse=True,
    )


def cmd_partners_list(args: argparse.Namespace) -> int:
    require_session()
    store = load_store()
    every = sorted_ascents(store["ascents"])
    partner_filter = (args.partner or "").strip()
    selected = (
        [
            row
            for row in every
            if str(row.get("partner", "")).lower() == partner_filter.lower()
        ]
        if partner_filter
        else every
    )

    if args.json:
        emit_json(
            {
                "partner_filter": partner_filter or None,
                "total": len(every),
                "ascents": [
                    {
                        "date": row.get("date"),
                        "partner": row.get("partner"),
                        "route": row.get("route"),
                        "style": row.get("style"),
                    }
                    for row in selected
                ],
            }
        )
        return EXIT_OK

    if not every:
        print(HINT_PARTNERS_EMPTY)
        return EXIT_OK
    if not selected:
        print(
            f"No ascents with {partner_filter} — clear the filter with: "
            f"{TOOL} partners list"
        )
        return EXIT_OK

    if partner_filter:
        print(
            f"Ascents with {partner_filter} — {len(selected)} of {len(every)} logged, "
            "newest first"
        )
    else:
        print(f"Ascents — {len(selected)} logged, newest first")
    emit(
        render_table(
            ["DATE", "PARTNER", "ROUTE", "STYLE"],
            [
                [
                    str(row.get("date", "")),
                    str(row.get("partner", "")),
                    str(row.get("route", "")),
                    str(row.get("style", "")),
                ]
                for row in selected
            ],
        )
    )
    return EXIT_OK


# Argument parser ------------------------------------------------------------

EPILOG = """\
examples:
  tieoffbook.py auth init                      set the local passphrase
  tieoffbook.py auth login                     unlock the store for 12 hours
  tieoffbook.py auth status                    is the session still good?
  tieoffbook.py auth logout                    delete the session marker
  tieoffbook.py knots add --route "Sunset Arete" --grade 5.9 --knot clove-hitch
  tieoffbook.py knots list                     every entry, with the check hint
  tieoffbook.py knots check 1                  mark entry 1's tie-in as checked
  tieoffbook.py anchors start --route "North Ridge"
  tieoffbook.py anchors tick knot-tied-and-dressed
  tieoffbook.py anchors show                   the five items and what is left
  tieoffbook.py anchors complete               close the run
  tieoffbook.py partners add --partner Ana --route "Sunset Arete" --style lead
  tieoffbook.py partners list --partner ana    newest-first, one partner

Data lives in ~/.tieoffbook/ (override the directory with TIEOFFBOOK_HOME).
Exit codes: 0 ok, 1 passphrase mismatch, 2 invalid input, 3 store problem,
4 not logged in.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tieoffbook.py",
        description="TieOffBook — a local climbing log: the knot you tied on each route, "
        "an anchor setup checklist, and your partner ascent history.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"TieOffBook {VERSION}")
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="disable ANSI colour (also honours NO_COLOR and non-TTY output)",
    )
    groups = parser.add_subparsers(dest="group", metavar="<group>", required=True)

    def add_group(name: str, summary: str) -> Any:
        return groups.add_parser(name, help=summary, description=summary).add_subparsers(
            dest="command", metavar="<command>", required=True
        )

    auth = add_group("auth", "set the local passphrase and open a 12-hour session")
    auth.add_parser(
        "init",
        help=f"set the passphrase (at least {MIN_PASSPHRASE_LEN} characters, entered twice)",
        description="Set the passphrase — stored as salt + PBKDF2-HMAC-SHA256 hash only.",
    )
    auth.add_parser(
        "login",
        help=f"verify the passphrase and open a {SESSION_HOURS}-hour session",
        description="Verify the passphrase and write the local session marker.",
    )
    auth.add_parser("status", help="report whether the current session is still valid")
    auth.add_parser("logout", help="delete the session marker and lock the store")

    knots = add_group("knots", "log routes and the knot tied at the tie-in")
    knots_add = knots.add_parser(
        "add",
        help="log a route with the knot used at the tie-in",
        description="Log one route. The entry gets the next sequential id.",
    )
    knots_add.add_argument(
        "--route", required=True, metavar="ROUTE", help='route name, e.g. "Sunset Arete"'
    )
    knots_add.add_argument(
        "--grade",
        required=True,
        metavar="GRADE",
        help="V-scale (V0–V16) or Yosemite decimal grade, e.g. 5.9 or 5.10a",
    )
    knots_add.add_argument(
        "--knot", required=True, metavar="KNOT", help=f"tie-in knot, one of: {', '.join(KNOT_TYPES)}"
    )
    knots_add.add_argument(
        "--checked",
        action="store_true",
        help="record the tie-in as already verified (default: unchecked)",
    )
    knots_list = knots.add_parser(
        "list",
        help="list every entry, id first, with the check hint",
        description="Column-aligned table of every knot entry plus the next check command.",
    )
    knots_list.add_argument(
        "--json", action="store_true", help="emit stable JSON instead of a table"
    )
    knots_check = knots.add_parser(
        "check",
        help="mark the entry with this id as tie-in checked",
        description="Mark one entry's tie-in as verified and echo the new state.",
    )
    knots_check.add_argument("id", type=int, metavar="ID", help="entry id from 'knots list'")

    anchors = add_group("anchors", "work through the fixed five-item anchor checklist")
    anchors_start = anchors.add_parser(
        "start",
        help="start a run for a route with all five items unchecked",
        description="Start the checklist for the route you are about to climb.",
    )
    anchors_start.add_argument(
        "--route", required=True, metavar="ROUTE", help="route being climbed"
    )
    anchors_tick = anchors.add_parser(
        "tick",
        help="tick one checklist item",
        description=f"Tick one item. Valid items: {', '.join(ANCHOR_ITEMS)}",
    )
    anchors_tick.add_argument(
        "item", metavar="ITEM", help=f"one of: {', '.join(ANCHOR_ITEMS)}"
    )
    anchors_show = anchors.add_parser(
        "show",
        help="show the current run as [x]/[ ] with what is left",
        description="The five fixed items in constant order, tick times, remaining count.",
    )
    anchors_show.add_argument(
        "--json", action="store_true", help="emit stable JSON instead of text"
    )
    anchors.add_parser(
        "complete",
        help="close the run so a new one can start",
        description="Close the current run; it stays in the store as history.",
    )

    partners = add_group("partners", "record and read your partner ascent history")
    partners_add = partners.add_parser(
        "add",
        help="append one ascent",
        description="Append one ascent. --date defaults to today.",
    )
    partners_add.add_argument("--partner", required=True, metavar="NAME", help="partner name")
    partners_add.add_argument("--route", required=True, metavar="ROUTE", help="route climbed")
    partners_add.add_argument(
        "--date",
        default=None,
        metavar="YYYY-MM-DD",
        help="climb date as a real calendar date (default: today)",
    )
    partners_add.add_argument(
        "--style",
        required=True,
        metavar="STYLE",
        help=f"ascent style, one of: {', '.join(ASCENT_STYLES)}",
    )
    partners_list = partners.add_parser(
        "list",
        help="list ascents newest-first, optionally for one partner",
        description="Newest first by date; --partner matches case-insensitively.",
    )
    partners_list.add_argument(
        "--partner",
        default=None,
        metavar="NAME",
        help="only this partner's ascents (case-insensitive)",
    )
    partners_list.add_argument(
        "--json", action="store_true", help="emit stable JSON instead of a table"
    )

    return parser


HANDLERS = {
    ("auth", "init"): cmd_auth_init,
    ("auth", "login"): cmd_auth_login,
    ("auth", "status"): cmd_auth_status,
    ("auth", "logout"): cmd_auth_logout,
    ("knots", "add"): cmd_knots_add,
    ("knots", "list"): cmd_knots_list,
    ("knots", "check"): cmd_knots_check,
    ("anchors", "start"): cmd_anchors_start,
    ("anchors", "tick"): cmd_anchors_tick,
    ("anchors", "show"): cmd_anchors_show,
    ("anchors", "complete"): cmd_anchors_complete,
    ("partners", "add"): cmd_partners_add,
    ("partners", "list"): cmd_partners_list,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_color(getattr(args, "no_color", False))
    handler = HANDLERS.get((args.group, args.command))
    if handler is None:  # pragma: no cover - argparse's required subparsers prevent this
        parser.error(f"unknown command {args.group} {args.command}")
        return EXIT_INPUT
    try:
        return handler(args)
    except TieOffError as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code
    except BrokenPipeError:
        return EXIT_OK


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrupted — nothing was half-written.", file=sys.stderr)
        sys.exit(130)
