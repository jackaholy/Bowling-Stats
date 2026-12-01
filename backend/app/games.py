"""Game rules that need the database: status checks, duplicates, ordering, row matching, and
the trash."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from app.board import (
    BoardReading,
    GameDraft,
    draft_for_row,
    fitting_marks,
    mark_problem,
    read_board,
    verify,
)
from app.extraction import reading_from_raw
from app.models import Alias, Extraction, Game, GameKind, GameStatus, Photo, alias_key, utc_now
from app.scoring import FRAMES, InvalidGameError, game_total, validate
from app.scoring import Game as Rolls

COUNTED = (GameStatus.VERIFIED, GameStatus.MANUAL)
UNCONFIRMED = "matched by the name"  # a confirm-name match stays in review until the row is picked
PICK_ROW = "pick which row is you"
NO_DATE = "the photo has no capture date; enter the date"
MAX_SCORE = 300
TRASH_DAYS = 30  # a game in the trash is deleted for good this long after it was moved there


class GameRuleError(ValueError):
    """An edit the rules don't allow; the message is shown to the user."""


def alias_keys(session: Session) -> set[str]:
    return set(session.exec(select(Alias.key)).all())


def confirm_keys(session: Session) -> frozenset[str]:
    """Aliases a friend might also use: games matched by them need the user to confirm."""
    return frozenset(session.exec(select(Alias.key).where(col(Alias.confirm))).all())


def apply_draft(session: Session, game: Game, draft: GameDraft) -> None:
    """Store a board reading on the game and set its status, including the database checks."""
    game.name_on_board = draft.name_on_board
    game.frames = draft.frames
    game.marks = draft.marks
    game.printed_cumulative = draft.printed_cumulative
    game.printed_total = draft.printed_total
    if draft.status is GameStatus.SKIPPED:
        game.review_reasons = draft.review_reasons
        game.status = GameStatus.SKIPPED
        return
    reasons = draft.review_reasons + database_checks(session, game)
    game.review_reasons = reasons
    game.status = GameStatus.NEEDS_REVIEW if reasons else GameStatus.VERIFIED


def database_checks(session: Session, game: Game) -> list[str]:
    reasons = []
    if game.played_on is None:
        reasons.append(NO_DATE)
    duplicate = find_duplicate(session, game)
    if duplicate is not None:
        reasons.append(
            f"same date and rolls as game {duplicate.id}; possibly the same game photographed twice"
        )
    return reasons


def find_duplicate(session: Session, game: Game) -> Game | None:
    """Another full game with the same date and rolls. Score-only games aren't compared: the
    same score on the same night is common."""
    if game.played_on is None or game.frames is None or game.kind is GameKind.SCORE_ONLY:
        return None
    candidates = session.exec(
        select(Game).where(
            Game.played_on == game.played_on,
            Game.id != game.id,
            Game.status != GameStatus.SKIPPED,
            Game.kind == GameKind.FULL,
            col(Game.trashed_at).is_(None),
        )
    )
    return next((other for other in candidates if other.frames == game.frames), None)


def rematch_unmatched(session: Session) -> list[Game]:
    """Re-run alias matching on games with no row picked yet, using the stored reading (free).
    Returns the games that changed: matched to a row, or skipped for matching several rows."""
    games = session.exec(
        select(Game).where(
            Game.status == GameStatus.NEEDS_REVIEW,
            col(Game.frames).is_(None),
            col(Game.extraction_id).is_not(None),
            col(Game.trashed_at).is_(None),
        )
    ).all()
    keys, confirm = alias_keys(session), confirm_keys(session)
    matched = []
    for game in games:
        extraction = session.get(Extraction, game.extraction_id)
        assert extraction is not None
        draft = read_board(reading_from_raw(extraction.raw_response), keys, confirm)
        if draft.frames is not None or draft.status is GameStatus.SKIPPED:
            apply_draft(session, game, draft)
            session.add(game)
            matched.append(game)
    session.commit()
    return matched


def ordered_games(session: Session, statuses: tuple[GameStatus, ...] | None = None) -> list[Game]:
    """Play order: editable date, then capture time on the same day, then game ID.
    Games in the trash are left out."""
    statement = select(Game).join(Photo, isouter=True).where(col(Game.trashed_at).is_(None))
    if statuses is not None:
        statement = statement.where(col(Game.status).in_(statuses))
    statement = statement.order_by(
        col(Game.played_on).is_(None),
        col(Game.played_on),
        col(Photo.captured_at).is_(None),
        col(Photo.captured_at),
        col(Game.id),
    )
    return list(session.exec(statement).all())


