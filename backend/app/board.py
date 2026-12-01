"""What Claude reads off a scoreboard, and how code turns it into a verified game. Pure, no I/O.

Claude transcribes marks exactly as printed (`BoardReading`). Code normalizes them, finds the
user's row by alias, and checks the rolls against every printed total.
"""

from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models import GameStatus, alias_key
from app.scoring import FRAMES, Game, InvalidGameError, frame_scores, validate


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # additionalProperties: false, required by the API


class BallReading(_Strict):
    mark: str | None  # exactly as printed; None if unreadable
    circled: bool  # drawn inside a circle (a split)


class FrameReading(_Strict):
    balls: list[BallReading]  # empty if the frame hasn't been bowled
    total: int | None  # running total printed under the frame; None if blank or unreadable


class RowReading(_Strict):
    name: str
    frames: list[FrameReading]
    final_total: int | None


class BoardReading(_Strict):
    rows: list[RowReading]
    notes: str  # anything that made the photo hard to read


@dataclass(frozen=True)
class GameDraft:
    """A game ready to store: `status` is verified only if every printed total matched."""

    status: GameStatus
    review_reasons: list[str]
    row_index: int | None = None
    name_on_board: str | None = None
    frames: Game | None = None
    marks: list[dict[str, Any]] = field(default_factory=list)
    printed_cumulative: list[int | None] | None = None
    printed_total: int | None = None


_STRIKES = {"X", "x"}
_MISSES = {"-", "–", "—", "·", "•", ".", "0", "G", "g"}
_FOULS = {"F", "f"}
_CIRCLED_DIGITS = {chr(0x2460 + n - 1): str(n) for n in range(1, 10)}  # ① .. ⑨
_DIGITS = {str(n) for n in range(1, 10)}


def matching_rows(reading: BoardReading, alias_keys: set[str]) -> list[int]:
    return [i for i, row in enumerate(reading.rows) if alias_key(row.name) in alias_keys]


def read_board(
    reading: BoardReading, alias_keys: set[str], confirm_keys: frozenset[str] = frozenset()
) -> GameDraft:
    """Find the user's row by alias and verify it. No match goes to review, and so does a match
    by a name in `confirm_keys` (one a friend might also use); several matches are skipped."""
    matches = matching_rows(reading, alias_keys)
    if len(matches) == 1:
        draft = draft_for_row(reading, matches[0])
        name = reading.rows[matches[0]].name.strip()
        if alias_key(name) in confirm_keys:
            reason = f"matched by the name {name!r}, which a friend might use; confirm it's you"
            return replace(
                draft,
                status=GameStatus.NEEDS_REVIEW,
                review_reasons=[reason, *draft.review_reasons],
            )
        return draft
    if matches:
        # Several of the user's names in different rows: can't tell which is theirs. Skipped,
        # so the user can enter it by hand.
        names = ", ".join(reading.rows[i].name for i in matches)
        reason = f"several rows match your names ({names}); skipped, enter it by hand"
        return GameDraft(status=GameStatus.SKIPPED, review_reasons=[reason])
    names = ", ".join(row.name for row in reading.rows) or "none"
    reason = f"no row matches your names (rows on the board: {names})"
    return GameDraft(status=GameStatus.NEEDS_REVIEW, review_reasons=[reason])


def draft_for_row(reading: BoardReading, row_index: int) -> GameDraft:
    """Normalize one row and verify it against the board's printed totals."""
    row = reading.rows[row_index]
    reasons: list[str] = []
    frames: Game = []
    marks: list[dict[str, Any]] = []
    for i, frame in enumerate(row.frames):
        rolls: list[str | None] = []
        for b, ball in enumerate(frame.balls):
            roll, kinds, problem = _normalize(ball)
            rolls.append(roll)
            marks.extend({"frame": i, "ball": b, "kind": kind} for kind in kinds)
            if problem:
                reasons.append(f"frame {i + 1} ball {b + 1}: {problem}")
        frames.append(rolls)
    printed = [frame.total for frame in row.frames]
    reasons += verify(frames, printed, row.final_total)
    return GameDraft(
        status=GameStatus.NEEDS_REVIEW if reasons else GameStatus.VERIFIED,
        review_reasons=reasons,
        row_index=row_index,
        name_on_board=row.name,
        frames=frames,
        marks=marks,
        printed_cumulative=printed,
        printed_total=row.final_total,
    )


