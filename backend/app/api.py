"""HTTP API under /api. Local-only, single user, no login. The frontend reaches it through the
Vite proxy, so there is no CORS. The Anthropic key never leaves the server."""

from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import anthropic
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.board import fitting_marks
from app.config import DATA_DIR
from app.db import make_engine
from app.games import (
    COUNTED,
    GameRuleError,
    alias_keys,
    check_manual_rolls,
    check_marks,
    check_not_trashed,
    check_score,
    delete_forever,
    deletes_at,
    make_full,
    make_score_only,
    move_to_trash,
    ordered_games,
    pick_row,
    purge_trash,
    reading_for,
    recheck,
    rematch_unmatched,
    restore,
    skip,
    trashed_games,
    unskip,
)
from app.importer import apply_reading, import_photo, read_photo, stored_jpeg
from app.models import Alias, Game, GameKind, GameStatus, Photo, alias_key
from app.photos import PhotoError
from app.schemas import (
    AliasEdit,
    AliasIn,
    AliasOut,
    BoardRow,
    FullGameIn,
    GameDetail,
    GameEdit,
    GameOut,
    ImportOut,
    ManualGameIn,
    PickRow,
    ScoreOnlyIn,
    StatsOut,
    TrendPoint,
)
from app.scoring import InvalidGameError, frame_scores, missing_rolls
from app.stats import UnscorableGameError, game_counts, summarize, trend

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
FULL_SCORE_FROM_ROLLS = "a full game's score comes from its rolls"


def create_app(
    engine: Engine | None = None,
    data_dir: Path | None = None,
    client: anthropic.Anthropic | None = None,
) -> FastAPI:
    """Tests pass a temp engine, data dir and fake client; `app.main` uses the defaults."""
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Games past their time in the trash go on startup, and again whenever a list loads.
        with Session(app.state.engine) as session:
            purge_trash(session, app.state.data_dir)
        yield

    app = FastAPI(title="Bowling Stats", lifespan=lifespan)
    app.state.engine = engine or make_engine()
    app.state.data_dir = data_dir or DATA_DIR
    app.state.client = client  # created on first use, so the app starts without an API key
    _add_routes(app)
    return app


def _session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def _client(request: Request) -> anthropic.Anthropic:
    if request.app.state.client is None:
        request.app.state.client = anthropic.Anthropic()
    client: anthropic.Anthropic = request.app.state.client
    return client


SessionDep = Annotated[Session, Depends(_session)]
ClientDep = Annotated[anthropic.Anthropic, Depends(_client)]


def _get_game(session: Session, game_id: int) -> Game:
    game = session.get(Game, game_id)
    if game is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no game {game_id}")
    return game


def _live_game(session: Session, game_id: int) -> Game:
    """A game that may be changed: not in the trash."""
    game = _get_game(session, game_id)
    _apply_rule(lambda: check_not_trashed(game))
    return game


def _save(session: Session, game: Game) -> None:
    session.add(game)
    session.commit()
    session.refresh(game)


def _game_out(session: Session, game: Game) -> dict[str, Any]:
    assert game.id is not None
    photo = session.get(Photo, game.photo_id) if game.photo_id is not None else None
    scores: list[int | None] | None = None
    if game.frames is not None and game.kind is GameKind.FULL:
        try:
            scores = frame_scores(game.frames)
        except InvalidGameError:
            scores = None
    # Counts need every roll that affects the score; frame_scores above already validated them.
    counts = game_counts(game.frames) if game.frames and scores and scores[-1] is not None else None
    return {
        "id": game.id,
        "status": game.status,
        "kind": game.kind,
        "played_on": game.played_on,
        "captured_at": photo.captured_at if photo else None,
        "photo_id": game.photo_id,
        "photo_name": photo.original_name if photo else None,
        "name_on_board": game.name_on_board,
        "frames": game.frames,
        "marks": game.marks,
        "printed_cumulative": game.printed_cumulative,
        "printed_total": game.printed_total,
        "scores": scores,
        "total": game.score if game.kind is GameKind.SCORE_ONLY else scores[-1] if scores else None,
        "strikes": counts.strikes if counts else None,
        "spares": counts.spares if counts else None,
        "open_frames": counts.open_frames if counts else None,
        "trashed_at": game.trashed_at,
        "deletes_at": deletes_at(game),
        "missing_rolls": missing_rolls(game.frames) if game.frames is not None else [],
        "review_reasons": game.review_reasons,
    }


