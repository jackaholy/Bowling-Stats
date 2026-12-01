import json
from pathlib import Path
from typing import Any

import pytest

from app.board import (
    BallReading,
    BoardReading,
    FrameReading,
    RowReading,
    at_full_rack,
    draft_for_row,
    fitting_marks,
    mark_problem,
    read_board,
)
from app.models import GameStatus, alias_key

FIXTURE = Path(__file__).parent / "fixtures" / "verified_games.json"


def row(
    name: str,
    frames: list[list[str | None]],
    totals: list[int | None],
    final: int | None = None,
    circled: frozenset[tuple[int, int]] = frozenset(),
) -> RowReading:
    return RowReading(
        name=name,
        frames=[
            FrameReading(
                balls=[BallReading(mark=m, circled=(i, b) in circled) for b, m in enumerate(f)],
                total=totals[i] if i < len(totals) else None,
            )
            for i, f in enumerate(frames)
        ],
        final_total=final if final is not None else (totals[-1] if totals else None),
    )


def board(*rows: RowReading) -> BoardReading:
    return BoardReading(rows=list(rows), notes="")


def frames_of(text: str) -> list[list[str | None]]:
    return [[None if c == "?" else c for c in frame] for frame in text.split()]


NINES = "9- 9- 9- 9- 9- 9- 9- 9- 9- 9-"
NINES_TOTALS: list[int | None] = [9 * n for n in range(1, 11)]


def fixture_games() -> list[dict[str, Any]]:
    games: list[dict[str, Any]] = json.loads(FIXTURE.read_text())["games"]
    return games


@pytest.mark.parametrize("game", fixture_games(), ids=lambda game: game["photo"])
def test_fixture_rows_verify(game: dict[str, Any]) -> None:
    reading = board(
        row("Someone Else", frames_of(NINES), NINES_TOTALS),
        row(game["name_on_board"], game["frames"], game["printed_cumulative"], game["total"]),
    )
    draft = read_board(reading, {alias_key(game["name_on_board"])})
    assert draft.review_reasons == []
    assert draft.status is GameStatus.VERIFIED
    assert draft.row_index == 1
    assert draft.frames == game["frames"]


def test_alias_match_ignores_case_and_spaces() -> None:
    draft = read_board(board(row(" JACK ", frames_of(NINES), NINES_TOTALS)), {"jack"})
    assert draft.status is GameStatus.VERIFIED
    assert draft.name_on_board == " JACK "
    assert alias_key("Jack 1") == alias_key("jack1") == alias_key(" J ack1 ")


def test_spaced_name_matches_alias_but_other_numbers_do_not() -> None:
    reading = board(
        row("Jack 2", frames_of(NINES), NINES_TOTALS), row("Jack 1", frames_of(NINES), NINES_TOTALS)
    )
    draft = read_board(reading, {alias_key("Jack1")})
    assert draft.status is GameStatus.VERIFIED
    assert draft.row_index == 1


def test_no_matching_row_goes_to_review() -> None:
    draft = read_board(board(row("Usa", frames_of(NINES), NINES_TOTALS)), {"jack"})
    assert draft.status is GameStatus.NEEDS_REVIEW
    assert draft.frames is None
    assert "Usa" in draft.review_reasons[0]


def test_several_matching_rows_are_skipped() -> None:
    reading = board(
        row("Jack", frames_of(NINES), NINES_TOTALS), row("jack", frames_of(NINES), NINES_TOTALS)
    )
    draft = read_board(reading, {"jack"})
    assert draft.status is GameStatus.SKIPPED
    assert draft.row_index is None
    assert "several rows" in draft.review_reasons[0]


def test_two_different_aliases_on_one_board_are_skipped() -> None:
    reading = board(
        row("J-money", frames_of(NINES), NINES_TOTALS),
        row("Usa", frames_of(NINES), NINES_TOTALS),
        row("Jack", frames_of(NINES), NINES_TOTALS),
    )
    draft = read_board(reading, {"jack", "j-money", "can"})
    assert draft.status is GameStatus.SKIPPED
    assert draft.frames is None
    assert draft.review_reasons == [
        "several rows match your names (J-money, Jack); skipped, enter it by hand"
    ]


