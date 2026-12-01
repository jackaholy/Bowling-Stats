# Bowling Stats

A local web app that turns photos of bowling scoreboards into a searchable history of your games, with stats.

Point it at your scoreboard photos. Claude reads your row from each one, and the app works out every frame score and checks it against the totals printed on the board. Any game that doesn't match is set aside for you to review. What's left is a game history you can trust: average, high and low scores, a trend line, strike and spare rates, and more.

This project solves a real-world problem: keeping track of the games I've bowled over several years, on different scoring systems, at different alleys, with different people.

---

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Quick start (Docker)](#quick-start-docker)
- [Local development](#local-development)
- [Using the app](#using-the-app)
- [Entering rolls](#entering-rolls)
- [Game statuses and kinds](#game-statuses-and-kinds)
- [How stats are calculated](#how-stats-are-calculated)
- [Command-line scripts](#command-line-scripts)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [API](#api)
- [Testing and code quality](#testing-and-code-quality)
- [Privacy](#privacy)
- [Troubleshooting](#troubleshooting)

---

## Features

- **Photo import.** Upload JPEG, PNG or HEIC photos in the browser, or import a whole folder with a script. Each new photo costs about $0.05 in API usage. Photos you've already imported are recognized and skipped for free.
- **Finds your row by name.** Each photo is matched against your list of names (for example "Jack", "JH", "Jack 2"). It ignores case and spaces but is otherwise exact, so a friend's game is never logged as yours. For a name a friend might also use, you can require that you confirm each match.
- **Checks every game.** The app computes all ten running totals from the rolls and compares them with the totals printed on the board. A game counts only if every one matches.
- **Review queue.** A game that doesn't match, a roll that couldn't be read, or a photo with no date goes to Review. There you can see the photo next to an editable scoreboard, fix it, pick the right row, or skip it.
- **Score-only games.** When some rolls can't be read but the final score can, keep just the score. It counts towards your average, high, low and trend, never towards strike or spare stats.
- **Hand entry.** Add a game by typing every roll, or just the final score. Mark fouls (`F`) and splits (`S`) as you type.
- **Stats and trend.** Average, high, low, games played, strike %, spare conversion and open-frame %, plus a rolling 10-game average you can click through.
- **Browse and filter.** Sort all your games by date, score, strikes, spares or open frames, and filter by status or date range.
- **Trash.** Deleted games go to a trash, where you can restore them. They're deleted for good after 30 days.
- **Runs locally.** It's a single-user app with no login. Your photos and database stay on your machine.

## How it works

The guiding rule is **Claude reads, code computes.**

```
photo ──► photos.py ──► extraction.py ──► board.py ──────────► games.py ─► database
          HEIC→JPEG,     one Claude API    normalize marks,     duplicates,
          rotate,        call: transcribe  find your row by     dates, status
          resize,        every row's       name, recompute
          strip EXIF     marks as printed  scores and compare
                                           with the board
```

1. **Prepare the photo** (`photos.py`). HEIC is converted to JPEG, the EXIF rotation is applied, and the image is resized to at most 2000 px on its long edge. All EXIF data is stripped, so GPS never leaves your machine. The capture date and time are read from the EXIF before it's stripped.
2. **Read the board** (`extraction.py`). One API request per photo. Claude returns structured JSON with every row's name, each ball's mark exactly as printed, whether it's circled, and the printed running totals. Claude never computes a score. The raw response is stored with the game.
3. **Normalize and verify** (`board.py`, `scoring.py`). Marks are normalized (`0`, `G` and `·` become `-`; `F` becomes `-` plus a foul flag; a circled digit becomes the digit plus a split flag). The app finds your row, then recomputes the running totals and compares them with the board. An unreadable mark is stored as unknown, never guessed.
4. **Store and decide** (`games.py`). The app also checks for a missing date and for a possible duplicate (same date, same rolls). If anything fails the checks, the game goes to **Needs review**; otherwise it's **Verified**.
5. **Stats** (`stats.py`). Scores and stats are always computed from the stored rolls, never stored themselves.

## Quick start (Docker)

You'll need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and an [Anthropic API key](https://console.anthropic.com/).

```bash
git clone <this repo> bowling-stats-app
cd bowling-stats-app

cp .env.example .env          # then edit .env and set ANTHROPIC_API_KEY=...
docker compose up --build -d
```

Open **http://127.0.0.1:8080**.

- The `backend` container runs the database migrations when it starts, then serves the API. Your database and photos live in `./data` on your machine, which is mounted into the container.
- The `web` container is nginx. It serves the built frontend and forwards `/api` and `/docs` to the backend.
- The app listens on `127.0.0.1` only, because it has no login.

Useful commands (run them from the repo root):

```bash
docker compose logs -f backend                                   # follow the API logs
docker compose exec backend python scripts/import_photos.py ...  # run a script inside the container
docker compose up --build -d                                     # rebuild after pulling changes
docker compose down                                              # stop
```

## Local development

You'll need Python 3.12 and Node 20 or later. The frontend uses Vite 6, because Vite 7 needs a newer Node than 20.18.

**Backend** (FastAPI, SQLite, SQLModel):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head                      # creates data/bowling.db
.venv/bin/uvicorn app.main:app --reload   # http://127.0.0.1:8000, docs at /docs
```

**Frontend** (React 19, TypeScript, Vite, Recharts):

```bash
cd frontend
npm install
npm run dev                               # http://127.0.0.1:5173
```

The Vite dev server forwards `/api` to the backend on port 8000, so start the backend first.

**After changing `backend/app/models.py`**, generate a migration and read it before committing:

```bash
cd backend && alembic revision --autogenerate -m "describe the change"
```

## Using the app

| Page | What it's for |
| --- | --- |
| **Home** | Opens by default. Shows what needs review, your headline numbers, recent games and shortcuts. Click "Bowling Stats" in the nav to come back. |
| **Review** | The queue of games that need attention. Fix a game and the next one opens. |
| **Stats** | Headline stats, the trend chart and a table of every counted game. Click a point or a row to open that game. |
| **All games** | Every game, with sorting, a status filter and a date range. |
| **Add game** | Enter a game by hand (full or score only). Skipped photos are listed here too, so you can rescue them. |
| **Upload** | Import photos from the browser, one API call at a time. |
| **Your names** | The names your rows are matched by. Mark a name as "confirm" if a friend might use it too. |
| **Trash** | Restore deleted games or delete them for good. |

Every game opens in the same editor (also at `#game/<id>`). It shows:

- the photo, next to an editable scoreboard
- the board's printed totals, with any mismatch highlighted
- **Rows on the board**: click **This is me** on your row, and optionally tick **Remember a new name as one of mine**
- **Read photo again**: retry the API call for a game that failed to read
- **Keep score only** and **Switch to a full game**
- **Skip this game** ("not my game") and **Move to trash**

A typical first run:

1. Add your names on **Your names**.
2. Import your photos, either on **Upload** or with [the import script](#import-photos).
3. Work through **Review**. Most games verify on their own; the rest usually need one roll fixed or a date entered.
4. Look at **Stats**.

## Entering rolls

Type into the scoreboard boxes. Each key fills a box and moves to the next. The circled **?** above the grid lists these keys.

| Key | Meaning |
| --- | --- |
| `X` | Strike |
| `/` | Spare |
| `-` or `0` | Miss (gutter) |
| `1`–`9` | Pins knocked down |
| `F` | Foul. Scores as a miss and shows as **F**. |
| `S` | Split. Circles the ball, before or after you type its pins. Press `S` again to remove it. |
| Delete | Clear the box |

- **Splits.** A split is a ball thrown at a full rack that knocks down 1 to 8 pins. A full rack means a frame's first ball, or in frame 10 a ball thrown after a strike or a spare. If you circle a box and then type pins that can't be a split (9, X or a miss), the circle is removed and a note explains why.
- **Scores ignore fouls and splits.** They're recorded for your history and for future split stats.
- **Blank boxes.** In a photo game, a highlighted blank box is a roll that couldn't be read. Fill it in if you know it. Scores are only ever computed on the server, so after editing, the scores grey out until you save.

## Game statuses and kinds

**Statuses**

| Status | Meaning | Counts in stats? |
| --- | --- | --- |
| Verified | Every printed running total and the final total match the rolls. | Yes |
| Manual | Entered by hand (no photo). | Yes |
| Needs review | Something didn't check out: a mismatch, an unreadable roll, no date, no matching name, a possible duplicate, or a "confirm" name match. | No |
| Pending | The photo hasn't been read yet, for example after an API error. | No |
| Skipped | Not your game, or your name matched more than one row. | No |

Editing a game re-checks it. A game only becomes Verified again by passing the checks.

**Kinds**

- **Full game.** Every roll is stored, so you get every stat.
- **Score only.** Just the final score. It counts towards games played, average, high, low and the trend line (drawn as a hollow dot). It never counts towards strike, spare or open-frame stats, so a missing stat is never treated as zero. A photo game made score-only keeps its rolls, so it can switch back.

## How stats are calculated

Only **Verified** and **Manual** games count, and games in the trash are left out.

- **Average, high, low, games played** come from full and score-only games.
- **Strike %** = strikes ÷ balls thrown at a full rack, including frame-10 fill balls. These come from full games only.
- **Spare conversion** = spares ÷ spare chances. A spare chance is a ball at a full rack that left pins and was followed by another ball. So in frame 10, `X 8 1` is a chance, but the last ball of `9 / 7` isn't.
- **Open %** = frames with no strike and no spare ÷ all frames.
- **Trend line** is a rolling average of the last 10 games. It starts at game 1, so early points average the games so far.
- **Order** is by the game's date (which you can edit), then capture time on the same day, then game ID.

## Command-line scripts

Both scripts are run from `backend/`. Inside Docker, use `docker compose exec backend python scripts/...`.

### Import photos

Imports a folder of photos in bulk. This is faster than the Upload page for hundreds of photos. It calls the API (about $0.05 per new photo) and asks before spending anything.

```bash
.venv/bin/python scripts/import_photos.py [FOLDER] --alias "Jack" --alias "JH"
```

- `FOLDER` defaults to `data/inbox`.
- Photos that were already imported are skipped for free, and games left pending by an earlier API error are retried.

| Option | Effect |
| --- | --- |
| `--alias NAME` | Add a name your rows are matched by (repeatable). |
| `--confirm NAME` | Add a name a friend might also use; its matches go to review (repeatable). |
| `--rematch-only` | Don't call the API. Re-match unmatched games against your current names, using the stored readings. Free. |
| `--limit N` | Import at most N new photos. |
| `--workers N` | Photos read at the same time (default 4). |
| `--yes` | Don't ask before calling the API. |

### Check extraction accuracy

Runs extraction on the hand-verified fixture games and reports how accurately they were read. The number that matters most is **verified but wrong**: games that pass every printed-total check but whose rolls differ from the truth.

```bash
.venv/bin/python scripts/eval_extraction.py [--model M] [--photos IMG_1 IMG_2]
.venv/bin/python scripts/eval_extraction.py --rescore ../data/eval/<run>   # free: re-score a saved run
```

## Configuration

Settings are read from `.env` at the repo root (see `.env.example`).

| Variable | Default | Purpose |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | (required) | Used only by the backend. It is never sent to the browser. |
| `BOWLING_MODEL` | `claude-opus-5-5` | The Claude model used to read photos. |
| `BOWLING_DATABASE_URL` | `sqlite:///data/bowling.db` | Database location. The tests use a temporary file. |

## Project structure

```
backend/
  app/
    main.py          FastAPI app entry point
    api.py           every HTTP route
    games.py         rules that need the database: re-checking, duplicates, row picking,
                     score-only, trash
    scoring.py       pure scoring engine: validate notation, running totals, game total
    stats.py         pure stats: per-game counts, summary, trend
    board.py         pure: normalize Claude's reading, match your name, verify, foul/split rules
    extraction.py    the one Claude API call (structured JSON output)
    photos.py        pure: HEIC→JPEG, rotation, resizing, EXIF capture time
    importer.py      ties a photo upload to extraction and the database
    models.py        SQLModel tables: alias, photo, extraction, game
    schemas.py       API request and response models (mirrored in frontend/src/api.ts)
    db.py, config.py database engine (foreign keys on) and settings
  migrations/        Alembic migrations (the only source of the schema)
  scripts/           import_photos.py, eval_extraction.py
  tests/             pytest suite and fixtures/verified_games.json
frontend/
  src/
    App.tsx          hash routing (#stats, #game/12, ...)
    api.ts           typed API client
    frames.ts        roll notation ↔ scoreboard boxes, foul/split helpers
    components/      GameEditor, FrameGrid, TrendChart, StatusChip
    pages/           Home, Review/All games (GameBrowser), Stats, Add game, Upload,
                     Your names, Trash, Game
  nginx.conf         production proxy used by Docker
data/                (gitignored) bowling.db, photos/, inbox/, eval/
docker-compose.yml
```

## API

The backend serves interactive docs at **/docs** (http://127.0.0.1:8080/docs with Docker, or http://127.0.0.1:8000/docs in development).

| Method and path | Purpose |
| --- | --- |
| `POST /api/photos` | Upload and read one photo |
| `GET /api/photos/{id}/image` | The stored JPEG |
| `GET /api/games` | All games in play order (optional status filter) |
| `GET`, `PATCH /api/games/{id}` | Get a game, or edit its rolls, marks, date or printed totals |
| `POST /api/games` | Add a game by hand (full or score only) |
| `POST /api/games/{id}/pick-row`, `skip`, `unskip`, `retry` | Review actions |
| `POST /api/games/{id}/score-only`, `full` | Switch between game kinds |
| `POST /api/games/{id}/trash`, `restore`, `GET /api/trash`, `DELETE /api/games/{id}` | Trash |
| `POST /api/games/rematch` | Re-match unmatched games against your names (free) |
| `GET`, `POST /api/aliases`, `PATCH`, `DELETE /api/aliases/{id}` | Your names |
| `GET /api/stats` | Summary stats and the trend |

## Testing and code quality

```bash
# backend
cd backend
pytest                                  # unit and API tests (no API calls, no cost)
ruff check . && mypy --strict app       # lint and strict type checks

# frontend
cd frontend
npx tsc -b && npm run lint              # strict TypeScript and ESLint
```

- The scoring engine is tested against `backend/tests/fixtures/verified_games.json`: 10 real games, hand-checked against their scoreboards. It must reproduce every printed running total exactly.
- The tests also cover edge cases: a perfect 300, all gutters, all `9 -`, all `5 /`, alternating strikes and spares, every frame-10 pattern, every kind of invalid notation, and unreadable rolls.
- The Claude API is faked in tests. Real-photo accuracy is measured separately with `eval_extraction.py`.

## Privacy

- Everything runs on your machine, and the app is bound to `127.0.0.1`.
- Photos sent to the API are re-encoded JPEGs with **no EXIF**, so no GPS location or camera details leave your machine.
- The API key stays in `.env` on the backend.
- Real scoreboard photos, the database and `.env` are gitignored and must never be committed. Only synthetic or blurred sample images may be committed (in `samples/`).

## Troubleshooting

- **Photos show their alt text ("Scoreboard photo IMG_1234.HEIC") instead of the image.** On macOS, iCloud may have offloaded files in `data/`, and Docker can't read files that are only in iCloud. In Finder, right-click the `data` folder and choose **Keep Downloaded**. You can count offloaded files with `ls -lO data/photos | grep -c dataless`.
- **The first request after `docker compose up` fails.** The web container waits for the backend's health check. Give it a few seconds and reload.
- **A game you know is right is stuck in review.** Open it and read the reasons at the top. Common ones are a printed total that was misread (fix it in the "Board shows" row), a missing date, or a "confirm" name that needs you to pick the row.
- **A photo matched no row.** Click **This is me** on your row in the editor, with **Remember a new name as one of mine** ticked. Then run `import_photos.py --rematch-only` (or `POST /api/games/rematch`) to match other photos with the same name for free.
