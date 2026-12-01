# Bowling Stats

Web app that imports photos of bowling scoreboards, reads the user's row with the Claude API, lets the user review/fix flagged games, and shows stats (high/low/average, trend, strikes, spares, and more).

## Stack
- Backend: Python 3.12, FastAPI, SQLite (SQLModel), pytest
- Frontend: React + TypeScript (Vite), Recharts for charts
- Photo reading: Claude API via the official `anthropic` Python SDK (backend only)
- Python tooling: `pyproject.toml` + pip + venv at `backend/.venv` (no uv). Lint with `ruff`, type-check with `mypy --strict`.

## Commands (update as the project is scaffolded)
- Backend setup: `cd backend && python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`
- Backend dev: `cd backend && .venv/bin/uvicorn app.main:app --reload` (API under `/api`, interactive docs at http://127.0.0.1:8000/docs)
- Backend tests: `cd backend && pytest`
- Backend lint/types: `cd backend && ruff check . && mypy --strict app`
- Migrate the database: `cd backend && alembic upgrade head` (creates `data/bowling.db`)
- New migration after changing `models.py`: `cd backend && alembic revision --autogenerate -m "..."`, then read it before committing
- Bulk import (calls the API, ~$0.05/new photo; asks first): `cd backend && .venv/bin/python scripts/import_photos.py [FOLDER] --alias NAME ...` (FOLDER defaults to `data/inbox`). Add aliases later and re-match for free with `--rematch-only --alias NAME`
- Extraction accuracy (calls the API, ~$0.05/photo): `cd backend && .venv/bin/python scripts/eval_extraction.py`; re-score a saved run for free with `--rescore ../data/eval/<run>`
- Frontend dev: `cd frontend && npm run dev` (http://127.0.0.1:5173; needs the backend running on :8000)
- Frontend checks: `cd frontend && npx tsc -b && npm run lint`
- Docker (whole app): `docker compose up --build -d`, then http://127.0.0.1:8080 (local only). `backend` runs migrations on start and mounts `./data`; `web` is nginx serving the built frontend and proxying `/api` and `/docs`. Scripts run inside: `docker compose exec backend python scripts/import_photos.py ...`. Stop with `docker compose down`

## Architecture rules (do not break these)
1. **Claude reads, code computes.** The model only transcribes rolls and printed scores from a photo. All frame scores and stats are computed in `backend/app/scoring.py` and `stats.py` from stored rolls.
2. **Every extracted game is verified.** Recompute the 10 running totals from the rolls and compare them to the board's printed running totals (`printed_cumulative`) and the printed final total. Any mismatch -> status `needs_review`. The one exception is a score-only game (see "Game kinds"): it has no rolls to check, so it is verified only when the user confirms its final score. Never made score-only automatically.
3. **Never guess.** An unreadable roll is stored as null plus a flag, not a best guess.
4. **Find the user's row by name.** Exact match against the user's alias list (stored in the DB), case-insensitive and ignoring all spaces ("Jack 1" matches "Jack1"). No fuzzy matching, on purpose: zero matches -> `needs_review` so the user picks the row, and the app offers to save that name as a new alias. Several matches (the user's names on different rows) -> `skipped`, listed so the user can enter that game by hand. Single user, local-only, no login; one global alias list. An alias with `confirm` set (a name a friend might also use, e.g. a real first name) also sends its single match to `needs_review`, so a friend's game is never logged as the user's; picking the row confirms it.
5. **API key stays server-side.** Read `ANTHROPIC_API_KEY` from `.env`. Never expose it to the frontend or commit it.
6. **Photos:** HEIC must be converted to JPEG before calling the API (the API does not accept HEIC). Resize to <= 2000 px on the long edge. One photo per API request. Read the capture date and time from EXIF. Apply EXIF rotation before resizing, and use pillow-heif for HEIC

## Roll notation
`X` strike, `/` spare, `-` miss (0), digits = pins. Frames 1-9 have 1-2 entries; frame 10 has 2-3. A null entry means unreadable.

Normalize other symbols before storing:
- `0`, `G` (gutter), `·` and `.` (some boards show a miss as a dot) -> `-`
- `F` (foul) -> `-` plus a `foul` flag on that roll
- Circled digits (a split) -> the digit, plus `split: true` on that frame's first ball. Scoring ignores the flag; it exists for future split stats.
- Where a mark can go (`board.mark_problem`, mirrored by `markFits` in `frontend/src/frames.ts`): a foul only on a `-`; a split only on a ball at a full rack (a frame's first ball, or in frame 10 one after a strike or spare) that knocked down 1-8 pins. Marks sent with an edit or a hand-entered game must fit (422); editing only the rolls drops marks that no longer fit.
- Typing in the scoreboard grid (`FrameGrid`): `X / - 0-9` as above, `F` enters a foul (shown as F), `S` toggles a split on the ball (circled), before or after its pins are typed: a split waiting on an empty box isn't saved, and pins that can't be a split (9, X, -) remove the circle with a note. The circled `?` above the grid lists every key.

## Scoring engine (`backend/app/scoring.py`)
Pure functions, no I/O. Types: `Roll = str | None`, `Frame = list[Roll]`, `Game = list[Frame]`.
- `to_pins(game)`: notation -> pin counts (`/` = 10 minus the previous ball)
- `validate(game)`: raises `InvalidGameError(frame_index, reason)` on bad notation. The caller catches it and sets the game to `needs_review`. Checks that would need a null roll are skipped.
- `frame_scores(game)`: the 10 running totals as a scoreboard prints them
- `game_total(game)`: the last running total

Invalid notation (raise, don't repair):
- `/` as the first ball of a frame
- two balls in frames 1-9 that add up to 10 or more without `/`
- `X` as the second ball in frames 1-9
- wrong number of frames, or wrong number of entries in a frame
- an unearned fill ball in frame 10, or a missing earned one

Null handling: a frame's running total is null if any roll it needs is null, including bonus rolls borrowed from later frames, and every frame after it is null too. A null frame-10 fill ball makes only frame 10 null. Exception: a null first ball before `/` doesn't block scoring (the spare is 10 either way), but `missing_rolls(game)` still lists it so the app can prompt the user to fill it in.

## Import and review
- One game per photo. Photos may have several players, but only use the game that the user played. Ignore team-total rows (e.g. "9 Team").
- `backend/app/photos.py` turns original bytes into the API-ready JPEG (pure, no I/O). The JPEG has no EXIF, so GPS never leaves the machine. Only EXIF DateTimeOriginal/DateTimeDigitized count as the capture time.
- Photos taken midgame (missing data) go to review.
- Skip exact duplicate photos using a hash, and flag games with the same date and identical rolls.
- No EXIF date -> ask the user. Store the capture time (for ordering) plus an editable date.
- Claude returns JSON that matches a schema; store the raw response with the game.
- `extraction.py` makes the one API call (model `claude-opus-5-5`, override with `BOWLING_MODEL`; effort `medium`; server-side refusal fallback on). Claude reports every row's marks exactly as printed; `board.py` (pure) normalizes them, matches the alias, and verifies.
- A game is `verified` only if every printed running total and the final total match the computed scores.
- Editing a verified game recomputes and re-checks it; Claude's original reading is kept.
- Accuracy script (outside pytest, costs API money) runs extraction on the fixture photos and reports accuracy.
- Set up Alembic migrations before the first real import.
- Frontend calls the backend through a Vite proxy (no CORS).
- `app/api.py` holds every route; rules that need the database live in `app/games.py` so they stay testable. A game becomes `verified` again only through re-checking; a confirm-name match stays in review until the row is picked.

## Database (`backend/app/models.py`)
- Tables: `alias`, `photo`, `extraction` (Claude's raw response, kept until its game is deleted for good), `game` (current rolls in `frames`, foul/split flags in `marks`).
- Store rolls and printed totals only; never store computed scores or stats. The one stored score is a score-only game's `score`, which the user entered or confirmed.
- The schema comes from Alembic migrations only, never `create_all`. SQLite foreign keys are switched on in `db.py`.
- Our own timestamps are aware UTC; EXIF `captured_at` is naive (no time zone).
- `BOWLING_DATABASE_URL` overrides the database location (tests use a temp file).

## Frontend (`frontend/`)
- Vite 6 (Node 20.18 is too old for Vite 7), React 19, TypeScript strict, Recharts 2. Pages: Home (the default; the "Bowling Stats" name links to it), Review, Stats, All games, Add game, Upload, Your names, Trash (hash routes like `#stats`). One game opens at `#game/<id>`, which shows the same `GameEditor` as Review and All games; link to it with `gameHref` from `src/routes.ts`.
- `src/api.ts` mirrors `backend/app/schemas.py`; keep them in sync. The frontend never computes scores: it shows the backend's, and greys them out ("Save to recompute") while rolls are edited.
- Chart colors follow the dataviz reference palette (`src/index.css` tokens, light and dark). Recharts needs real color values, so `useThemeColors` reads the CSS tokens.

## Game statuses
`pending` -> `verified` | `needs_review` | `skipped` | `manual` (entered by hand, no photo)

## Game kinds (`Game.kind`)
- `full`: rolls for every frame; the score and every stat are computed from them.
- `score_only`: just the final score (`Game.score`), entered by hand or confirmed by the user from the board's printed total (the editor's "Keep score only", which also rescues a skipped game). The rolls stay stored so it can switch back (`make_full`); a hand-entered one types its rolls in first. Score-only games can't have rolls edited, pick a row, be read again, or be compared as duplicates.
- In the API, a score-only game's `total` is its score; `scores`, `strikes`, `spares` and `open_frames` are null (missing, never zero).

## Trash (`backend/app/games.py`)
- Any game can be moved to the trash: `trashed_at` is set and the status is kept, so a restore puts it back as it was. Skip is separate: it means "not my game", and the game stays listed.
- Trashed games are left out of every list, stat, duplicate check and re-match, and can't be edited (409) until restored. `GET /api/trash` lists them.
- Deleted for good on request (`DELETE /api/games/{id}`, only from the trash) or `TRASH_DAYS` (30) after trashing. Deleting for good removes the game, its photo row, every `extraction` of that photo, and the stored JPEG, so the photo can be imported again later.
- No scheduler: `purge_trash` runs at startup and whenever the games or trash list loads. Expired games are hidden anyway, so the timing isn't visible.

## Stat definitions
- Only verified and manual games count towards stats.
- Score-only games count towards games played, average, high, low and the trend line. Strike, spare and open-frame stats come from full games only (`StatsOut.full_games`), so a missing stat is never treated as zero.
- Strike % = strikes / balls thrown at a full rack (includes frame-10 fill balls)
- Spare conversion = spares / spare chances (a ball at a full rack that left pins and was followed by another ball; so in frame 10 `X 8 1` is a chance, but the last ball of `9 / 7` is not)
- Open frame = no strike and no spare; open % is out of all 10 frames
- Average, high, low, games played
- Trend line = rolling average over the last 10 games, starting at game 1 (early points average the games so far)
- `stats.py` refuses (`UnscorableGameError`) a game whose total is unknown; it never skips one silently
- Order games by `played_on` (the editable date), then by EXIF capture time for games on the same day, then by game ID. Editing a game's date moves it in the trend line. The user can edit a game's date, and edit other stats.

## Testing
- Test fixture: `backend/tests/fixtures/verified_games.json` (10 real games, hand-verified against the scoreboards). Each game has `frames`, `total`, and `printed_cumulative` (the 10 running totals printed on the board).
- `scoring.py` must reproduce every `total` and every `printed_cumulative` in the fixture exactly.
- Edge cases: perfect game (300), all gutters (0), all `9 -` (90), all `5 /` with a 5 fill ball (150), alternating strike/spare (200), frame-10 variants (X X X, X 9 /, 9 / X, X X 5, X 8 1, 9 / 7, open), each invalid-notation case above, and null-roll cases.

## Git and privacy
- Never commit: `.env`, real scoreboard photos, the database file. Keep them in gitignored `data/`.
- Only synthetic or blurred sample images go in `samples/`.
- Small commits with clear messages.

## Code style
- Type hints everywhere in Python (enforced by `mypy --strict`); TypeScript strict mode.
- Keep scoring and stats as pure functions with unit tests.