def _normalize(ball: BallReading) -> tuple[str | None, list[str], str | None]:
    """(roll, flag kinds, problem). Unknown marks become None plus a problem, never a guess."""
    if ball.mark is None:
        return None, [], None
    mark = ball.mark.strip()
    split = ball.circled
    if mark in _CIRCLED_DIGITS:
        mark, split = _CIRCLED_DIGITS[mark], True
    if mark in _STRIKES:
        return "X", [], None
    if mark == "/":
        return "/", [], None
    if mark in _MISSES:
        return "-", [], None
    if mark in _FOULS:
        return "-", ["foul"], None
    if mark in _DIGITS:
        return mark, ["split"] if split else [], None
    return None, [], f"unrecognized mark {ball.mark!r}"


def verify(frames: Game, printed: list[int | None], final_total: int | None) -> list[str]:
    """Why the rolls can't be verified against the printed totals; empty means verified."""
    if len(frames) != FRAMES or any(not frame for frame in frames):
        return ["the game looks unfinished (some frames have no balls)"]
    try:
        validate(frames)
    except InvalidGameError as error:
        return [f"the rolls don't form a valid game ({error})"]
    scores = frame_scores(frames)
    if None in scores:
        return ["an unreadable roll affects the score"]
    reasons = []
    for i, (board, computed) in enumerate(zip(printed, scores, strict=True)):
        if board is None:
            reasons.append(f"frame {i + 1}: running total not readable")
        elif board != computed:
            reasons.append(f"frame {i + 1}: board shows {board}, rolls give {computed}")
    if final_total is None:
        reasons.append("final total not readable")
    elif final_total != scores[-1]:
        reasons.append(f"final total: board shows {final_total}, rolls give {scores[-1]}")
    return reasons


# --- foul and split marks ------------------------------------------------------------------------

SPLIT_PINS = frozenset("12345678")  # a split leaves at least two pins, and the headpin is down


def at_full_rack(frames: Game, frame: int, ball: int) -> bool:
    """Whether the ball was thrown at all ten pins: a frame's first ball, or in frame 10 a ball
    after a strike or a spare."""
    if ball == 0:
        return True
    if frame < FRAMES - 1:
        return False
    previous = frames[frame][ball - 1]
    return previous == "X" or (ball == 2 and previous == "/")


def mark_problem(frames: Game, frame: int, ball: int, kind: str) -> str | None:
    """Why a foul or split mark can't go on this ball; None if it can. A foul scores as a miss
    (`-`); a split is a ball at a full rack that knocked down 1 to 8 pins."""
    if not (0 <= frame < len(frames) and 0 <= ball < len(frames[frame])):
        return f"frame {frame + 1} has no ball {ball + 1}"
    roll = frames[frame][ball]
    where = f"frame {frame + 1} ball {ball + 1}"
    if kind == "foul" and roll != "-":
        return f"{where}: a foul scores as a miss (-)"
    if kind == "split":
        if not at_full_rack(frames, frame, ball):
            return f"{where}: only a ball thrown at a full rack can be a split"
        if roll not in SPLIT_PINS:
            return f"{where}: a split knocks down 1 to 8 pins"
    return None


def fitting_marks(frames: Game, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The marks that still fit after the rolls changed (a ball edited or removed)."""
    return [m for m in marks if mark_problem(frames, m["frame"], m["ball"], m["kind"]) is None]
