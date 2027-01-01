---
name: fretflow-orientation
description: 'How to read this repo without reading files whole. Load it BEFORE opening code, not after a wasted read: skeleton first (`python scripts/outline.py <path>`), then a line window around the symbol instead of the file; rg recipes; layout traps (re-export packages, locales, dist/, alembic); codemode rules for sweeping dozens of files at once. Trigger on: any read of a file longer than ~200 lines, "where does X live", who calls or consumes a symbol, auditing 20+ files, an unfamiliar subdirectory. Not needed if the file is already open, or if you only need docs/*.md. One short page, cheap to load.'
---

# FretFlow: navigate by skeleton, not by reading files

Repo rules, package boundaries and the docs map live in `AGENTS.md`; this page is
only the reading procedure. A fact you learn belongs in `docs/`, never here.

## Stop signals

If you catch yourself in the left column, do the right column instead:

| You are about to | Do this instead |
|---|---|
| `read` a 500-line file to find where something lives | `python scripts/outline.py <path>` → line number → `read(path, offset=line-10, limit=60)` |
| `read` a module end to end "to understand it" | outline it, then read only the functions you will actually touch |
| `rg` a generic word (`track`, `player`) across the whole repo | narrow it to a subdirectory, or outline that subdirectory first |
| open 30 files one by one by hand | one `codemode` script that returns a summary (see below) |
| trust a grep hit as "who calls this" | outline the module, find its public surface, then grep for that name |

## Order

1. Role of the file — from "Точки входа" in `AGENTS.md` and the docs table there.
2. Skeleton, not body: `python scripts/outline.py <path>` prints classes,
   functions, methods, FastAPI decorators and line numbers. `-g REGEX` keeps only
   symbols whose line matches, `-q` drops the trailing counters.
3. Body in a window: the outline line number is the address, so
   `read(path, offset=line-10, limit=60)` instead of the whole file.
4. A file is read whole only if it is short or you genuinely need all of it.

## Cheatsheet

```bash
python scripts/outline.py backend/app                 # skeleton of a subtree
python scripts/outline.py backend/app/api -g router   # only endpoints
python scripts/outline.py frontend/src -g player      # symbols by name
python scripts/outline.py backend/app/core/config.py  # one file
rg -n "^(async )?def |^class " backend/app/services   # skeleton without outline
rg -n "^#{1,3} " docs/api.md                          # table of contents of a doc
rg -l "function_name" backend/tests frontend/tests    # where it is tested
rg -n "usePlayerStore" frontend/src                   # consumers of a symbol
git log --oneline -5 -- backend/app/services/tracks.py  # history instead of reading
```

`rg` answers "who calls this" imprecisely — docstrings, tests and logs match too.
So: skeleton and module boundary first, pointed matches second.

## codemode

`codemode` is enabled in this setup. A script in the sandbox reads files through
`tools.read`/`tools.bash`, and only what it returns enters the context — that is
the tool for swallowing dozens of files (locale audits, dead-component sweeps,
mass comparisons), not for "where does this live": there `outline.py` is faster.

Rules that paid off in this repo:

- aggregate: return a summary (`text(...)`, `return`), never `console.log(r.output)`
  — dumping raw output buys nothing;
- one pass instead of a series: several near-identical grep loops cost more than
  one loop that filters internally;
- nested `bash`/`read` calls never reach the context, so a loop over 50 files
  inside the script is free — read whole files there, hand out the digest;
- JS, not Python: in template strings `\d`, quotes and `${}` get escaped twice —
  use `String.raw` where you can.

## Layout traps

- `backend/app/api/tracks/`, `backend/app/services/midi_score/`,
  `backend/app/services/imports/` — packages that re-export in `__init__.py`: the
  implementation is in the sibling modules, read those.
- UI strings live only in `frontend/src/locales/ru.json` and `en.json` (both are
  edited together): look for wording, labels and `title`/`aria-label` there, not
  in `.vue` files.
- `backend/app/static/`, `frontend/dist/`, any `dist/` or `generated/` — build
  artifacts; edit the source. `data/` is runtime state (DB, MIDI).
- DB schema lives only in `backend/alembic/versions/`; every schema change is its
  own revision.
- `apps/*` — sibling packages: reading is fine, changing needs the user's
  permission (`AGENTS.md`).
- Protocol (routes, codes, fields) — `docs/api.md` and `docs/contracts.md`, never a
  retelling from another document.

## Cost

The full `backend/app` skeleton is ~630 lines for 84 files and 545 symbols;
`frontend/src` is ~430 for 54 files and 378 symbols — still not free. Start from a
subdirectory and `-g`, and rarely take the whole-repo `python scripts/outline.py`
with no arguments.
