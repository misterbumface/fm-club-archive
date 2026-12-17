"""FM's own replays of the matches the papers write about (plan version 2, reviewed 14 Dec 2026)."""

import json
import os
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.models import world
from app.services import fact_check, match_replays
from app.services.story_leads import Lead
from config import ArchiveSettings
from tests.test_story_leads_now import SCORER, _season
from tests.test_world_pages import CHELSEA, LIVERPOOL, app, small_world  # noqa: F401

UNTIL = date(2063, 9, 3)
CAREER = "Test Career"


@pytest.fixture()
def tool(tmp_path, monkeypatch):
    """A tool folder with a launcher, and the archive's settings naming it."""
    folder = tmp_path / "matchlab"
    folder.mkdir()
    launcher = folder / "matchlab"
    launcher.write_text("#!/bin/sh\nexit 0\n")
    launcher.chmod(0o755)
    monkeypatch.setattr(match_replays, "read_archive_settings",
                        lambda _folder: ArchiveSettings(matchlab_dir=str(folder), save_file="Test Career - loxal.fm"))
    monkeypatch.setattr(match_replays, "ARCHIVE_DIR", tmp_path / CAREER)
    return folder


def _fixture(small_world, fixture_id=15):
    with small_world.connect() as c:
        return dict(c.exec_driver_sql(f"select id, date, home_uid, away_uid from fixtures where id = {fixture_id}").mappings().first())


def _answer(small_world, status="accepted", **extra):
    f = _fixture(small_world)
    answer = {"request_id": "r1", "career": CAREER, "fixture": f["id"], "date": str(f["date"]), "home_uid": f["home_uid"],
              "away_uid": f["away_uid"], "status": status, "reason": "score, scorers and minutes agree" if status == "accepted" else "score differs",
              "store_key": 891028, "entry_sha256": "e" * 64, "pkm_sha256": "p" * 64, "converter": "matchlab 2", "game": "FM24",
              "seed": 7, "pitch": {"length_m": 105.0, "width_m": 68.0, "second_half_kickoff_tick": 11000}, "answered": "2026-12-14T09:00:00"}
    if status == "accepted":
        answer["facts"] = {
            "team_xg": [0.4, 1.9],
            "goals_without_shot_row": {"home": 0, "away": 0},
            "shots": [
                {"seq": 10, "minute": 20, "added": 0, "side": 0, "uid": None, "outcome": "saved", "xg": 0.35, "xg_ambiguous": False,
                 "header_likely": False, "clear_cut": True, "along_m": 95.0, "left_m": 2.0, "distance_m": 10.2,
                 "assist_uid": None, "assist_confidence": None, "assist_reason": None},
                {"seq": 20, "minute": 44, "added": 0, "side": 1, "uid": SCORER, "outcome": "saved", "xg": None, "xg_ambiguous": True,
                 "xg_group": 1, "xg_group_total": 0.8,
                 "header_likely": False, "clear_cut": False, "along_m": 99.0, "left_m": 1.0, "distance_m": 6.0,
                 "assist_uid": None, "assist_confidence": None, "assist_reason": None},
                {"seq": 21, "minute": 45, "added": 1, "side": 1, "uid": SCORER, "outcome": "goal", "xg": None, "xg_ambiguous": True,
                 "xg_group": 1, "xg_group_total": 0.8,
                 "header_likely": True, "clear_cut": False, "along_m": 100.0, "left_m": -1.0, "distance_m": 5.2,
                 "assist_uid": None, "assist_confidence": None, "assist_reason": "rebound of the scorer's own shot"},
            ],
            "goals": [{"seq": 21, "minute": 45, "added": 1, "side": 1, "scorer_uid": SCORER, "xg": None, "xg_ambiguous": True,
                       "xg_group": 1, "xg_group_total": 0.8,
                       "distance_m": 5.2, "header_likely": True, "assist_uid": None, "assist_confidence": None,
                       "delivery": {"kind": "cross", "from_uid": SCORER, "from_along_m": 90.0, "from_left_m": 30.0, "seconds_before": 2.0},
                       "rebound": {"kind": "second_phase", "seq": 20, "uid": SCORER, "outcome": "saved", "seconds_before": 1.0},
                       "set_piece": "corner",
                       "move": {"passes": 3, "players": [SCORER], "started_along_m": 60.0, "seconds": 12.0}}],
        }
    answer.update(extra)
    return answer


