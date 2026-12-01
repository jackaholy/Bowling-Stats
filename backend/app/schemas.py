"""Request and response shapes for the HTTP API. Scores are computed here, never stored."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models import GameKind, GameStatus

Rolls = list[list[str | None]]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Mark(BaseModel):
    frame: int
    ball: int
    kind: Literal["foul", "split"]


class GameOut(BaseModel):
    id: int
    status: GameStatus
    kind: GameKind
    played_on: date | None
    captured_at: datetime | None  # EXIF capture time, no time zone
    photo_id: int | None
    photo_name: str | None
    name_on_board: str | None
    frames: Rolls | None
    marks: list[Mark]
    printed_cumulative: list[int | None] | None
    printed_total: int | None
    scores: list[int | None] | None  # running totals computed from the rolls; None if score-only
    total: int | None  # computed from the rolls, or a score-only game's confirmed score
    # Per-game counts from stats.game_counts; None until the total is known.
    strikes: int | None
    spares: int | None
    open_frames: int | None
    trashed_at: datetime | None  # in the trash since then; None for every other game
    deletes_at: datetime | None  # when a game in the trash will be deleted for good
    missing_rolls: list[tuple[int, int]]  # (frame, ball) of each unreadable roll
    review_reasons: list[str]


class BoardRow(BaseModel):
    index: int
    name: str
    final_total: int | None
    matches_alias: bool


class GameDetail(GameOut):
    rows: list[BoardRow]  # every row Claude read on the photo, to pick from
    notes: str | None  # Claude's notes on what made the photo hard to read


class ImportOut(BaseModel):
    game: GameDetail
    duplicate: bool  # the same photo was already imported


class GameEdit(_In):
    """Only the fields sent are changed. Photo games are re-verified afterwards."""

    frames: Rolls | None = None
    marks: list[Mark] | None = None
    played_on: date | None = None
    printed_cumulative: list[int | None] | None = None
    printed_total: int | None = None
    score: int | None = None  # score-only games only


class ScoreOnlyIn(_In):
    score: int


class FullGameIn(_In):
    frames: Rolls | None = None  # None: use the rolls kept on the game
    marks: list[Mark] | None = None  # None: keep the marks that still fit


class PickRow(_In):
    row_index: int
    save_alias: bool = False


class ManualGameIn(_In):
    played_on: date
    kind: GameKind = GameKind.FULL
    frames: Rolls | None = None  # full games
    marks: list[Mark] = []
    score: int | None = None  # score-only games


class AliasIn(_In):
    name: str
    confirm: bool = False


class AliasEdit(_In):
    confirm: bool


class AliasOut(BaseModel):
    id: int
    name: str
    confirm: bool


class TrendPoint(BaseModel):
    game_id: int
    played_on: date | None
    total: int
    rolling_average: float
    score_only: bool


class StatsOut(BaseModel):
    games_played: int  # full and score-only
    full_games: int  # strike, spare and open-frame stats come from these only
    average: float | None
    high: int | None
    low: int | None
    strikes: int
    strike_chances: int
    strike_rate: float | None
    spares: int
    spare_chances: int
    spare_rate: float | None
    open_frames: int
    frames: int
    open_rate: float | None
    trend: list[TrendPoint]
