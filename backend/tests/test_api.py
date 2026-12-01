from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import anthropic
import pytest
from conftest import FakeAnthropic, make_jpeg
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from app.api import create_app
from app.board import BallReading, BoardReading, FrameReading, RowReading
from app.games import move_to_trash, purge_trash
from app.models import Game

NINES: list[list[str | None]] = [["9", "-"]] * 10
NINES_TOTALS: list[int | None] = [9 * n for n in range(1, 11)]
TAKEN = "2024:08:26 21:14:05"


def reading(*names: str, frames: list[list[str | None]] = NINES) -> BoardReading:
    return BoardReading(
        rows=[
            RowReading(
                name=name,
                frames=[
                    FrameReading(
                        balls=[BallReading(mark=m, circled=False) for m in f], total=NINES_TOTALS[i]
                    )
                    for i, f in enumerate(frames)
                ],
                final_total=90,
            )
            for name in names
        ],
        notes="",
    )


@pytest.fixture
def fake_claude() -> FakeAnthropic:
    return FakeAnthropic(reading("Jack", "Usa"))


@pytest.fixture
def api(engine: Engine, tmp_path: Path, fake_claude: FakeAnthropic) -> Iterator[TestClient]:
    client: anthropic.Anthropic = fake_claude  # type: ignore[assignment]
    with TestClient(create_app(engine, tmp_path, client)) as test_client:
        yield test_client


def upload(api: TestClient, photo: bytes, name: str = "IMG_1.HEIC") -> dict[str, Any]:
    response = api.post("/api/photos", files={"file": (name, photo, "image/heic")})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def add_alias(api: TestClient, name: str, confirm: bool = False) -> None:
    assert api.post("/api/aliases", json={"name": name, "confirm": confirm}).status_code == 201


def test_upload_verifies_and_serves_photo(api: TestClient) -> None:
    add_alias(api, "Jack")
    body = upload(api, make_jpeg(taken=TAKEN))
    game = body["game"]
    assert body["duplicate"] is False
    assert game["status"] == "verified"
    assert game["total"] == 90
    assert game["scores"] == NINES_TOTALS
    assert game["played_on"] == "2024-08-26"
    assert game["captured_at"] == "2024-08-26T21:14:05"
    assert [row["name"] for row in game["rows"]] == ["Jack", "Usa"]
    assert [row["matches_alias"] for row in game["rows"]] == [True, False]
    image = api.get(f"/api/photos/{game['photo_id']}/image")
    assert image.headers["content-type"] == "image/jpeg"


def test_duplicate_upload_does_not_call_claude(api: TestClient, fake_claude: FakeAnthropic) -> None:
    photo = make_jpeg(taken=TAKEN)
    first = upload(api, photo)
    again = upload(api, photo)
    assert again["duplicate"] is True
    assert again["game"]["id"] == first["game"]["id"]
    assert len(fake_claude.calls) == 1


def test_not_an_image_is_rejected(api: TestClient) -> None:
    response = api.post("/api/photos", files={"file": ("x.heic", b"nope", "image/heic")})
    assert response.status_code == 422


def test_pick_row_and_save_alias(api: TestClient) -> None:
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    assert game["status"] == "needs_review"
    assert game["frames"] is None

    picked = api.post(
        f"/api/games/{game['id']}/pick-row", json={"row_index": 0, "save_alias": True}
    )
    assert picked.json()["status"] == "verified"
    assert picked.json()["name_on_board"] == "Jack"
    assert [a["name"] for a in api.get("/api/aliases").json()] == ["Jack"]


def test_confirm_name_waits_for_pick_row_even_after_edits(api: TestClient) -> None:
    add_alias(api, "Jack", confirm=True)
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    assert game["status"] == "needs_review"
    edited = api.patch(f"/api/games/{game['id']}", json={"played_on": "2024-08-27"}).json()
    assert edited["status"] == "needs_review"  # an unrelated edit doesn't confirm the row
    picked = api.post(f"/api/games/{game['id']}/pick-row", json={"row_index": 0}).json()
    assert picked["status"] == "verified"


def test_editing_rolls_rechecks_against_printed_totals(api: TestClient) -> None:
    add_alias(api, "Jack")
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    frames = [list(f) for f in NINES]
    frames[0] = ["8", "-"]
    edited = api.patch(f"/api/games/{game['id']}", json={"frames": frames}).json()
    assert edited["status"] == "needs_review"
    assert edited["review_reasons"][0] == "frame 1: board shows 9, rolls give 8"

    # The board itself was misread: fix the printed totals too, and it verifies again.
    printed = [8 + 9 * n for n in range(10)]
    fixed = api.patch(
        f"/api/games/{game['id']}", json={"printed_cumulative": printed, "printed_total": 89}
    ).json()
    assert fixed["status"] == "verified"
    assert fixed["total"] == 89


