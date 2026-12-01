# Using TieOffBook

## Overview

This is **TieOffBook** — a command-line tool. This document covers the surface area you can use, with copy-pasteable examples for each entry point. For setup, see `INSTALL.md`.

## Quickstart

```bash
this-tool --help
# or, if installed from source without symlink:
python -m TieOffBook --help
```

## Commands

This CLI exposes **11** subcommands. Each was extracted from the source.

| Command | Source file |
|---------|-------------|
| `this-tool add` | `tieoffbook.py` |
| `this-tool check` | `tieoffbook.py` |
| `this-tool complete` | `tieoffbook.py` |
| `this-tool init` | `tieoffbook.py` |
| `this-tool list` | `tieoffbook.py` |
| `this-tool login` | `tieoffbook.py` |
| `this-tool logout` | `tieoffbook.py` |
| `this-tool show` | `tieoffbook.py` |
| `this-tool start` | `tieoffbook.py` |
| `this-tool status` | `tieoffbook.py` |
| `this-tool tick` | `tieoffbook.py` |

### Per-command help

```bash
this-tool --help                # top-level help
this-tool add --help    # help for `add`
```

## Worked example

1. Verify the CLI is on your PATH: `which this-tool` (or run via `cargo run --`/`python -m`).
2. Show all subcommands: `this-tool --help`.
3. Try the first detected subcommand:

```bash
this-tool add --help
```

## Reference

### Entry points

_No explicit entry points declared in this project's manifests._

### Surface index (auto-extracted)

| Kind | Title | Source file |
|------|-------|-------------|
| command | `add` | `tieoffbook.py` |
| command | `check` | `tieoffbook.py` |
| command | `complete` | `tieoffbook.py` |
| command | `init` | `tieoffbook.py` |
| command | `list` | `tieoffbook.py` |
| command | `login` | `tieoffbook.py` |
| command | `logout` | `tieoffbook.py` |
| command | `show` | `tieoffbook.py` |
| command | `start` | `tieoffbook.py` |
| command | `status` | `tieoffbook.py` |
| command | `tick` | `tieoffbook.py` |

## Next steps

- Read [INSTALL.md](./INSTALL.md) if anything in the Quickstart didn't work.
- Inspect `.env.example` for the full list of environment variables this project understands.
- See [README.md](./README.md) for the architecture diagram + feature list.
