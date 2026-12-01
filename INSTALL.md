# Install and run TieOffBook

TieOffBook is a single-file Python 3.9+ command-line tool with **no third-party
dependencies**. The steps below are the whole installation.

## Prerequisites (installed by you, never by `install.sh`)

| Requirement | Why | Check |
| --- | --- | --- |
| Python 3.9 or newer | the interpreter that runs `tieoffbook.py` | `python3 --version` |
| `bash` | runs `install.sh` and `demo.sh` (any POSIX shell also works) | `bash --version` |

No database server, no compiler, no system packages, no network access at any point.

## 1. Install

```bash
bash install.sh
```

It verifies the interpreter version, imports the module, renders `--help`, prints the next
steps and **exits**. It installs nothing (there is nothing to install), creates no data and
is safe to re-run. If it exits non-zero, the message names the problem.

`pip install -r requirements.txt` is also a safe no-op if your automation expects a manifest;
`requirements-dev.txt` pins `pytest` if you prefer it over `unittest`.

## 2. Try the demo (optional, recommended)

```bash
bash demo.sh
```

Runs every command against a temporary `TIEOFFBOOK_HOME`, printing real output — including
the rejected inputs — then deletes the temporary store. Your own log is never touched.

## 3. Set your passphrase and log in

```bash
python3 tieoffbook.py auth init      # at least 8 characters, entered twice, never echoed
python3 tieoffbook.py auth login     # opens a 12-hour local session
```

The passphrase is stored only as a per-install random salt plus a PBKDF2-HMAC-SHA256 hash
(120 000 iterations, written into the store). There is no reset flow and no recovery
question: if you forget it, back up and delete `~/.tieoffbook/store.json`.

## 4. Run it

```bash
python3 tieoffbook.py --help
python3 tieoffbook.py knots list
python3 tieoffbook.py anchors show
python3 tieoffbook.py partners list
```

There is no server, no port and no daemon: each invocation reads the JSON store, prints its
result and exits. See `README.md` for the walkthrough and the full command reference.

## 5. Test

```bash
python3 -m unittest discover -s tests -v
```

Standard library only. The suite drives the real CLI in a subprocess against a throwaway
store, so nothing outside its temporary directory is read or written.

## Files created at runtime

| Path | Contents |
| --- | --- |
| `~/.tieoffbook/store.json` | account (salt, hash, iterations), knot entries, anchor runs, ascents. Mode `0600`. |
| `~/.tieoffbook/session.json` | session token and its 12-hour expiry. Mode `0600`. |
| `$TIEOFFBOOK_HOME/store.json`, `$TIEOFFBOOK_HOME/session.json` | the same two files when the override variable is set. |

Both are written atomically (temp file in the same directory, `fsync`, `os.replace`), so an
interrupted command cannot leave a half-written file.

## Uninstall

```bash
rm -rf ~/.tieoffbook     # your log and session go with it
rm tieoffbook.py demo.sh install.sh README.md INSTALL.md
```

There is no registry entry, no service and no global install to remove.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `Not logged in — run: tieoffbook auth login` (exit 4) | No session marker, or it expired after 12 hours. Run `python3 tieoffbook.py auth login`. |
| `No passphrase set — run: tieoffbook auth init` (exit 4) | No account yet in this store. Run `python3 tieoffbook.py auth init`. |
| `Passphrase did not match.` (exit 1) | Wrong passphrase. Nothing was changed; try again. |
| `<path>/store.json: store is not valid JSON — back it up and delete it to start fresh` (exit 3) | The file was edited or truncated outside the tool. Copy it aside, delete it, and the next `auth init` builds a fresh one. |
| `A passphrase is already set` (exit 2) | `auth init` only runs once per store. To start over, back up and delete `store.json`. |
| `An anchor run for '<route>' is already in progress` (exit 2) | Finish the open run with `python3 tieoffbook.py anchors complete` first; only one run is open at a time. |