def reading_for(session: Session, game: Game) -> BoardReading | None:
    """Claude's stored reading of the game's photo, if there is one."""
    if game.extraction_id is None:
        return None
    extraction = session.get(Extraction, game.extraction_id)
    return reading_from_raw(extraction.raw_response) if extraction else None


def recheck(session: Session, game: Game) -> None:
    """Re-verify a photo game after an edit. Manual and skipped games keep their status.

    A score-only photo game has no rolls to check: it is verified once the user has confirmed
    its final score (and it has a date)."""
    if game.status in (GameStatus.MANUAL, GameStatus.SKIPPED):
        return
    if game.kind is GameKind.SCORE_ONLY:
        reasons = [] if game.score is not None else ["enter the final score"]
        if game.played_on is None:
            reasons.append(NO_DATE)
        game.review_reasons = reasons
        game.status = GameStatus.NEEDS_REVIEW if reasons else GameStatus.VERIFIED
        return
    if game.frames is None:
        game.status = GameStatus.NEEDS_REVIEW
        game.review_reasons = game.review_reasons or [PICK_ROW]
        return
    unconfirmed = [r for r in game.review_reasons if r.startswith(UNCONFIRMED)]
    printed = game.printed_cumulative or [None] * FRAMES
    reasons = unconfirmed + verify(game.frames, printed, game.printed_total)
    reasons += database_checks(session, game)
    game.review_reasons = reasons
    game.status = GameStatus.NEEDS_REVIEW if reasons else GameStatus.VERIFIED


def pick_row(session: Session, game: Game, row_index: int, save_alias: bool) -> None:
    """Use the row the user picked (this also confirms a confirm-name match)."""
    if game.kind is GameKind.SCORE_ONLY:
        raise GameRuleError("switch this game back to a full game to pick a row")
    reading = reading_for(session, game)
    if reading is None:
        raise GameRuleError("this game has no reading from Claude to pick a row from")
    if not 0 <= row_index < len(reading.rows):
        raise GameRuleError(f"the board has no row {row_index}")
    if save_alias:
        name = reading.rows[row_index].name
        if alias_key(name) and alias_key(name) not in alias_keys(session):
            session.add(Alias.of(name))
            session.flush()
    if game.status is GameStatus.SKIPPED:
        game.status = GameStatus.NEEDS_REVIEW
    apply_draft(session, game, draft_for_row(reading, row_index))


def skip(game: Game) -> None:
    if game.photo_id is None:
        raise GameRuleError("manual games can be moved to the trash instead of skipped")
    game.status = GameStatus.SKIPPED


def unskip(session: Session, game: Game) -> None:
    if game.status is not GameStatus.SKIPPED:
        return
    game.status = GameStatus.NEEDS_REVIEW
    if game.frames is None:
        game.review_reasons = [PICK_ROW]
    recheck(session, game)


def check_score(score: int | None) -> int:
    if score is None or not 0 <= score <= MAX_SCORE:
        raise GameRuleError(f"enter a final score from 0 to {MAX_SCORE}")
    return score


def make_score_only(session: Session, game: Game, score: int | None) -> None:
    """Keep only the final score, e.g. when some rolls can't be read but the total can. The
    rolls stay stored, so the game can switch back. This is how a skipped game is rescued: the
    user confirming the score is the check, so the game counts towards scores (not strike,
    spare or open-frame stats)."""
    game.score = check_score(score)
    game.kind = GameKind.SCORE_ONLY
    if game.status is not GameStatus.MANUAL:
        game.status = GameStatus.NEEDS_REVIEW  # recheck decides; a skipped game is unskipped
    recheck(session, game)