def test_missing_date_is_fixed_by_editing_it(api: TestClient) -> None:
    add_alias(api, "Jack")
    game = upload(api, make_jpeg())["game"]
    assert game["review_reasons"] == ["the photo has no capture date; enter the date"]
    fixed = api.patch(f"/api/games/{game['id']}", json={"played_on": "2023-01-02"}).json()
    assert fixed["status"] == "verified"


def test_skip_and_unskip(api: TestClient) -> None:
    add_alias(api, "Jack")
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    assert api.post(f"/api/games/{game['id']}/skip").json()["status"] == "skipped"
    assert api.get("/api/stats").json()["games_played"] == 0
    assert api.post(f"/api/games/{game['id']}/unskip").json()["status"] == "verified"


def test_retry_reads_the_photo_again(api: TestClient, fake_claude: FakeAnthropic) -> None:
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    add_alias(api, "Jack")
    assert api.post(f"/api/games/{game['id']}/retry").json()["status"] == "verified"
    assert len(fake_claude.calls) == 2
    assert api.post(f"/api/games/{game['id']}/retry").status_code == 409  # verified now


def test_manual_games(api: TestClient) -> None:
    body = {"played_on": "2025-01-01", "frames": [["X"]] * 9 + [["X", "X", "X"]]}
    created = api.post("/api/games", json=body)
    assert created.status_code == 201
    game = created.json()
    assert (game["status"], game["total"]) == ("manual", 300)
    assert (game["strikes"], game["spares"], game["open_frames"]) == (12, 0, 0)

    invalid = {"played_on": "2025-01-01", "frames": [["6", "5"]] + NINES[1:]}
    assert api.post("/api/games", json=invalid).status_code == 422
    unscorable = {"played_on": "2025-01-01", "frames": [["9", None]] + NINES[1:]}
    assert "fill in" in api.post("/api/games", json=unscorable).json()["detail"]

    assert api.post(f"/api/games/{game['id']}/trash").status_code == 200
    assert api.delete(f"/api/games/{game['id']}").status_code == 204
    assert api.get(f"/api/games/{game['id']}").status_code == 404


SPLIT_AND_FOUL = [
    {"frame": 0, "ball": 0, "kind": "split"},
    {"frame": 1, "ball": 0, "kind": "foul"},
]
OPENS: list[list[str | None]] = [["7", "2"], ["-", "9"]] + [["9", "-"]] * 8


def test_manual_games_keep_split_and_foul_marks(api: TestClient) -> None:
    body = {"played_on": "2025-01-01", "frames": OPENS, "marks": SPLIT_AND_FOUL}
    game = api.post("/api/games", json=body).json()
    assert (game["marks"], game["total"]) == (SPLIT_AND_FOUL, 90)  # marks don't change scoring

    foul_on_pins = {**body, "marks": [{"frame": 0, "ball": 0, "kind": "foul"}]}
    assert "a miss" in api.post("/api/games", json=foul_on_pins).json()["detail"]
    split_on_second = {**body, "marks": [{"frame": 0, "ball": 1, "kind": "split"}]}
    assert api.post("/api/games", json=split_on_second).status_code == 422

    # Editing the rolls drops marks that no longer fit; sent marks are checked.
    rolls = [["X"]] + OPENS[1:]
    edited = api.patch(f"/api/games/{game['id']}", json={"frames": rolls}).json()
    assert edited["marks"] == SPLIT_AND_FOUL[1:]
    bad = api.patch(f"/api/games/{game['id']}", json={"marks": SPLIT_AND_FOUL})
    assert bad.status_code == 422
    both = {"frames": OPENS, "marks": SPLIT_AND_FOUL * 2}
    twice = api.patch(f"/api/games/{game['id']}", json=both)
    assert twice.json()["marks"] == SPLIT_AND_FOUL


def test_switching_to_a_full_game_keeps_its_marks(api: TestClient) -> None:
    body = {"played_on": "2025-01-01", "kind": "score_only", "score": 90}
    game = api.post("/api/games", json=body).json()
    with_marks = {"frames": OPENS, "marks": SPLIT_AND_FOUL}
    full = api.post(f"/api/games/{game['id']}/full", json=with_marks).json()
    assert full["marks"] == SPLIT_AND_FOUL