def _status(small_world):
    with small_world.connect() as c:
        return match_replays.known_status(c, 15)


def test_an_accepted_replay_is_kept_and_never_replaced_by_a_failed_attempt(small_world, tool):
    _season(small_world)
    assert match_replays.keep_answer(_answer(small_world)) == "accepted"
    with small_world.connect() as c:
        replay = c.exec_driver_sql("select * from match_replays").mappings().one()
        assert (replay["status"], replay["store_key"], replay["home_xg"], replay["converter"]) == ("accepted", 891028, 0.4, "matchlab 2")
        assert replay["goals"] and c.exec_driver_sql("select count(*) from match_replay_shots").scalar() == 3
    assert match_replays.keep_answer(_answer(small_world, "rejected")) == "accepted"
    assert _status(small_world) == "accepted"
    assert match_replays.keep_answer(_answer(small_world, "unavailable", retry=True)) == "unavailable"
    assert _status(small_world) == "accepted"


def test_a_match_with_no_replay_body_is_not_asked_for_again(small_world, tool):
    _season(small_world)
    assert match_replays.keep_answer(_answer(small_world, "unavailable", retry=True)) == "unavailable"
    assert _status(small_world) is None
    assert match_replays.keep_answer(_answer(small_world, "unavailable", retry=False)) == "no_replay"
    assert _status(small_world) == "no_replay"


def test_an_answer_for_another_career_or_another_game_is_not_kept(small_world, tool):
    _season(small_world)
    assert match_replays.keep_answer(_answer(small_world, career="Another Career")) == "unavailable"
    assert match_replays.keep_answer(_answer(small_world, date="2063-01-01")) == "unavailable"
    assert _status(small_world) is None
    assert match_replays.keep_answer(_answer(small_world, "rejected")) == "rejected"
    with small_world.connect() as c:
        assert c.exec_driver_sql("select count(*) from match_replay_shots").scalar() == 0


def test_the_notebook_gives_the_build_up_and_never_an_unproven_xg_split(small_world, tool):
    _season(small_world)
    match_replays.keep_answer(_answer(small_world))
    with small_world.connect() as c:
        facts = match_replays.notebook_facts(c, 15)
    goal = facts["goals"][0]
    assert goal["scorer"] == "Sam Scorer" and goal["minute"] == "45+1" and goal["header"] == "likely"
    assert "xg" not in goal and goal["chance_xg"].startswith("0.8 for 2 attempts")
    assert goal["delivery"] == {"kind": "cross from the wing", "by": "Sam Scorer", "from_the": "left", "metres_from_goal_line": 15,
                                "seconds_before_shot": 2.0}
    assert goal["move"] == {"passes": 3, "seconds": 12.0, "passers_involved_unordered": ["Sam Scorer"],
                            "first_recorded_action": "opposition half"}
    # a save, then the team kept the ball and crossed it (Slovakia 7-0 San Marino): not a rebound
    assert "rebound" not in goal and goal["after_a_save"]["after"] == "a save" and goal["from_a"] == "corner"
    # the saved attempt shares the group with the goal: the best chance not scored is the home side's 0.35
    assert facts["best_chance_not_scored"]["xg"] == 0.35
    assert "never give one attempt its own value" in facts["how_to_use"] and "qualifier" in facts["how_to_use"]
    with small_world.connect() as c:
        assert match_replays.notebook_facts(c, 9) is None
    # the ball came straight from the save: a rebound, and no delivery
    answer = _answer(small_world)
    answer["facts"]["goals"][0].update(rebound={"kind": "direct", "seq": 20, "uid": SCORER, "outcome": "saved", "seconds_before": 1.0},
                                       delivery=None)
    match_replays.keep_answer(answer)
    with small_world.connect() as c:
        goal = match_replays.notebook_facts(c, 15)["goals"][0]
    assert goal["rebound"] == {"after": "a save", "from_a_shot_by": "Sam Scorer"} and "delivery" not in goal and "after_a_save" not in goal