def make_full(
    session: Session,
    game: Game,
    frames: Rolls | None = None,
    marks: list[dict[str, Any]] | None = None,
) -> None:
    """Switch a score-only game back to a full game, scored from its rolls (the kept ones, or
    `frames`, with their foul and split `marks`). A photo game is re-verified; a hand-entered
    one needs valid, scorable rolls."""
    if game.kind is GameKind.FULL:
        raise GameRuleError("this is already a full game")
    frames = frames if frames is not None else game.frames
    if game.status is GameStatus.MANUAL:
        if frames is None:
            raise GameRuleError("enter the rolls for every frame")
        check_manual_rolls(frames)
    if marks is not None:
        game.marks = check_marks(frames, marks)
    elif frames is not None:
        game.marks = fitting_marks(frames, game.marks)
    game.frames = frames
    game.kind = GameKind.FULL
    game.score = None
    recheck(session, game)


def check_manual_rolls(frames: Rolls) -> None:
    """Hand-entered games must be valid and scorable: there are no printed totals to check."""
    try:
        validate(frames)
    except InvalidGameError as error:
        raise GameRuleError(f"the rolls don't form a valid game ({error})") from error
    if game_total(frames) is None:
        raise GameRuleError("fill in every roll that affects the score")


def check_marks(frames: Rolls | None, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Foul and split marks sent with an edit: each must fit its ball (`board.mark_problem`).
    Returns them without repeats."""
    unique = list({(m["frame"], m["ball"], m["kind"]): m for m in marks}.values())
    if unique and frames is None:
        raise GameRuleError("enter the rolls before marking fouls or splits")
    for mark in unique:
        assert frames is not None
        problem = mark_problem(frames, mark["frame"], mark["ball"], mark["kind"])
        if problem:
            raise GameRuleError(problem)
    return unique


# --- trash ---------------------------------------------------------------------------------------


def deletes_at(game: Game) -> datetime | None:
    """When a game in the trash will be deleted for good."""
    return game.trashed_at + timedelta(days=TRASH_DAYS) if game.trashed_at else None


def check_not_trashed(game: Game) -> None:
    """Games in the trash can be looked at, restored or deleted, but not changed."""
    if game.trashed_at is not None:
        raise GameRuleError("restore this game from the trash first")


def move_to_trash(game: Game, now: datetime | None = None) -> None:
    """Any game can go to the trash. Its status is kept, so a restore puts it back as it was."""
    check_not_trashed(game)
    game.trashed_at = now or utc_now()


def restore(game: Game) -> None:
    if game.trashed_at is None:
        raise GameRuleError("this game isn't in the trash")
    game.trashed_at = None


def trashed_games(session: Session) -> list[Game]:
    """Games in the trash, most recently trashed first."""
    statement = (
        select(Game)
        .where(col(Game.trashed_at).is_not(None))
        .order_by(col(Game.trashed_at).desc(), col(Game.id).desc())
    )
    return list(session.exec(statement).all())


def delete_forever(session: Session, game: Game, data_dir: Path) -> None:
    """Delete a game in the trash now, rather than waiting for TRASH_DAYS."""
    if game.trashed_at is None:
        raise GameRuleError("move this game to the trash first")
    path = _delete_game(session, game)
    session.commit()
    _delete_files(data_dir, [path])  # only once the database no longer points at it


def purge_trash(session: Session, data_dir: Path, now: datetime | None = None) -> int:
    """Delete for good every game that has been in the trash for TRASH_DAYS. Returns how many."""
    cutoff = (now or utc_now()) - timedelta(days=TRASH_DAYS)
    expired = session.exec(
        select(Game).where(col(Game.trashed_at).is_not(None), col(Game.trashed_at) <= cutoff)
    ).all()
    paths = [_delete_game(session, game) for game in expired]
    session.commit()
    _delete_files(data_dir, paths)
    return len(expired)


def _delete_game(session: Session, game: Game) -> str | None:
    """Delete a game and, for a photo game, its photo and every Claude reading of it, so the
    same photo can be imported again later. Returns the stored JPEG's path to remove."""
    photo = session.get(Photo, game.photo_id) if game.photo_id is not None else None
    session.delete(game)
    session.flush()  # the game points at its photo and reading, so it goes first
    if photo is None:
        return None
    for extraction in session.exec(select(Extraction).where(Extraction.photo_id == photo.id)):
        session.delete(extraction)
    session.flush()
    session.delete(photo)
    return photo.stored_path


def _delete_files(data_dir: Path, paths: list[str | None]) -> None:
    for path in paths:
        if path is not None:
            (data_dir / path).unlink(missing_ok=True)