def test_trash_hides_a_game_until_restored(api: TestClient) -> None:
    add_alias(api, "Jack")
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    trashed = api.post(f"/api/games/{game['id']}/trash").json()
    trashed_at = datetime.fromisoformat(trashed["trashed_at"])
    assert datetime.fromisoformat(trashed["deletes_at"]) - trashed_at == timedelta(days=30)
    assert trashed["status"] == "verified"  # kept for the restore

    assert api.get("/api/games").json() == []
    assert api.get("/api/stats").json()["games_played"] == 0
    assert [g["id"] for g in api.get("/api/trash").json()] == [game["id"]]
    assert api.get(f"/api/games/{game['id']}").status_code == 200  # still viewable
    edit = api.patch(f"/api/games/{game['id']}", json={"played_on": "2024-01-01"})
    assert edit.status_code == 409
    assert api.post(f"/api/games/{game['id']}/skip").status_code == 409
    assert api.post(f"/api/games/{game['id']}/trash").status_code == 409  # already there

    restored = api.post(f"/api/games/{game['id']}/restore").json()
    assert (restored["status"], restored["trashed_at"], restored["deletes_at"]) == (
        "verified",
        None,
        None,
    )
    assert api.get("/api/trash").json() == []
    assert api.get("/api/stats").json()["games_played"] == 1
    assert api.post(f"/api/games/{game['id']}/restore").status_code == 409


def test_delete_forever_removes_the_photo_and_readings(
    api: TestClient, tmp_path: Path, fake_claude: FakeAnthropic
) -> None:
    photo = make_jpeg(taken=TAKEN)
    game = upload(api, photo)["game"]
    assert api.delete(f"/api/games/{game['id']}").status_code == 409  # trash it first
    stored = list((tmp_path / "photos").iterdir())
    assert len(stored) == 1

    api.post(f"/api/games/{game['id']}/trash")
    assert api.delete(f"/api/games/{game['id']}").status_code == 204
    assert api.get(f"/api/games/{game['id']}").status_code == 404
    assert api.get(f"/api/photos/{game['photo_id']}/image").status_code == 404
    assert not stored[0].exists()

    again = upload(api, photo)  # no longer a duplicate: read as a new photo
    assert again["duplicate"] is False
    assert len(fake_claude.calls) == 2


def test_trash_empties_itself_after_30_days(api: TestClient, engine: Engine) -> None:
    body = {"played_on": "2025-01-01", "frames": NINES}
    kept, expired = (api.post("/api/games", json=body).json() for _ in range(2))
    now = datetime.now(UTC)
    with Session(engine) as session:
        for game_id, days_ago in ((kept["id"], 29), (expired["id"], 30)):
            game = session.get(Game, game_id)
            assert game is not None
            move_to_trash(game, now - timedelta(days=days_ago))
            session.add(game)
        session.commit()
        assert purge_trash(session, Path("unused"), now) == 1
    assert [g["id"] for g in api.get("/api/trash").json()] == [kept["id"]]
    assert api.get(f"/api/games/{expired['id']}").status_code == 404


def test_aliases(api: TestClient) -> None:
    add_alias(api, "Jack 1")
    assert api.post("/api/aliases", json={"name": "JACK1"}).status_code == 409
    assert api.post("/api/aliases", json={"name": "  "}).status_code == 422
    alias = api.get("/api/aliases").json()[0]
    assert api.patch(f"/api/aliases/{alias['id']}", json={"confirm": True}).json()["confirm"]
    assert api.delete(f"/api/aliases/{alias['id']}").status_code == 204
    assert api.get("/api/aliases").json() == []


def test_stats_follow_play_order_and_editable_dates(api: TestClient) -> None:
    for day, frames in (("2025-03-01", [["X"]] * 9 + [["X", "X", "X"]]), ("2025-02-01", NINES)):
        api.post("/api/games", json={"played_on": day, "frames": frames})
    stats = api.get("/api/stats").json()
    assert (stats["games_played"], stats["average"], stats["high"], stats["low"]) == (
        2,
        195,
        300,
        90,
    )
    assert [p["total"] for p in stats["trend"]] == [90, 300]
    assert [p["rolling_average"] for p in stats["trend"]] == [90, 195]

    first_game = stats["trend"][0]["game_id"]
    api.patch(f"/api/games/{first_game}", json={"played_on": "2025-04-01"})
    assert [p["total"] for p in api.get("/api/stats").json()["trend"]] == [300, 90]


def test_list_games_by_status(api: TestClient) -> None:
    add_alias(api, "Jack")
    upload(api, make_jpeg((1, 2, 3), TAKEN), "a")
    upload(api, make_jpeg((9, 9, 9)), "b")  # no date -> review
    assert [g["photo_name"] for g in api.get("/api/games?status=needs_review").json()] == ["b"]
    assert len(api.get("/api/games").json()) == 2