def test_a_goal_with_its_own_xg_gives_it_and_a_group_never_splits(small_world, tool):
    """Store key 884843: two attempts 3 ticks apart share one xG change; the goal 70 minutes later has its own."""
    _season(small_world)
    answer = _answer(small_world)
    goal = answer["facts"]["goals"][0]
    goal.update(xg=0.43, xg_ambiguous=False, xg_group=None, xg_group_total=None, rebound=None)
    answer["facts"]["shots"][2].update(xg=0.43, xg_ambiguous=False, xg_group=None, xg_group_total=None)
    match_replays.keep_answer(answer)
    with small_world.connect() as c:
        goal = match_replays.notebook_facts(c, 15)["goals"][0]
        stored = c.exec_driver_sql("select seq, xg, xg_group, xg_group_total from match_replay_shots order by seq").fetchall()
    assert goal["xg"] == 0.43 and "chance_xg" not in goal
    assert [tuple(r) for r in stored] == [(10, 0.35, None, None), (20, None, 1, 0.8), (21, 0.43, None, None)]


def test_team_xg_is_kept_at_full_precision_and_rounded_only_for_the_notebook(small_world, tool):
    """Key 891261: Fortuna Sittard's verified 1.692969 (players' engine totals, with a late unassigned change)."""
    _season(small_world)
    answer = _answer(small_world)
    answer["facts"]["team_xg"] = [0.404999, 1.692969]
    match_replays.keep_answer(answer)
    with small_world.connect() as c:
        stored = c.exec_driver_sql("select home_xg, away_xg from match_replays where fixture_id = 15").fetchone()
        shown = match_replays.notebook_facts(c, 15)["expected_goals"]
    assert tuple(stored) == (0.404999, 1.692969) and sorted(shown.values()) == [0.4, 1.69]


def test_the_checker_never_takes_a_likely_header_from_the_replay_as_proven(small_world, tool):
    _season(small_world)
    with small_world.begin() as c:
        c.execute(world.WorldMatchShot.__table__.insert(), [
            {"fixture_id": 15, "side": 1, "seq": 0, "person_uid": SCORER, "minute": 45, "second": 30, "outcome": "goal",
             "across": 0.5, "height": 0.1, "kind": None, "as_of": UNTIL}])
    claim = {"sentence": "S.", "kind": "goal_kind", "player": "Sam Scorer"}
    with small_world.connect() as c:
        assert fact_check.Checker(c, UNTIL, {"id": 15}).check({**claim, "shot": "header"}).verdict == "unknown"
    match_replays.keep_answer(_answer(small_world))
    with small_world.connect() as c:
        checker = fact_check.Checker(c, UNTIL, {"id": 15})
        # the replay's header is an inference: the notebook asks for a qualifier, and the checker proves nothing with it
        assert checker.check({**claim, "shot": "header"}).verdict == "unknown"
        assert checker.check({**claim, "shot": "volley"}).verdict == "unknown"


