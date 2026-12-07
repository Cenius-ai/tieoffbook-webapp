# TieOffBook — complete Full-stack app book command-line tool example app

**TieOffBook** is a free, open-source book command-line tool written in Full-stack app. TieOffBook is a single-file, stdlib-only Python command-line tool for climbers: it keeps a log of which knot was tied and checked for each climb, runs a fixed pre-rappel anchor setup checklist, and records partner asc…. Every TieOffBook file — code, design, seeded demo data — ships in this repository under the Apache-2.0 license. Self-host it, or [remix TieOffBook on cenius.ai](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp) to get a custom build with full rebrand rights.


[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE) ![Stack](https://img.shields.io/badge/Stack-Full--stack%20app-3b82f6) [![Built with cenius.ai](https://img.shields.io/badge/Built%20with-cenius.ai-8b5cf6)](https://cenius.ai)

[![Open in cenius.ai](https://img.shields.io/badge/▶%20Open%20%26%20edit%20in-cenius.ai-8b5cf6?style=for-the-badge)](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp)

> **▶ [Open & edit in cenius.ai](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp)** — one click to an editable workspace: describe changes in plain English, get an instant preview, one-click deploy and host. Modifications made on the platform come with full rebrand & relicense rights.

_Local clone? See [Quick start](#quick-start) below. cenius.ai is the zero-setup path._

## Demo

![TieOffBook demo — book command-line tool built with Full-stack app](.github/media/hero.gif)

📽 **[Demo video on cenius.ai](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp)** — the complete run-through · [MP4](.github/media/demo.mp4)

## Screenshots

<img src=".github/media/shot-1.png" width="32%" alt="TieOffBook command-line tool screenshot 1"/> <img src=".github/media/shot-2.png" width="32%" alt="TieOffBook command-line tool screenshot 2"/>

## Quick start

```bash
./install.sh   # installs dependencies + seeds demo data
```

See [`INSTALL.md`](INSTALL.md) for full setup and usage instructions.

## Features

- Knot log
- Anchor setup checklist
- Partner ascent history

## Architecture

Starting up is just `./install.sh`: it installs what is needed and pre-fills the database so you have data to work with straight away. The Full-stack app codebase (12 files) is self-contained — no external services needed to evaluate it. Top-level layout: `tests/`. For environment-specific setup, see [`INSTALL.md`](INSTALL.md).

## Usage guide

### Overview

This is **TieOffBook** — a command-line tool. This document covers the surface area you can use, with copy-pasteable examples for each entry point. For setup, see `INSTALL.md`.

### Quickstart

```bash
this-tool --help
## or, if installed from source without symlink:
python -m TieOffBook --help
```

### Commands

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

#### Per-command help

```bash
this-tool --help                # top-level help
this-tool add --help    # help for `add`
```

### Worked example

1. Verify the CLI is on your PATH: `which this-tool` (or run via `cargo run --`/`python -m`).
2. Show all subcommands: `this-tool --help`.
3. Try the first detected subcommand:

```bash
this-tool add --help
```

### Reference

#### Entry points

_No explicit entry points declared in this project's manifests._

#### Surface index (auto-extracted)

_Full guide: [`USAGE.md`](USAGE.md)_

## FAQ

### How do I run TieOffBook on my own server?

Pull the repo, run `./install.sh`, and you are up — the script installs packages and pre-seeds the database. [`INSTALL.md`](INSTALL.md) covers any platform-specific tweaks.

### Which framework or language does TieOffBook use?

TieOffBook is a Full-stack app application — and this repository holds the complete, runnable source, not a stripped-down sample. Highlights include knot log.

### How do I make TieOffBook my own brand?

Yes. The MIT license lets you remove the original branding and ship under your own name. For a guided approach, [remix it on cenius.ai](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp): you get a fresh build with full rebrand and relicense rights.

### Can I build a business on TieOffBook?

Yes — Apache-2.0-licensed, so commercial use, modification, and distribution are all permitted. Read the full terms in [LICENSE](LICENSE).

### Is TieOffBook editable without a developer?

The easiest route: [visit the project on cenius.ai](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp), tell the platform what to change, and collect the updated build. No source-editing needed.

## License & rebranding

Released under the [Apache License 2.0](LICENSE) (© 2026 Cenius AI) — free for personal and commercial use. The Cenius name/logo are trademarks (see NOTICE).

**Need a customized version?** [Remix this app on cenius.ai](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp) — modifications made on the platform come with **full rebrand & relicense rights** over your derivative.

## Built with cenius.ai

This entire application — code, design, seeded demo data — was generated on **[cenius.ai](https://cenius.ai)** from a plain-English description.

- 🚀 [Build your own app on cenius.ai](https://cenius.ai)
- 🎛️ [Remix TieOffBook on the marketplace](https://cenius.ai/marketplace/p/tieoffbook?ref=gh&utm_campaign=tieoffbook-webapp) — open it in a workspace, prompt for changes, and ship your own version.

More open-source apps: [the Cenius-ai catalog](https://github.com/Cenius-ai) · [showcase index](https://github.com/Cenius-ai/showcase)