def test_games_include_counts(api: TestClient) -> None:
    spares = [["5", "/"]] * 9 + [["5", "/", "5"]]
    api.post("/api/games", json={"played_on": "2025-01-01", "frames": spares})
    api.post("/api/games", json={"played_on": "2025-01-02", "frames": NINES})
    games = api.get("/api/games").json()
    assert [(g["strikes"], g["spares"], g["open_frames"]) for g in games] == [
        (0, 10, 0),
        (0, 0, 10),
    ]


@pytest.mark.parametrize(
    "fake_claude", [FakeAnthropic(reading("Jack", frames=[["9", None]] + NINES[1:]))]
)
def test_unscorable_games_have_no_counts(api: TestClient) -> None:
    add_alias(api, "Jack")
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    assert game["total"] is None
    assert (game["strikes"], game["spares"], game["open_frames"]) == (None, None, None)


def test_root_redirects_to_api_docs(api: TestClient) -> None:
    response = api.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/docs"


def test_rematch_after_adding_alias(api: TestClient) -> None:
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    assert game["status"] == "needs_review"
    assert api.post("/api/games/rematch").json() == []
    add_alias(api, "Jack")
    changed = api.post("/api/games/rematch").json()
    assert [(g["id"], g["status"]) for g in changed] == [(game["id"], "verified")]


def test_score_only_manual_games(api: TestClient) -> None:
    body = {"played_on": "2025-01-01", "kind": "score_only", "score": 187}
    game = api.post("/api/games", json=body).json()
    assert (game["status"], game["kind"], game["total"]) == ("manual", "score_only", 187)
    assert (game["strikes"], game["spares"], game["open_frames"]) == (None, None, None)
    assert game["scores"] is None

    for bad in ({**body, "score": 301}, {**body, "score": None}, {**body, "frames": NINES}):
        assert api.post("/api/games", json=bad).status_code == 422
    assert api.post("/api/games", json={"played_on": "2025-01-01"}).status_code == 422

    edited = api.patch(f"/api/games/{game['id']}", json={"score": 190}).json()
    assert edited["total"] == 190
    assert api.patch(f"/api/games/{game['id']}", json={"frames": NINES}).status_code == 409
    # Back to a full game: a hand-entered one needs its rolls.
    assert api.post(f"/api/games/{game['id']}/full", json={}).status_code == 409
    full = api.post(f"/api/games/{game['id']}/full", json={"frames": NINES}).json()
    assert (full["kind"], full["total"], full["strikes"]) == ("full", 90, 0)


def test_stats_count_score_only_games_towards_scores_only(api: TestClient) -> None:
    api.post("/api/games", json={"played_on": "2025-01-01", "frames": NINES})
    score_only = {"played_on": "2025-01-02", "kind": "score_only", "score": 210}
    api.post("/api/games", json=score_only)
    stats = api.get("/api/stats").json()
    assert (stats["games_played"], stats["full_games"]) == (2, 1)
    assert (stats["average"], stats["high"], stats["low"]) == (150, 210, 90)
    assert (stats["open_frames"], stats["frames"], stats["open_rate"]) == (10, 10, 1)
    assert [(p["total"], p["score_only"]) for p in stats["trend"]] == [(90, False), (210, True)]
    assert [p["rolling_average"] for p in stats["trend"]] == [90, 150]


@pytest.mark.parametrize(
    "fake_claude", [FakeAnthropic(reading("Jack", frames=[["9", None]] + NINES[1:]))]
)
def test_unreadable_photo_game_can_keep_its_score(api: TestClient) -> None:
    add_alias(api, "Jack")
    game = upload(api, make_jpeg(taken=TAKEN))["game"]
    assert (game["status"], game["total"], game["printed_total"]) == ("needs_review", None, 90)
    game = api.post(f"/api/games/{game['id']}/skip").json()

    kept = api.post(f"/api/games/{game['id']}/score-only", json={"score": 90}).json()
    assert (kept["status"], kept["kind"], kept["total"]) == ("verified", "score_only", 90)
    assert kept["frames"] == [["9", None]] + NINES[1:]  # kept, to switch back
    assert api.get("/api/stats").json()["games_played"] == 1
    assert api.post(f"/api/games/{game['id']}/pick-row", json={"row_index": 0}).status_code == 409
    assert api.post(f"/api/games/{game['id']}/retry").status_code == 409
    bad = api.post(f"/api/games/{game['id']}/score-only", json={"score": -1})
    assert bad.status_code == 422

    back = api.post(f"/api/games/{game['id']}/full", json={}).json()
    assert (back["kind"], back["status"], back["total"]) == ("full", "needs_review", None)
    assert api.get("/api/stats").json()["games_played"] == 0