def _game_detail(session: Session, game: Game) -> GameDetail:
    reading = reading_for(session, game)
    keys = alias_keys(session)
    rows = [
        BoardRow(
            index=i,
            name=row.name,
            final_total=row.final_total,
            matches_alias=alias_key(row.name) in keys,
        )
        for i, row in enumerate(reading.rows if reading else [])
    ]
    return GameDetail(
        **_game_out(session, game), rows=rows, notes=reading.notes if reading else None
    )


def _add_routes(app: FastAPI) -> None:
    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        """Nothing lives at the root: the frontend is served by Vite. Show the API docs."""
        return RedirectResponse("/docs")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # --- photos -------------------------------------------------------------------------------

    @app.post("/api/photos")
    def upload_photo(
        request: Request,
        session: SessionDep,
        client: ClientDep,
        file: Annotated[UploadFile, File()],
    ) -> ImportOut:
        """Import one photo. Calls Claude unless it's an exact duplicate (~10 s, ~$0.05)."""
        data = file.file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "photo is over 50 MB")
        try:
            staged = import_photo(
                session, data, file.filename or "upload", request.app.state.data_dir, client
            )
        except PhotoError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        return ImportOut(game=_game_detail(session, staged.game), duplicate=staged.duplicate)

    @app.get("/api/photos/{photo_id}/image")
    def photo_image(request: Request, session: SessionDep, photo_id: int) -> FileResponse:
        photo = session.get(Photo, photo_id)
        if photo is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"no photo {photo_id}")
        return FileResponse(request.app.state.data_dir / photo.stored_path, media_type="image/jpeg")

    # --- games --------------------------------------------------------------------------------

    @app.get("/api/games")
    def list_games(
        request: Request, session: SessionDep, status: GameStatus | None = None
    ) -> list[GameOut]:
        """All games in play order (date, then capture time), optionally of one status.
        Games in the trash are left out."""
        purge_trash(session, request.app.state.data_dir)
        games = ordered_games(session, (status,) if status else None)
        return [GameOut(**_game_out(session, game)) for game in games]

    @app.get("/api/games/{game_id}")
    def get_game(session: SessionDep, game_id: int) -> GameDetail:
        return _game_detail(session, _get_game(session, game_id))

    @app.patch("/api/games/{game_id}")
    def edit_game(session: SessionDep, game_id: int, edit: GameEdit) -> GameDetail:
        """Change rolls, flags, date or printed totals. Claude's original reading is kept."""
        game = _live_game(session, game_id)
        fields = edit.model_fields_set
        if game.status is GameStatus.MANUAL and fields & {"printed_cumulative", "printed_total"}:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "manual games have no printed totals"
            )
        if fields & {"frames", "marks"} and game.kind is GameKind.SCORE_ONLY:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "switch this game to a full game to edit its rolls"
            )
        if "score" in fields:
            if game.kind is not GameKind.SCORE_ONLY:
                raise HTTPException(status.HTTP_409_CONFLICT, FULL_SCORE_FROM_ROLLS)
            game.score = _rule(lambda: check_score(edit.score))
        if "frames" in fields:
            if edit.frames is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "frames can't be null")
            if game.status is GameStatus.MANUAL:
                _check_manual(edit.frames)
            game.frames = edit.frames
        if "marks" in fields:
            marks = [mark.model_dump() for mark in edit.marks or []]
            game.marks = _rule(lambda: check_marks(game.frames, marks))
        elif "frames" in fields:
            game.marks = fitting_marks(game.frames or [], game.marks)  # drop marks that don't fit
        if "played_on" in fields:
            if edit.played_on is None and game.status is GameStatus.MANUAL:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "manual games need a date"
                )
            game.played_on = edit.played_on
        if "printed_cumulative" in fields:
            game.printed_cumulative = edit.printed_cumulative
        if "printed_total" in fields:
            game.printed_total = edit.printed_total
        recheck(session, game)
        _save(session, game)
        return _game_detail(session, game)

    @app.post("/api/games/{game_id}/pick-row")
    def pick_game_row(session: SessionDep, game_id: int, pick: PickRow) -> GameDetail:
        """Use this row as the user's (confirms a match by a name a friend might use)."""
        game = _live_game(session, game_id)
        _apply_rule(lambda: pick_row(session, game, pick.row_index, pick.save_alias))
        _save(session, game)
        return _game_detail(session, game)

    @app.post("/api/games/{game_id}/skip")
    def skip_game(session: SessionDep, game_id: int) -> GameDetail:
        game = _live_game(session, game_id)
        _apply_rule(lambda: skip(game))
        _save(session, game)
        return _game_detail(session, game)

    @app.post("/api/games/{game_id}/unskip")
    def unskip_game(session: SessionDep, game_id: int) -> GameDetail:
        game = _live_game(session, game_id)
        unskip(session, game)
        _save(session, game)
        return _game_detail(session, game)

    @app.post("/api/games/{game_id}/retry")
    def retry_game(
        request: Request, session: SessionDep, client: ClientDep, game_id: int
    ) -> GameDetail:
        """Read the photo with Claude again (~$0.05). Replaces the rolls, keeps old readings."""
        game = _live_game(session, game_id)
        if game.photo_id is None or game.status in COUNTED or game.kind is GameKind.SCORE_ONLY:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "only unverified photo games can be read again"
            )
        jpeg = stored_jpeg(session, game, request.app.state.data_dir)
        apply_reading(session, game, read_photo(jpeg, client))
        return _game_detail(session, game)

    @app.post("/api/games/{game_id}/score-only")
    def keep_score_only(session: SessionDep, game_id: int, body: ScoreOnlyIn) -> GameDetail:
        """Keep only the final score (e.g. some rolls are unreadable). Counts towards scores."""
        game = _live_game(session, game_id)
        _rule(lambda: make_score_only(session, game, body.score))  # only a bad score fails
        _save(session, game)
        return _game_detail(session, game)

    @app.post("/api/games/{game_id}/full")
    def make_full_game(session: SessionDep, game_id: int, body: FullGameIn) -> GameDetail:
        """Switch a score-only game back to a full game, scored from its rolls."""
        game = _live_game(session, game_id)
        marks = None if body.marks is None else [mark.model_dump() for mark in body.marks]
        _apply_rule(lambda: make_full(session, game, body.frames, marks))
        _save(session, game)
        return _game_detail(session, game)

    @app.post("/api/games", status_code=status.HTTP_201_CREATED)
    def add_manual_game(session: SessionDep, game_in: ManualGameIn) -> GameDetail:
        """Enter a game by hand (no photo): every roll, or just the final score. It counts
        towards stats right away."""
        if game_in.kind is GameKind.SCORE_ONLY:
            if game_in.frames is not None or game_in.marks:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, "a score-only game has no rolls"
                )
            score = _rule(lambda: check_score(game_in.score))
        else:
            if game_in.frames is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "enter the rolls")
            if game_in.score is not None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, FULL_SCORE_FROM_ROLLS)
            _check_manual(game_in.frames)
            frames = game_in.frames
            marks = _rule(lambda: check_marks(frames, [m.model_dump() for m in game_in.marks]))
            score = None
        game = Game(
            status=GameStatus.MANUAL,
            kind=game_in.kind,
            played_on=game_in.played_on,
            frames=game_in.frames,
            marks=[] if game_in.kind is GameKind.SCORE_ONLY else marks,
            score=score,
        )
        _save(session, game)
        return _game_detail(session, game)

    # --- trash --------------------------------------------------------------------------------

    @app.post("/api/games/{game_id}/trash")
    def trash_game(session: SessionDep, game_id: int) -> GameDetail:
        """Move any game to the trash. It is deleted for good after TRASH_DAYS."""
        game = _get_game(session, game_id)
        _apply_rule(lambda: move_to_trash(game))
        _save(session, game)
        return _game_detail(session, game)

    @app.post("/api/games/{game_id}/restore")
    def restore_game(session: SessionDep, game_id: int) -> GameDetail:
        """Take a game out of the trash, with the status it had."""
        game = _get_game(session, game_id)
        _apply_rule(lambda: restore(game))
        _save(session, game)
        return _game_detail(session, game)

    @app.get("/api/trash")
    def list_trash(request: Request, session: SessionDep) -> list[GameOut]:
        """Games in the trash, most recently trashed first."""
        purge_trash(session, request.app.state.data_dir)
        return [GameOut(**_game_out(session, game)) for game in trashed_games(session)]

    @app.delete("/api/games/{game_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_game(request: Request, session: SessionDep, game_id: int) -> Response:
        """Delete a game in the trash for good, with its photo and Claude's readings of it."""
        game = _get_game(session, game_id)
        _apply_rule(lambda: delete_forever(session, game, request.app.state.data_dir))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # --- aliases ------------------------------------------------------------------------------

    @app.post("/api/games/rematch")
    def rematch(session: SessionDep) -> list[GameOut]:
        """Re-match games with no row picked against the current aliases (free, no API calls).
        Returns the games that changed."""
        return [GameOut(**_game_out(session, game)) for game in rematch_unmatched(session)]

    @app.get("/api/aliases")
    def list_aliases(session: SessionDep) -> list[AliasOut]:
        aliases = sorted(session.exec(select(Alias)).all(), key=lambda a: a.name.casefold())
        return [AliasOut(id=a.id or 0, name=a.name, confirm=a.confirm) for a in aliases]

    @app.post("/api/aliases", status_code=status.HTTP_201_CREATED)
    def add_alias(session: SessionDep, alias_in: AliasIn) -> AliasOut:
        """Add a name. Games whose row wasn't found are re-matched for free by the import script."""
        if not alias_key(alias_in.name):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "the name is empty")
        if alias_key(alias_in.name) in alias_keys(session):
            raise HTTPException(status.HTTP_409_CONFLICT, f"{alias_in.name!r} is already an alias")
        alias = Alias.of(alias_in.name, confirm=alias_in.confirm)
        session.add(alias)
        session.commit()
        session.refresh(alias)
        return AliasOut(id=alias.id or 0, name=alias.name, confirm=alias.confirm)

    @app.patch("/api/aliases/{alias_id}")
    def edit_alias(session: SessionDep, alias_id: int, edit: AliasEdit) -> AliasOut:
        alias = session.get(Alias, alias_id)
        if alias is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"no alias {alias_id}")
        alias.confirm = edit.confirm
        session.add(alias)
        session.commit()
        return AliasOut(id=alias_id, name=alias.name, confirm=alias.confirm)

    @app.delete("/api/aliases/{alias_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_alias(session: SessionDep, alias_id: int) -> Response:
        alias = session.get(Alias, alias_id)
        if alias is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"no alias {alias_id}")
        session.delete(alias)
        session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # --- stats --------------------------------------------------------------------------------

    @app.get("/api/stats")
    def stats(session: SessionDep) -> StatsOut:
        """Stats over verified and manual games, in play order, with a 10-game rolling average.
        Score-only games count towards scores and the trend, never towards strikes, spares or
        open frames."""
        games = [game for game in ordered_games(session, COUNTED) if _counted_total(game)]
        summary = summarize(
            [game.frames for game in games if game.kind is GameKind.FULL and game.frames],
            [game.score for game in games if game.score is not None],
        )
        totals = [_total_of(game) for game in games]
        points = [
            TrendPoint(
                game_id=game.id or 0,
                played_on=game.played_on,
                total=total,
                rolling_average=avg,
                score_only=game.kind is GameKind.SCORE_ONLY,
            )
            for game, total, avg in zip(games, totals, trend(totals), strict=True)
        ]
        return StatsOut(**asdict(summary), trend=points)


def _counted_total(game: Game) -> bool:
    """A counted game has something to count: rolls (full) or a confirmed score (score-only)."""
    if game.kind is GameKind.SCORE_ONLY:
        return game.score is not None
    return game.frames is not None


def _total_of(game: Game) -> int:
    """The total of a counted game. A full game's unknown total is an error, never a zero."""
    if game.kind is GameKind.SCORE_ONLY:
        assert game.score is not None
        return game.score
    assert game.frames is not None
    total = frame_scores(game.frames)[-1]
    if total is None:
        raise UnscorableGameError(f"game {game.id}: an unreadable roll affects the score")
    return total


def _rule[T](action: Callable[[], T]) -> T:
    """Run a game rule, turning a broken rule into 422 (bad input) for the user to fix."""
    try:
        return action()
    except GameRuleError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error


def _check_manual(frames: list[list[str | None]]) -> None:
    try:
        check_manual_rolls(frames)
    except GameRuleError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error


def _apply_rule(action: Any) -> None:
    try:
        action()
    except GameRuleError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