def test_match_by_a_name_a_friend_might_use_needs_confirming() -> None:
    reading = board(
        row("Usa", frames_of(NINES), NINES_TOTALS), row(" Nick ", frames_of(NINES), NINES_TOTALS)
    )
    draft = read_board(reading, {"nick", "jack"}, frozenset({"nick"}))
    assert draft.status is GameStatus.NEEDS_REVIEW
    assert draft.review_reasons == [
        "matched by the name 'Nick', which a friend might use; confirm it's you"
    ]
    assert draft.row_index == 1
    assert draft.frames == frames_of(NINES)  # ready to confirm, nothing to retype
    assert draft_for_row(reading, 1).status is GameStatus.VERIFIED  # picking the row confirms it


def test_trusted_name_is_not_held_for_confirming() -> None:
    reading = board(row("Jack", frames_of(NINES), NINES_TOTALS))
    assert read_board(reading, {"jack"}, frozenset({"nick"})).status is GameStatus.VERIFIED


def test_user_picked_row_is_verified() -> None:
    reading = board(row("Gack", frames_of(NINES), NINES_TOTALS))
    assert draft_for_row(reading, 0).status is GameStatus.VERIFIED


@pytest.mark.parametrize(
    ("printed", "roll"),
    [("·", "-"), ("•", "-"), (".", "-"), ("0", "-"), ("G", "-"), ("–", "-"), ("x", "X")],
)
def test_marks_are_normalized(printed: str, roll: str) -> None:
    frames = frames_of(NINES)
    frames[0] = [printed] if roll == "X" else [printed, "9"]
    draft = draft_for_row(board(row("A", frames, [])), 0)
    assert draft.frames is not None
    assert draft.frames[0][0] == roll


def test_foul_counts_as_miss_with_flag() -> None:
    frames = frames_of(NINES)
    frames[2] = ["F", "9"]
    draft = draft_for_row(board(row("A", frames, NINES_TOTALS)), 0)
    assert draft.status is GameStatus.VERIFIED
    assert draft.frames is not None and draft.frames[2] == ["-", "9"]
    assert draft.marks == [{"frame": 2, "ball": 0, "kind": "foul"}]


def test_circled_digits_are_splits() -> None:
    frames = frames_of(NINES)
    frames[4] = ["⑧", "1"]
    frames[5] = ["8", "1"]
    reading = board(row("A", frames, NINES_TOTALS, circled=frozenset({(5, 0)})))
    draft = draft_for_row(reading, 0)
    assert draft.status is GameStatus.VERIFIED
    assert draft.frames is not None and draft.frames[4] == ["8", "1"]
    assert draft.marks == [
        {"frame": 4, "ball": 0, "kind": "split"},
        {"frame": 5, "ball": 0, "kind": "split"},
    ]


def test_unrecognized_mark_is_null_and_flagged() -> None:
    frames = frames_of(NINES)
    frames[1] = ["Q", "-"]
    draft = draft_for_row(board(row("A", frames, NINES_TOTALS)), 0)
    assert draft.status is GameStatus.NEEDS_REVIEW
    assert draft.frames is not None and draft.frames[1] == [None, "-"]
    assert "frame 2 ball 1: unrecognized mark 'Q'" in draft.review_reasons


def test_running_total_mismatch() -> None:
    totals = list(NINES_TOTALS)
    totals[3] = 37
    draft = draft_for_row(board(row("A", frames_of(NINES), totals, final=90)), 0)
    assert draft.status is GameStatus.NEEDS_REVIEW
    assert draft.review_reasons == ["frame 4: board shows 37, rolls give 36"]


def test_final_total_mismatch() -> None:
    draft = draft_for_row(board(row("A", frames_of(NINES), NINES_TOTALS, final=91)), 0)
    assert draft.review_reasons == ["final total: board shows 91, rolls give 90"]


def test_unreadable_printed_totals() -> None:
    totals = list(NINES_TOTALS)
    totals[6] = None
    reading = BoardReading(rows=[row("A", frames_of(NINES), totals)], notes="")
    reading.rows[0].final_total = None
    draft = draft_for_row(reading, 0)
    assert draft.review_reasons == [
        "frame 7: running total not readable",
        "final total not readable",
    ]