def _lead(small_world, fixture_id=15):
    f = _fixture(small_world, fixture_id)
    return Lead("match_report", "H", f["date"], 1.0, refs=[f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}", f"club:{CHELSEA}"])


def test_a_cycle_asks_once_per_match_and_keeps_the_answers(small_world, tool, monkeypatch):
    _season(small_world)
    started = []

    def fake_serve(args, **kwargs):
        exchange = Path(args[args.index("--exchange") + 1])
        started.append(args)
        for path in (exchange / "requests").glob("*.json"):
            req = json.loads(path.read_text())
            answer = _answer(small_world, request_id=req["request_id"])
            assert (req["career"], req["save"], req["fixture"]) == (CAREER, "Test Career - loxal", 15)
            (exchange / "results").mkdir(exist_ok=True)
            (exchange / "results" / path.name).write_text(json.dumps(answer))
            path.unlink()

    monkeypatch.setattr(match_replays.subprocess, "Popen", fake_serve)
    counts = match_replays.prepare([_lead(small_world), _lead(small_world)], UNTIL, wait=5)
    assert counts["asked"] == 1 and counts["accepted"] == 1 and counts["late"] == 0 and len(started) == 1
    assert _status(small_world) == "accepted"
    # an accepted match is not asked for again
    assert match_replays.prepare([_lead(small_world)], UNTIL, wait=5)["asked"] == 0 and len(started) == 1


def test_a_late_answer_is_kept_at_the_next_cycle(small_world, tool, monkeypatch):
    _season(small_world)
    monkeypatch.setattr(match_replays.subprocess, "Popen", lambda *a, **k: None)
    counts = match_replays.prepare([_lead(small_world)], UNTIL, wait=0)
    assert counts["asked"] == 1 and counts["late"] == 1 and _status(small_world) is None
    request = next((tool / "exchange" / "requests").glob("*.json"))
    req = json.loads(request.read_text())
    (tool / "exchange" / "results").mkdir()
    (tool / "exchange" / "results" / request.name).write_text(json.dumps(_answer(small_world, request_id=req["request_id"])))
    assert match_replays.prepare([], UNTIL, wait=0)["asked"] == 0
    assert _status(small_world) == "accepted" and match_replays._asked() == {}


def test_an_answer_this_archive_did_not_ask_for_is_never_kept(small_world, tool, monkeypatch):
    """A copy of the career (same name) or an older request left answers in the shared folder."""
    _season(small_world)
    monkeypatch.setattr(match_replays.subprocess, "Popen", lambda *a, **k: None)
    results = tool / "exchange" / "results"
    results.mkdir(parents=True)
    name = f"{match_replays.career_slug()}__15.json"
    (results / name).write_text(json.dumps(_answer(small_world, request_id="someone else's")))
    assert match_replays.prepare([], UNTIL, wait=0)["asked"] == 0 and _status(small_world) is None
    # asked now: the old answer in the folder does not carry this request's id, so it is not taken as the answer
    counts = match_replays.prepare([_lead(small_world)], UNTIL, wait=0)
    assert counts["asked"] == 1 and counts["late"] == 1 and _status(small_world) is None
    match_replays.prepare([], UNTIL, wait=0)
    assert _status(small_world) is None and name in match_replays._asked()


def test_an_answer_read_during_the_wait_is_the_one_with_this_request_id(small_world, tool, monkeypatch):
    """The answer file is read once and kept only with this request's id: an old answer in its place is not kept."""
    _season(small_world)
    results = tool / "exchange" / "results"
    results.mkdir(parents=True)
    name = f"{match_replays.career_slug()}__15.json"

    def serve(*_args, **_kwargs):  # the tool answers a different request under the same file name
        (results / name).write_text(json.dumps(_answer(small_world, request_id="an older request")))

    monkeypatch.setattr(match_replays.subprocess, "Popen", serve)
    counts = match_replays.prepare([_lead(small_world)], UNTIL, wait=1)
    assert counts["asked"] == 1 and counts["late"] == 1 and counts["accepted"] == 0 and _status(small_world) is None

    def answer(*_args, **_kwargs):
        req = json.loads(next((tool / "exchange" / "requests").glob("*.json")).read_text())
        (results / name).write_text(json.dumps(_answer(small_world, request_id=req["request_id"])))

    monkeypatch.setattr(match_replays.subprocess, "Popen", answer)
    match_replays._set_setting(match_replays.ASKED_KEY, {})
    assert match_replays.prepare([_lead(small_world)], UNTIL, wait=5)["accepted"] == 1 and _status(small_world) == "accepted"


def test_a_failed_import_leaves_no_snapshot(app, tool, tmp_path, monkeypatch):
    from app.services import save_jobs, save_import
    save = tmp_path / "v1.fm"
    save.write_bytes(b"1")

    def broken(*_args, **_kwargs):
        raise RuntimeError("bad save")

    monkeypatch.setattr(save_import, "import_save", broken)
    with pytest.raises(RuntimeError):
        save_jobs._import(save, False, lambda _text: None)
    assert list((tool / "capture" / "snapshots").iterdir()) == []


def test_a_match_still_to_come_is_not_asked_for(small_world, tool, monkeypatch):
    _season(small_world)
    monkeypatch.setattr(match_replays.subprocess, "Popen", lambda *a, **k: pytest.fail("no request expected"))
    before = date.fromisoformat(str(_fixture(small_world)["date"])) - timedelta(days=1)
    assert match_replays.prepare([_lead(small_world)], before, wait=0)["asked"] == 0


def test_without_the_tool_nothing_happens(small_world, monkeypatch, tmp_path):
    monkeypatch.setattr(match_replays, "read_archive_settings", lambda _folder: ArchiveSettings())
    _season(small_world)
    assert match_replays.prepare([_lead(small_world)], UNTIL)["asked"] == 0
    save = tmp_path / "a.fm"
    save.write_bytes(b"x")
    assert match_replays.snapshot_save(save) is None
    assert match_replays.capture_after_import(save, snapshot=None) is None


def test_the_capture_reads_the_snapshot_the_import_read_and_a_failed_one_is_tried_again(app, tool, tmp_path):
    first, second = tmp_path / "v1.fm", tmp_path / "v2.fm"
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    launcher = tool / "matchlab"
    launcher.write_text("#!/bin/sh\necho broken >&2\nexit 1\n")
    snap1 = match_replays.snapshot_save(first)
    assert Path(snap1["snapshot"]).read_bytes() == b"1" and Path(snap1["snapshot"]).parent == tool / "capture" / "snapshots"
    assert match_replays.capture_after_import(first, snapshot=snap1) == "match store not kept (1 to try again)"
    assert [p["snapshot"] for p in match_replays._pending()] == [snap1["snapshot"]]
    first.write_bytes(b"FM saved again")  # the retry still reads the bytes that were imported
    launcher.write_text('#!/bin/sh\necho "$@" >> "$(dirname "$0")/calls"\nexit 0\n')
    snap2 = match_replays.snapshot_save(second)
    assert match_replays.capture_after_import(second, snapshot=snap2) is None
    calls = [c.split() for c in (tool / "calls").read_text().splitlines()]
    assert [(c[c.index("--save-name") + 1], c[-1]) for c in calls] == [("v1.fm", snap1["snapshot"]), ("v2.fm", snap2["snapshot"])]
    assert match_replays._pending() == [] and not Path(snap1["snapshot"]).exists() and not Path(snap2["snapshot"]).exists()


def test_a_save_that_changed_during_the_import_is_not_captured(app, tool, tmp_path):
    save = tmp_path / "v1.fm"
    save.write_bytes(b"1")
    launcher = tool / "matchlab"
    launcher.write_text('#!/bin/sh\necho "$@" >> "$(dirname "$0")/calls"\nexit 0\n')
    snap = match_replays.snapshot_save(save)
    save.write_bytes(b"FM saved over it")
    os.utime(save, (5, 5))
    assert match_replays.capture_after_import(save, snapshot=snap) == "match store not kept: the save changed during the import"
    assert not (tool / "calls").exists() and not Path(snap["snapshot"]).exists() and match_replays._pending() == []
    # a failed capture whose snapshot has gone is dropped, not tried for ever
    match_replays._set_pending([{"save": str(save), "snapshot": str(tmp_path / "gone.fm"), "identity": [1, 1, 1], "why": "x", "at": "t"}])
    assert match_replays.capture_after_import(save, snapshot=None) == "match store not kept (no snapshot of the save)"
    assert match_replays._pending() == []


def test_before_the_tables_exist_the_notebook_and_the_checker_go_on_without_replays(small_world, tool):
    _season(small_world)
    with small_world.begin() as c:
        c.exec_driver_sql("drop table match_replay_shots")
        c.exec_driver_sql("drop table match_replays")
    with small_world.connect() as c:
        assert match_replays.notebook_facts(c, 15) is None
        assert fact_check.Checker(c, UNTIL, {"id": 15}).check(
            {"sentence": "S.", "kind": "goal_kind", "player": "Sam Scorer", "shot": "header"}).verdict == "unknown"
    match_replays.ensure_tables()
    assert match_replays.keep_answer(_answer(small_world)) == "accepted"


def _commentary(fixture_id=15, version="commentary 0.8"):
    return {"format": "fm-archive-commentary/1", "version": version, "seed": 7, "fixture_id": fixture_id, "home": "Chelsea",
            "away": "Liverpool", "score": [2, 0], "penalties": None, "aggregate": None, "checks": [],
            "entries": [{"order": 0, "minute": "Pre", "period": "pre_match", "kind": "build_up", "side": None, "score": [0, 0],
                         "penalties": None, "text": "Chelsea line up in a 4-3-3."},
                        {"order": 1, "minute": "10'", "period": "first_half", "kind": "goal", "side": 0, "score": [1, 0],
                         "penalties": None, "text": "GOAL! Chelsea 1-0 Liverpool."}]}


def test_an_accepted_answer_keeps_its_commentary_for_the_match_page(small_world, tool):
    _season(small_world)
    match_replays.keep_answer(_answer(small_world, commentary=_commentary()))
    with small_world.connect() as c:
        shown = match_replays.commentary(c, 15)
        assert shown["version"] == "commentary 0.8" and shown["score"] == [2, 0]
        assert [e["kind"] for e in shown["entries"]] == ["build_up", "goal"]
    # a newer answer replaces it; a failed attempt leaves the accepted replay and its commentary alone
    match_replays.keep_answer(_answer(small_world, commentary=_commentary(version="commentary 0.9")))
    match_replays.keep_answer(_answer(small_world, "rejected"))
    with small_world.connect() as c:
        assert match_replays.commentary(c, 15)["version"] == "commentary 0.9"
        assert c.exec_driver_sql("select count(*) from match_commentary").scalar() == 1
    # an answer without commentary, or with one for another match or format, keeps the replay and no commentary
    for bad in (None, _commentary(fixture_id=9), dict(_commentary(), format="other/1")):
        match_replays.keep_answer(_answer(small_world, commentary=bad, commentary_error="refused" if bad is None else None))
        with small_world.connect() as c:
            assert _status(small_world) == "accepted" and match_replays.commentary(c, 15) is None


def test_a_rejected_replay_shows_no_commentary(small_world, tool):
    _season(small_world)
    match_replays.keep_answer(_answer(small_world, "rejected", commentary=_commentary()))
    with small_world.connect() as c:
        assert match_replays.commentary(c, 15) is None
        assert c.exec_driver_sql("select count(*) from match_commentary").scalar() == 0


def test_the_followed_clubs_senior_matches_since_the_last_cycle_are_asked_for(small_world, tool, monkeypatch):
    """Georgina's coverage (14 Dec 2026): every senior match of the followed club, not only the stories' matches."""
    _season(small_world)
    from app.services import story_leads
    monkeypatch.setattr(story_leads, "followed_clubs", lambda: (CHELSEA,))
    with small_world.connect() as c:
        covered = match_replays.covered_fixtures(c, date(2063, 8, 15), UNTIL)
        # Chelsea's games of 17, 24 and 31 August; not 10 August (before the last cycle), not other clubs' games
        assert [str(f["date"]) for f in covered] == ["2063-08-17", "2063-08-24", "2063-08-31"]
        assert all(CHELSEA in (f["home_uid"], f["away_uid"]) for f in covered)
        assert match_replays.covered_fixtures(c, None, UNTIL) == []
    monkeypatch.setattr(match_replays.subprocess, "Popen", lambda *a, **k: None)
    counts = match_replays.prepare([], UNTIL, wait=0, since=date(2063, 8, 15))
    assert counts["asked"] == 3
    requests = sorted(p.name for p in (tool / "exchange" / "requests").glob("*.json"))
    assert len(requests) == 3
    # an accepted one is not asked for again
    monkeypatch.setattr(story_leads, "followed_clubs", lambda: ())
    assert match_replays.prepare([], UNTIL, wait=0, since=date(2063, 8, 15))["asked"] == 0


def test_a_youth_team_of_the_followed_club_is_not_covered(small_world, tool, monkeypatch):
    _season(small_world)
    from app.services import story_leads
    monkeypatch.setattr(story_leads, "followed_clubs", lambda: (CHELSEA,))
    with small_world.begin() as c:
        c.execute(world.WorldTeam.__table__.update().where(world.WorldTeam.__table__.c.fm_uid == CHELSEA).values(age_limit=21))
        c.execute(world.WorldTeam.__table__.update().where(world.WorldTeam.__table__.c.fm_uid == 2000292640).values(reputation=1))
    with small_world.connect() as c:
        assert match_replays.covered_fixtures(c, date(2063, 8, 15), UNTIL) == []


def test_the_editors_best_unprinted_matches_are_asked_for_and_youth_never(small_world, tool, monkeypatch):
    """A final or a derby no paper had room for still gets its replay, for the match page (the curator, 14 Dec 2026)."""
    _season(small_world)
    with small_world.connect() as c:
        games = c.exec_driver_sql("select id, date, home_uid, away_uid from fixtures where home_goals is not null "
                                  "and date >= '2063-08-01' order by date, id").mappings().all()
    def lead(f, score):
        return Lead("match_report", "H", f["date"], score, refs=[f"match:{f['date']}:{f['home_uid']}:{f['away_uid']}"])
    printed = [lead(games[0], 5.0)]
    candidates = printed + [lead(g, 1.0 + k) for k, g in enumerate(games[1:])]
    with small_world.connect() as c:
        picked = match_replays.important_unprinted(c, candidates, printed, UNTIL)
        assert games[0]["id"] not in [f["id"] for f in picked]  # printed: asked for anyway as a story match
        assert [f["id"] for f in picked] == [g["id"] for g in reversed(games[1:])][:match_replays.EXTRA_MATCHES]
    with small_world.begin() as c:  # a youth team's match is never asked for
        c.execute(world.WorldTeam.__table__.update().where(world.WorldTeam.__table__.c.fm_uid == games[-1]["home_uid"]).values(age_limit=19))
    with small_world.connect() as c:
        assert all(games[-1]["home_uid"] not in (f["home_uid"], f["away_uid"])
                   for f in match_replays.important_unprinted(c, candidates, printed, UNTIL))
    monkeypatch.setattr(match_replays.subprocess, "Popen", lambda *a, **k: None)
    counts = match_replays.prepare(printed, UNTIL, wait=0, candidates=candidates)
    assert counts["asked"] == 1 + len(match_replays.important_unprinted(small_world.connect(), candidates, printed, UNTIL))


def test_a_cross_is_told_as_a_viewer_saw_it():
    """Roseiro to Greberg (2 Nov 2064): the game counts it as a cross, its text says he fed the ball through."""
    words = match_replays.delivery_words
    assert words({"kind": "cross", "from_along_m": 78.5, "from_left_m": 20.8}, 105.0) == "ball into the area"
    assert words({"kind": "cross", "from_along_m": 80.0, "from_left_m": -30.0}, 105.0) == "cross from the wing"
    assert words({"kind": "cross", "from_along_m": 99.0, "from_left_m": 15.0}, 105.0) == "cross from near the byline"
    assert words({"kind": "pass", "from_along_m": 80.0, "from_left_m": 0.0}, 105.0) == "pass"

def test_recorded_passers_preserve_repeated_touches(small_world, tool):
    _season(small_world)
    answer = _answer(small_world)
    answer["facts"]["goals"][0]["move"]["passers_in_order"] = [SCORER] * 3
    match_replays.keep_answer(answer)
    with small_world.connect() as conn:
        move = match_replays.notebook_facts(conn, 15)["goals"][0]["move"]
    assert move["passers_in_order"] == ["Sam Scorer"] * 3
    assert "passers_involved_unordered" not in move


def test_text_worker_checks_source_and_skips_complete_matches(small_world, tool, monkeypatch):
    from types import SimpleNamespace
    from app.services import match_text
    _season(small_world)

    match_replays.ensure_tables()
    f = _fixture(small_world)
    folder = tool / "capture" / "careers" / match_replays.career_slug()
    folder.mkdir(parents=True)
    entry = dict(date=str(f["date"]), home=f["home_uid"], away=f["away_uid"], has_body=True, sha256="e"*64)
    (folder / "index.jsonl").write_text(json.dumps(entry) + "\n{")
    job, = match_text.candidates(tool)
    answer = _answer(small_world)
    with small_world.connect() as conn:
        score = list(conn.exec_driver_sql("select home_goals,away_goals from fixtures where id=15").first())
    answer["commentary"] = dict(fixture_id=15, score=score, format=match_replays.COMMENTARY_FORMAT,
                                entries=[{"text": "Kick-off"}], checks=[])
    answer["starters"] = [list(range(1, 12)), list(range(12, 23))]

    def respond(*args, **kwargs):
        answer["request_id"] = json.loads(kwargs["input"])["request_id"]
        return SimpleNamespace(stdout=json.dumps(answer))

    monkeypatch.setattr(match_text.subprocess, "run", respond)
    assert match_text.collect(tool, dict(job, sha="wrong"), "save") == "mismatch"
    assert match_text.collect(tool, job, "save") == "accepted"
    assert not match_text.candidates(tool)
    with small_world.begin() as conn:
        assert len(match_replays.recovered_sheet(conn, 15)["teams"][0]) == 11
        conn.exec_driver_sql("update match_replays set status='rejected' where fixture_id=15")
        assert match_replays.recovered_sheet(conn, 15) is None


def test_manual_report_prepares_replay_before_reading_evidence(small_world, tool, monkeypatch):
    from app.services import match_text, story_writer

    _season(small_world)
    answer = _answer(small_world)

    def prepare(fid):
        assert fid == 15
        match_replays.keep_answer(answer)

    class StopBeforeGeneration(Exception):
        pass

    def inspect(prompt, notebook, voice):
        assert prompt == story_writer.MATCH_PROMPT
        facts = notebook["match_report"]["replay"]
        assert facts["goals"][0]["move"]["passes"] == 3
        assert [s["minute"] for s in facts["key_chances"]] == ["20", "44"]
        assert "xg" not in facts["key_chances"][1]
        raise StopBeforeGeneration

    monkeypatch.setattr(match_text, "prepare_report", prepare)
    monkeypatch.setattr(story_writer, "_write", inspect)
    with pytest.raises(StopBeforeGeneration):
        story_writer.write_match_report(15)


def test_second_ball_told_separately_from_an_assist(small_world, tool):
    _season(small_world)
    answer = _answer(small_world)
    goal = answer["facts"]["goals"][0]
    goal.update(assist_uid=None, delivery=None, rebound=None, move={},
                second_ball=dict(defender_uid=SCORER, action="unsuccessful pass", seconds_before_shot=1.5,
                                 preceding_ball=dict(by_uid=SCORER, kind="corner", flank="right")))
    match_replays.keep_answer(answer)
    with small_world.connect() as conn:
        line = match_replays.notebook_facts(conn, 15)["goals"][0]
    assert "assist" not in line and "delivery" not in line
    assert line["second_ball"]["before_that"]["kind"] == "corner"
    assert line["second_ball"]["opponent"] == "Sam Scorer"


def test_shot_positions_and_match_day_preference(small_world, tool):
    from app.services import story_notebooks
    _season(small_world)
    day = date.fromisoformat(str(_fixture(small_world)["date"]))
    with small_world.begin() as conn:
        for i, (left, right) in enumerate([(10, 20), (20, 6)]):
            save = conn.execute(world.WorldSave.__table__.insert().values(
                file_name=f"foot-{i}", game_date=day + timedelta(days=i))).inserted_primary_key[0]
            conn.execute(world.WorldPlayerSnapshot.__table__.insert().values(
                person_uid=SCORER, save_id=save, left_foot=left, right_foot=right,
                height_cm=180, weight_kg=72, attributes={}))
    answer = _answer(small_world)
    answer["facts"]["shots"][2].update(along_m=90.52, left_m=10.74, distance_m=18)
    answer["facts"]["goals"][0]["distance_m"] = 18
    match_replays.keep_answer(answer)
    with small_world.connect() as conn:
        replay = story_notebooks.match_notebook(conn, 15)["match_report"]["replay"]
        assert replay == match_replays.notebook_facts(conn, 15)
        goal = replay["goals"][0]
        assert goal["preferred_foot"] == "right"
        assert goal["shot_position"] == dict(area="inside the box", side="left",
                                             metres_from_goal_line=14.5, metres_off_centre=10.7)
        assert "preferred_foot" not in replay["key_chances"][0]
        assert replay["key_chances"][1]["preferred_foot"] == "right"


def test_shot_side_uses_the_shooting_position_in_both_fields(small_world, tool):
    _season(small_world)
    answer = _answer(small_world)
    answer["facts"]["shots"][0].update(left_m=-7.9, distance_m=12.7)
    match_replays.keep_answer(answer)
    with small_world.connect() as c:
        shot = match_replays.notebook_facts(c, 15)["key_chances"][0]
    assert shot["from_the"] == shot["shot_position"]["side"] == "right"