def test_unfinished_game_goes_to_review() -> None:
    frames = frames_of(NINES)[:6] + [[], [], [], []]
    draft = draft_for_row(board(row("A", frames, NINES_TOTALS[:6])), 0)
    assert draft.status is GameStatus.NEEDS_REVIEW
    assert draft.review_reasons == ["the game looks unfinished (some frames have no balls)"]


def test_invalid_rolls_go_to_review() -> None:
    frames = frames_of(NINES)
    frames[0] = ["6", "5"]
    draft = draft_for_row(board(row("A", frames, NINES_TOTALS)), 0)
    assert draft.status is GameStatus.NEEDS_REVIEW
    assert draft.review_reasons[0].startswith("the rolls don't form a valid game")


def test_unreadable_roll_that_affects_score_goes_to_review() -> None:
    frames = frames_of(NINES)
    frames[0] = ["9", None]
    draft = draft_for_row(board(row("A", frames, NINES_TOTALS)), 0)
    assert draft.review_reasons == ["an unreadable roll affects the score"]


def test_unreadable_first_ball_of_spare_still_verifies() -> None:
    frames = frames_of(NINES)
    frames[0] = [None, "/"]
    totals: list[int | None] = [19, *(19 + 9 * n for n in range(1, 10))]
    draft = draft_for_row(board(row("A", frames, totals)), 0)
    assert draft.status is GameStatus.VERIFIED
    assert draft.frames is not None and draft.frames[0] == [None, "/"]


# --- foul and split marks ---

TENTH = [["7", "2"]] * 9


@pytest.mark.parametrize(
    ("tenth", "ball", "full_rack"),
    [
        (["X", "8", "1"], 1, True),  # after a strike
        (["X", "8", "1"], 2, False),
        (["9", "/", "7"], 2, True),  # after a spare
        (["9", "/", "7"], 1, False),
        (["X", "X", "5"], 2, True),
    ],
)
def test_at_full_rack_in_frame_10(tenth: list[str | None], ball: int, full_rack: bool) -> None:
    assert at_full_rack([*TENTH, tenth], 9, ball) is full_rack


def test_at_full_rack_only_first_ball_in_frames_1_to_9() -> None:
    game: list[list[str | None]] = [["7", "2"]] * 10
    assert at_full_rack(game, 0, 0)
    assert not at_full_rack(game, 0, 1)


@pytest.mark.parametrize(
    ("frame", "kind", "problem"),
    [
        (["7", "2"], "split", None),
        (["1", "2"], "split", None),
        (["8", "/"], "split", None),
        (["9", "-"], "split", "1 to 8 pins"),
        (["-", "7"], "split", "1 to 8 pins"),
        (["-", "7"], "foul", None),
        (["7", "2"], "foul", "a miss"),
        ([None, "2"], "split", "1 to 8 pins"),
    ],
)
def test_mark_problem_first_ball(frame: list[str | None], kind: str, problem: str | None) -> None:
    game = [frame] + [["7", "2"]] * 9
    found = mark_problem(game, 0, 0, kind)
    assert found is None if problem is None else problem in (found or "")


def test_mark_problem_second_ball_and_missing_balls() -> None:
    game: list[list[str | None]] = [["7", "2"], ["7", "-"]] + [["X"]] * 7 + [["X", "X", "X"]]
    assert "full rack" in (mark_problem(game, 0, 1, "split") or "")
    assert mark_problem(game, 1, 1, "foul") is None  # a foul on the second ball
    assert "no ball 2" in (mark_problem(game, 2, 1, "split") or "")
    assert "no ball 1" in (mark_problem(game, 10, 0, "split") or "")


def test_fitting_marks_drops_marks_the_rolls_rule_out() -> None:
    game: list[list[str | None]] = [["7", "2"], ["X"]] + [["7", "2"]] * 8
    keep = {"frame": 0, "ball": 0, "kind": "split"}
    strike = {"frame": 1, "ball": 0, "kind": "split"}
    pins = {"frame": 2, "ball": 0, "kind": "foul"}
    marks = [keep, strike, pins]
    assert fitting_marks(game, marks) == [keep]
