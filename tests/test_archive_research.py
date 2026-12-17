# ruff: noqa: F811
import json
from datetime import date

import pytest

from app.services.archive_research import Research, TOOLS, file_match
from tests.test_story_leads_now import SCORER, _season
from tests.test_world_pages import app, small_world, CHELSEA  # noqa: F401


@pytest.fixture
def desk(small_world):
    _season(small_world)
    with small_world.connect() as c:
        fid = c.exec_driver_sql(
            "select id from fixtures where date='2063-08-24' and home_uid=?", (CHELSEA,)
        ).scalar_one()
        yield Research.for_match(c, fid, c)


def test_bare_and_dated(desk):
    assert set(desk.brief()) == {"date", "competition", "home", "away", "score", "attendance", "goals"}
    assert desk.brief()["goals"][0][2] == "Sam Scorer"
    assert desk.day == date(2063, 8, 24)
    assert desk.resolve("Sam Scorer") == ("person", SCORER)
    assert desk.inspect("Chelsea", "table")[0]["points"] == 9
    assert "2063-08-31" not in str(desk.inspect("Chelsea", "results"))
    assert desk.compare("Chelsea", "Arsenal", "wins", since="2063-08-24")[f"club:{CHELSEA}"]["wins"] == 1
    assert "error" in json.loads(desk.answer("sql", {"query": "select * from people"}))
    assert "error" in json.loads(desk.answer("inspect", {"subject": "Sam Scorer", "section": "potential_ability"}))
    assert {t["function"]["name"] for t in TOOLS} == {
        "read",
        "search",
        "season",
        "campaign",
        "tactics",
        "rankings",
        "player_rates",
        "squad",
        "signings",
        "finances",
        "recruit",
        "match_file",
        "history",
        "compare",
        "inspect",
        "replay",
        "connections",
    }


def test_memory_types_and_cutoff(desk):
    desk.c.exec_driver_sql("create temp table memories (id integer primary key,subject,day,kind,line,source,weight)")
    for ref, day, line in [
        (f"person:{SCORER}", "2063-08-10", "player memory"),
        (f"club:{CHELSEA}", "2063-08-20", "team memory"),
        (f"club:{CHELSEA}", "2063-08-24", "today"),
        (f"person:{SCORER}", "2063-08-25", "future"),
    ]:
        desk.c.exec_driver_sql("insert into memories(subject,day,line) values (?,?,?)", (ref, day, line))
    a = json.loads(desk.answer("history", dict(subject="Sam Scorer")))
    b = json.loads(desk.answer("inspect", dict(subject="Chelsea", section="memories")))
    assert [r["line"] for r in a["data"]] == ["player memory"]
    assert [r["line"] for r in b["data"]] == ["team memory"]
    assert "coverage" in json.loads(desk.answer("history", dict(subject="Chelsea", since="2063-08-22")))


def test_bios_and_replay(desk):
    desk.c.exec_driver_sql("create temp table person_bios (fm_uid,summary,profile,game_date)")
    desk.c.exec_driver_sql("insert into person_bios values (?, 'short', 'chapter', '2063-08-25')", (SCORER,))
    assert desk.read("Sam Scorer") is None
    desk.c.exec_driver_sql("update person_bios set game_date='2063-08-23'")
    assert desk.read("Sam Scorer") == "short"
    assert desk.read("Sam Scorer", "1") == "chapter"
    desk.replay_data = {"goals": [{"minute": "10"}]}
    assert desk.replay("1") == desk.replay("goals")[0]
    assert desk.replay("2") is None


def test_independent_research_and_filing(desk):
    calls = []

    def complete(messages, research):
        calls.append(research)
        if research:
            assert "9 points" not in messages[1]["content"]
            return json.dumps(
                {"calls": [dict(name="inspect", arguments={"subject": "Chelsea", "section": "table"})] * 5}
            )
        assert len(messages) == 2 and "calls" not in messages[-1]["content"]
        assert '"points": 9' in messages[-1]["content"]
        return "copy"

    assert file_match(desk, complete, 3) == "copy"
    assert calls == [True, True, False] and len(desk.trace) == 3


def test_find_the_story(desk):
    desk.report = {
        "teams": [{"team": "Chelsea", "shots": 13, "possession": "50%", "fouls": 6}],
        "stand_out_players": ["Hidden"],
    }

    def complete(messages, research):
        assert "Find the story." in messages[0]["content"]
        assert '"shots": 13' in messages[1]["content"]
        assert "Hidden" not in messages[1]["content"] and "fouls" not in messages[1]["content"]
        return '{"calls":[]}' if research else "copy"

    assert file_match(desk, complete, with_stats=True) == "copy"
    assert desk.trace == []


def test_private_notebook_keeps_only_selected_evidence(desk):
    desk.replay_data = {
        "goals": [{"minute": "10", "detail": "verified shot"}],
        "key_chances": [{"detail": "unused evidence"}],
    }
    decisions = iter(
        [
            {"calls": [{"name": "replay", "arguments": {"incident": "goals"}}]},
            {"keep": [1], "calls": [{"name": "replay", "arguments": {"incident": "chances"}}]},
            {"keep": [999], "notes": "imaginary quote", "calls": []},
        ]
    )

    def complete(messages, research):
        text = messages[-1]["content"]
        if research:
            if "unused evidence" in text:
                assert "verified shot" not in text
            return json.dumps(next(decisions))
        payload = json.loads(text.splitlines()[0])
        assert payload["research"] == [desk.notebook.kept["1"]]
        assert "verified shot" in text and "Replay estimates" in text
        assert "unused evidence" not in text and "imaginary quote" not in text
        return "draft"

    assert file_match(desk, complete, limit=2, notebook=True) == "draft"
    assert desk.notebook.turns[-1]["unknown"] == ["999"]

    def again(messages, research):
        assert "verified shot" not in str(messages)
        return '{"calls":[]}' if research else "draft"

    file_match(desk, again, notebook=True)
    assert not desk.notebook.kept


def test_private_notes_expire_deduplicate_and_respect_capacity():
    from app.services.working_notebook import Notebook

    book = Notebook(1)
    call = {"name": "history", "arguments": {"subject": "Chelsea"}}
    reply = {"source": "memories", "data": ["one", "two"]}
    assert book.offer(call, reply)["rows"] == {"1": "one", "2": "two"}
    book.choose(["1", "2"], [])
    assert book.turns[-1]["overflow"] == ["2"]
    assert book.offer(call, reply)["rows"] == {"1": "one", "3": "two"}
    book.choose(["3"], ["1"])
    assert [r["data"] for r in book.kept.values()] == ["two"]
    book.choose(["1"], [])
    assert book.turns[-1]["unknown"] == ["1"]


def test_private_notebook_budget_and_invalid_format(desk):
    def invalid(messages, research):
        return "not JSON"

    with pytest.raises(ValueError, match="Invalid notebook"):
        file_match(desk, invalid, notebook=True)


def test_objectives_on_match_day(desk):
    c = desk.c
    c.exec_driver_sql("create temp table club_objectives (club_uid,seq,side,kind,text,importance,set_on,due,as_of)")
    club = desk.world.team(CHELSEA)["club_uid"]
    for seq, (side, kind, text, start, end, recorded) in enumerate(
        [
            ("board", 44, "Budget", None, None, "2063-08-20"),
            ("supporters", 1, "Entertain", "2063-08-24", "2063-08-24", "2063-08-24"),
            ("board", 2, "Expired", None, "2063-08-23", "2063-08-20"),
            ("board", 3, "Future", "2063-08-25", None, "2063-08-20"),
            ("board", 44, "Recorded later", None, None, "2063-08-25"),
        ]
    ):
        c.exec_driver_sql(
            "insert into club_objectives values(?,?,?,?,?,10,?,?,?)",
            (club, seq, side, kind, text, start, end, recorded),
        )
    assert [r["objective"] for r in desk.inspect("Chelsea", "board")] == ["Budget"]
    assert [r["objective"] for r in desk.inspect("Chelsea", "supporters")] == ["Entertain"]
    assert len(desk.inspect("Chelsea", "expectations")) == 2
    c.exec_driver_sql("update club_objectives set as_of='2063-08-20' where seq=4")
    assert not desk.inspect("Chelsea", "expectations")


def test_world_invitation_preserves_empty_notebook(desk):
    def complete(messages, research):
        assert "Whose story changed" in messages[0]["content"]
        return '{"calls":[]}' if research else "Filed"

    assert file_match(desk, complete, notebook=True, with_stats=True, world=True) == "Filed"
    assert not desk.trace and not desk.notebook.kept


@pytest.mark.parametrize("editor", [False, True])
def test_five_ws_followup_is_private_and_optional(desk, editor):
    states = []

    def complete(messages, research):
        assert "Who has a stake" in messages[0]["content"]
        assert "2063-08-24" in messages[0]["content"]
        assert "only source of facts" in messages[0]["content"]
        if not research:
            assert "Before filing" not in str(messages)
            return "Filed"
        states.append(json.loads(messages[-1]["content"]))
        if len(states) < 3:
            return '{"calls":[{"name":"inspect","arguments":{"subject":"match","section":"overview"}}]}'
        return '{"calls":[]}'

    assert file_match(desk, complete, notebook=True, five_ws=True, editor=editor) == "Filed"
    assert ["editor" in s for s in states] == [False, editor, False]
    assert [s["remaining"] for s in states] == [8, 7, 6]
    assert len(desk.trace) == 2 and not desk.notebook.kept


def test_object_selection_uses_only_original_record(desk):
    responses = iter(
        [
            '{"calls":[{"name":"inspect","arguments":{"subject":"match","section":"overview"}}]}',
            '{"keep":[{"id":1,"text":"fabricated claim"},{"id":999}],"calls":[]}',
        ]
    )

    def complete(messages, research):
        if research:
            return next(responses)
        assert "fabricated claim" not in str(messages)
        assert "Chelsea" in messages[-1]["content"]
        return "Filed"

    file_match(desk, complete, notebook=True)
    assert desk.notebook.kept["1"]["data"]["home"] == "Chelsea"
    assert desk.notebook.turns[-1]["unknown"] == ["999"]


def test_connections_use_played_games_and_dated_moves(desk):
    from tests.test_story_leads_now import STAR
    from tests.test_world_pages import ARSENAL, SPURS

    sql = desk.c.exec_driver_sql
    sql("create temp table match_players(fixture_id,person_uid,side,played,goals)")
    sql("create temp table transfers(person_uid,date,kind,from_uid,to_uid)")
    sql("create temp table memories(id,subject,day,kind,line,source,weight)")
    for day, side in [("2063-08-10", 0), ("2063-08-31", 1)]:
        fid = sql(
            "select id from fixtures where date=? and (home_uid=? or away_uid=?)", (day, ARSENAL, ARSENAL)
        ).scalar_one()
        sql("insert into match_players values(?,?,?,1,1),(?,?,?,1,0)", (fid, SCORER, side, fid, STAR, side))
    sql("insert into match_players values(?,?,0,1,1),(?,?,1,1,0)", (desk.fixture_id, SCORER, desk.fixture_id, STAR))
    for day in ("2063-08-20", "2063-08-25"):
        sql("insert into transfers values(?,?,3,?,?)", (SCORER, day, SPURS, CHELSEA))
    match = json.loads(desk.answer("connections", {}))
    assert match["subject"] == f"match:{desk.fixture_id}"
    row = match["data"][0]
    assert row["played_for_today_opponent"] == "Arsenal"
    assert row["games_on_file"] == 1 and row["latest_game"]["date"] == "2063-08-10"
    assert [m["kind"] for m in row["moves"]] == ["Loan"]
    assert row == desk.connections("Chelsea")[0]
    assert desk.connections("Sam Scorer")[1]["games_together"] == 1
    assert not desk.connections("Sam Scorer")[1]["latest"] > str(desk.day)
    sql("update match_players set played=0 where fixture_id=? and person_uid=?", (desk.fixture_id, SCORER))
    assert desk.connections("Sam Scorer") == []


def test_reselection_can_restore_a_dropped_record(desk):
    responses = iter(
        [
            '{"calls":[{"name":"inspect","arguments":{"subject":"Sam Scorer","section":"overview"}}]}',
            '{"keep":[],"calls":[]}',
            '{"keep":[1]}',
        ]
    )

    def complete(messages, research):
        if research:
            return next(responses)
        assert json.loads(messages[-1]["content"].splitlines()[0])["research"][0]["data"]["name"] == "Sam Scorer"
        return "Filed"

    file_match(desk, complete, notebook=True, reselect=True, capacity=1)
    assert desk.notebook.turns[-1]["reselection"]
    assert len(desk.trace) == 1


def test_reselection_rejects_unknown_evidence():
    from app.services.working_notebook import Notebook

    book = Notebook(1)
    book.offer(
        dict(name="connections", arguments={}),
        dict(data=[dict(player="A", played_for_today_opponent="B"), dict(player="C")]),
    )
    rows = dict(book.pending)
    book.choose(["1"], [])
    assert "previously played for B" in book.index()["1"][-1]
    book.reselect(rows, {}, {}, lambda *a: '{"keep":[999]}')
    assert list(book.kept) == ["1"]


def test_writer_voice_accompanies_research_and_filing(desk):
    phases = []

    def complete(messages, research):
        phases.append(research)
        assert "Private Reporter" in messages[0]["content"]
        assert "Private Reporter" not in messages[-1]["content"]
        return '{"calls":[]}' if research else "Filed"

    assert file_match(desk, complete, notebook=True, five_ws=True, reporter={"name": "Private Reporter"}) == "Filed"
    assert phases == [True, True, False]
    assert desk.notebook.question is None


def test_reporter_can_revise_private_question_without_turning_it_into_evidence(desk):
    seen = []

    def complete(messages, research):
        if not research:
            assert "speculation" not in str(messages)
            assert "Sam Scorer" in messages[-1]["content"]
            return "Filed"
        if len(messages) == 2 and "one short question" in messages[-1]["content"]:
            assert "statistics" not in messages[-1]["content"] and "Menu" not in messages[-1]["content"]
            return '{"question":"Opening speculation?"}'
        state = json.loads(messages[-1]["content"])
        seen.append(state.get("open_question_not_evidence"))
        if len(seen) == 1:
            assert "pitch" in state
            return '{"question":"First speculation?","calls":[{"name":"inspect","arguments":{"subject":"Sam Scorer","section":"overview"}}]}'
        if len(seen) == 2:
            return '{"question":"Revised speculation?","calls":[]}'
        return '{"keep":[1]}'

    file_match(desk, complete, notebook=True, five_ws=True, reporter={"name": "Test"}, reselect=True, capacity=1)
    assert seen == ["Opening speculation?", "First speculation?", "Revised speculation?"]
    assert desk.notebook.export()["pitch"] == "Opening speculation?"
    assert desk.notebook.export()["turns"][0]["question"] == "First speculation?"
    assert len(desk.trace) == 1 and len(desk.notebook.kept) == 1


@pytest.mark.parametrize("feature", [False, True])
def test_back_page_is_a_single_assignment(desk, feature):
    def complete(messages, research):
        assert ("Tomorrow’s back page" in messages[0]["content"]) == feature
        if not research:
            assert ("File your feature" in messages[-1]["content"]) == feature
            return "Filed"
        return '{"calls":[]}'

    assert (
        file_match(desk, complete, notebook=True, five_ws=True, reporter={"name": "Test"}, feature=feature) == "Filed"
    )
    assert desk.trace == []
    with pytest.raises(ValueError):
        file_match(desk, complete, feature=True)


def test_commission_and_season_cutoff(desk):
    data = desk.season("Chelsea")
    assert len(data["games"]) == data["played"] == 3
    assert sum(x["goals_for"] for x in data["opponent_splits"].values()) == sum(g[4] for g in data["games"])
    assert all(x["points"] == x["wins"] * 3 + x["draws"] for x in data["opponent_splits"].values())
    assert sum(group["played"] for group in data["opponent_splits"].values()) == 3
    assert desk.match_file(data["games"][0][-1])["date"] == str(data["games"][0][0])
    assert max(str(row[0]) for row in data["games"]) == data["ranks_as_of"] == str(desk.day)
    job = dict(writer="Author", assignment="Test the record")

    def complete(messages, research):
        assert "Test the record" in messages[0]["content"]
        if not research:
            assert "scoreboard" in messages[-1]["content"]
            return "Filed"
        return '{"calls":[]}'

    options = dict(notebook=True, five_ws=True, commission=job, wire={"scoreboard": []})
    with pytest.raises(ValueError):
        file_match(desk, complete, reporter={"name": "Someone else"}, **options)
    assert file_match(desk, complete, reporter={"name": "Author"}, **options) == "Filed"


def test_investigations_follow_fixture_clock(desk):
    from app.models import world
    from tests.test_story_leads_now import _match_player, LEAGUE

    games = desk.c.exec_driver_sql(
        "select id,home_uid from fixtures where competition_uid=? and (home_uid=? or away_uid=?) and date between '2063-08-10' and '2063-08-31' order by date",
        (LEAGUE, CHELSEA, CHELSEA),
    ).all()
    for fid, home in games:
        desk.c.execute(
            world.WorldMatchPlayer.__table__.insert(),
            dict(_match_player(fid, int(home != CHELSEA), SCORER, 0.2, 1, 2), start_position="ST (C)"),
        )
    assert desk.squad("Chelsea")[0]["games"] == 3
    assert len(desk.tactics("Chelsea")) == 3
    assert desk.tactics("Chelsea")[0]["own"]["shots"] == 2
    assert desk.match_file(games[0][0])["date"] == "2063-08-10"
    with pytest.raises(ValueError):
        desk.match_file(games[-1][0])
    assert len(desk.campaign("Chelsea", "2063-08-17")["games"]) == 2
    with pytest.raises(ValueError):
        desk.campaign("Chelsea", "2063-08-31")
    assert "transfer_budget" not in desk.finances("Chelsea")
    assert all(str(t["date"]) <= str(desk.day) for t in desk.signings("Chelsea"))
    assert not desk.recruit("Chelsea", "ST (C)", 10000000)


def test_journal_is_private_dated_and_revisable(tmp_path):
    from app.services.reporters_journal import Journal

    path = tmp_path / "reporter-questions.sqlite3"
    journal = Journal(path, 21)
    clubs = {"club:1"}
    records = {"2": {"source": "archive", "data": {"goals": 1}}}
    note = dict(question="What happened?", club="club:1", rows=["2"])
    d = date(2064, 12, 1)
    assert not journal.record(d, 1, clubs, [], records, dict(note, rows=[99]))
    journal.record(d, 1, clubs, [], records, note)
    assert not journal.recall(d, clubs)
    assert not Journal(path, 20).recall(date(2064, 12, 2), clubs)
    assert not journal.recall(date(2064, 12, 2), {"club:2"})
    previous = Journal(path, 21).recall(date(2064, 12, 2), clubs)
    assert previous[0]["question"] == note["question"]
    assert "data" not in str(previous)
    revision = dict(note, thread=previous[0]["thread"], question="Why?")
    journal.record(date(2064, 12, 2), 2, clubs, previous, records, revision)
    updated = journal.recall(date(2064, 12, 3), clubs)
    assert updated[0]["question"] == "Why?"
    journal.record(date(2064, 12, 3), 3, clubs, updated, records, dict(revision, question=""))
    assert not journal.recall(date(2064, 12, 4), clubs)
    assert journal.recall(date(2064, 12, 2), clubs) == previous


@pytest.mark.parametrize("decision,expected", [("accept", 1), ("return", 3), ("invalid", 1)])
def test_independent_editor(desk, decision, expected):
    drafts, reviews = [], []
    challenge = "What would change your mind?"

    def complete(messages, research):
        text = messages[-1]["content"]
        if not research:
            packet = json.loads(text.split("\n")[0])
            assert "old draft" not in text
            assert challenge not in json.dumps(packet["research"])
            if drafts:
                assert packet["private_editorial_question_not_evidence"] == challenge
            drafts.append(f"old draft {len(drafts)}")
            return drafts[-1]
        if "You edit the paper" in messages[0]["content"]:
            assert "personal secret" not in str(messages)
            if len(messages) == 4:
                assert decision == "invalid"
                return "{}"
            review = json.loads(text)
            assert review["draft"] == drafts[-1]
            assert review["evidence"]["1"]["request"]["name"] == "season"
            reviews.append(review)
            return json.dumps(dict(decision=decision, question=challenge))
        if drafts:
            assert challenge in str(messages)
            assert "old draft" not in str(messages)
            if not json.loads(text)["new_answers"]:
                return '{"calls":[{"name":"inspect","arguments":{"subject":"match"}}]}'
            return '{"keep":[],"calls":[]}'
        if "new_answers" not in text:
            return '{"question":"Why?"}'
        if not json.loads(text)["new_answers"]:
            return '{"calls":[{"name":"season","arguments":{"subject":"Chelsea"}}]}'
        return '{"keep":["1"],"calls":[]}'

    result = file_match(
        desk,
        complete,
        notebook=True,
        five_ws=True,
        reporter=dict(name="Reporter", background="personal secret"),
        follow_up=True,
        open_questions=[{"question": "personal secret"}],
    )
    assert len(drafts) == len(desk.trace) == expected
    assert len(reviews) == len(desk.notebook.export()["reviews"]) == min(expected, 2)
    assert result == drafts[-1]
    assert desk.notebook.export()["reviews"][0]["decision"] == decision


def test_editor_challenge_retries_format_without_supplying_a_lead():
    from app.services.working_notebook import Notebook, _review

    replies = iter(['{"decision":"return"}', '{"decision":"return","question":"Where is the evidence?"}'])

    def complete(messages, research):
        assert research and "proper editorial challenge" in messages[0]["content"]
        if len(messages) == 4:
            assert messages[2]["content"] == '{"decision":"return"}'
        return next(replies)

    review = _review({"challenge": True}, {"date": "2064-12-03"}, Notebook(), "Draft", complete)
    assert review == dict(decision="return", question="Where is the evidence?", format_retry=True)


def test_rankings_same_position_distinct_roles_and_domestic_scope(desk):
    from app.models import world
    from tests.test_story_leads_now import _match_player, LEAGUE

    games = desk.c.exec_driver_sql(
        "select id,home_uid from fixtures where competition_uid=? and (home_uid=? or away_uid=?) and date between '2063-08-10' and '2063-08-31' order by date",
        (LEAGUE, CHELSEA, CHELSEA),
    ).all()
    for i, (fid, home) in enumerate(games):
        desk.c.execute(
            world.WorldMatchPlayer.__table__.insert(),
            dict(
                _match_player(fid, int(home != CHELSEA), SCORER, 0.2, 1, 2), start_position="ST (C)" if i != 1 else None
            ),
        )
    params = dict(league=LEAGUE, minimum=90, position="striker", subject="Chelsea")
    leader = desk.rankings(**params, profile="support")[0]
    assert leader["starts"] == 2 and leader["minutes"] == 180
    assert "goals" not in leader["per90_except_percent"]
    assert leader["scope"] == "Domestic only"
    assert desk.rankings(**params, profile="attack")[0]["per90_except_percent"]["goals"] == 1
    assert not desk.rankings(**dict(params, minimum=450, profile="support"))
    assert "error" in json.loads(desk.answer("rankings", dict(params, profile="save")))


def test_elite_bench_is_actual_top_group_and_ties_share_rank():
    from app.services.player_benchmarks import grade

    rows = [dict(uid=i, minutes=900, goals=min(i, 18)) for i in range(20)]
    ranked, b = grade(rows, ["goals"])
    assert b["goals"] == dict(typical=9.5, elite=18)
    assert [r["rank"] for r in ranked[:3]] == [1, 1, 3]
    assert grade(rows[:10], ["goals"])[1]["goals"]["elite"] is None


def test_rates_use_covered_minutes_and_exclude_future(desk):
    from app.models import world
    from tests.test_story_leads_now import _match_player, LEAGUE

    games = desk.c.exec_driver_sql(
        "select id,home_uid from fixtures where competition_uid=? and (home_uid=? or away_uid=?) "
        "and date between '2063-08-10' and '2063-08-31' order by date",
        (LEAGUE, CHELSEA, CHELSEA),
    ).all()
    for (fid, home), (minute, count) in zip(games, [(0, 3), (0, None), (60, 5), (0, 30)], strict=True):
        row = _match_player(fid, int(home != CHELSEA), SCORER, 0.2, 1, 2)
        row.update(minute_on=minute, start_position=None if minute else "ST (C)", progressive_passes=count,
                   open_play_key_passes=1, fouls_drawn=0, xa=0.25)
        desk.c.execute(world.WorldMatchPlayer.__table__.insert(), row)
    data = json.loads(desk.answer("player_rates", dict(subject="Sam Scorer", since="2063-08-10")))["data"][0]
    assert data["recorded_minutes"] == 210
    assert data["figures"]["progressive_passes"] == dict(total=8, minutes=120, per90=6)
    assert data["figures"]["fouls_drawn"]["per90"] == 0
    assert "sprints" not in data["figures"]
    row = desk.rankings("striker", profile="create", league=LEAGUE, minimum=90)[0]
    assert row["minutes"] == 90 and row["per90_except_percent"]["progressive_passes"] == 3


def test_keeper_workload_is_context_and_thin_samples_are_unranked(desk):
    from app.models import world
    from tests.test_story_leads_now import _match_player, LEAGUE

    games = desk.c.exec_driver_sql(
        "select id,home_uid from fixtures where competition_uid=? and (home_uid=? or away_uid=?) "
        "and date between '2063-08-10' and '2063-08-24' order by date",
        (LEAGUE, CHELSEA, CHELSEA),
    ).all()
    for (fid, home), (saves, conceded, expected) in zip(games, [(8, 2, 1.5), (0, 0, 0), (8, 2, None)], strict=True):
        row = _match_player(fid, int(home != CHELSEA), SCORER, 0, 0, 0)
        row.update(start_position="GK", saves_held=saves, saves_tipped=0, saves_parried=0,
                   goals_conceded=conceded, xg_on_target_faced=expected)
        desk.c.execute(world.WorldMatchPlayer.__table__.insert(), row)
    args = dict(position="keeper", profile="save", league=LEAGUE, minimum=90, subject="Sam Scorer")
    thin = desk.rankings(**args)[0]
    assert thin["rank"] is None and thin["score"] is None
    assert thin["shots_total"] == 20 and thin["measured_shots"] == 10
    assert thin["measured_goals_conceded"] == 2
    desk.c.exec_driver_sql("update match_players set xg_on_target_faced=1.5 where fixture_id=? and person_uid=?",
                           (games[-1][0], SCORER))
    rated = desk.rankings(**args)[0]
    assert rated["rank"] == 1 and rated["xg_gap_per_100"] == -5
    desk.c.exec_driver_sql("delete from match_players where fixture_id=? and person_uid=?", (games[1][0], SCORER))
    assert desk.rankings(**args)[0]["xg_gap_per_100"] == -5


def test_primary_rank_is_fm_average_without_tactical_or_shot_requirements(desk):
    from tests.test_story_leads_now import LEAGUE
    from app.services.player_benchmarks import leaders

    assert not desk.rankings(league=LEAGUE)
    from app.models import world

    ids = list(range(800001, 800007))
    desk.c.execute(
        world.WorldPerson.__table__.insert(),
        [dict(fm_uid=uid, name=f"Test player {uid}", as_of=desk.day) for uid in ids],
    )
    desk.c.exec_driver_sql("""create table player_league_totals (
        person_uid,team_uid,competition_uid,season_start,as_of,starts,subs,minutes,rated,rating_total)""")
    for uid, (total, rated, mins) in zip(
        ids,
        [(790, 11, 604), (1149, 16, 1440), (790, 11, 700), (950, 10, 449), (0, 0, 500), (990, 10, 900)],
        strict=True,
    ):
        desk.c.exec_driver_sql(
            "insert into player_league_totals values (?,?,?,'2063-07-01',?,?,?,?,?,?)",
            (uid, CHELSEA, LEAGUE, str(desk.day) if uid != ids[-1] else "2063-08-20", rated, 0, mins, rated, total),
        )
    board = leaders(desk.c, desk.day, league=LEAGUE)
    assert board["profile"] == "fm" and board["position"] == "all"
    assert [r["uid"] for r in board["rows"]] == [ids[2], ids[0], ids[1]]
    result = json.loads(desk.answer("rankings", {"league": LEAGUE}))["data"]
    assert [r["rank"] for r in result] == [1, 1, 3]
    assert all(r["season_average"] == 7.18 and "score" not in r for r in result)


def test_reviewed_lessons_transfer_across_clubs_and_stay_private(tmp_path, desk):
    from datetime import timedelta
    from app.services.reporters_journal import Journal, LESSONS

    path = tmp_path / "reporter-questions.sqlite3"
    journal = Journal(path, 21)
    reviewed = desk.day - timedelta(days=1)
    assert journal.lessons(desk.day) == []
    with pytest.raises(ValueError):
        journal.teach(reviewed, 123, ["unreviewed model text"])
    for _ in range(2):
        journal.teach(reviewed, 123, list(LESSONS))
    assert not journal.lessons(reviewed)
    assert not Journal(path, 22).lessons(desk.day)
    assert not journal.recall(desk.day, {"club:1"})
    codes = Journal(path, 21).lessons(desk.day)
    assert codes == list(LESSONS)
    stages = []

    def complete(messages, research):
        stages.append(research)
        assert all(text in messages[0]["content"] for text in LESSONS.values())
        return '{"calls":[]}' if research else "story"

    assert file_match(desk, complete, notebook=True, five_ws=True, reporter={"name": "Paco"},
                      lesson_codes=codes) == "story"
    assert True in stages and stages[-1] is False


def test_dated_schedule_and_inclusive_meetings(desk):
    desk.c.exec_driver_sql("update fixtures set as_of='2063-08-25' where date>'2063-08-24'")
    assert not desk.inspect("Chelsea", "schedule")
    desk.c.exec_driver_sql("update fixtures set as_of='2063-08-23' where date='2063-08-31'")
    fixtures = desk.inspect("Chelsea", "schedule")
    assert fixtures and all(f["date"] == "2063-08-31" and not any("goals" in k for k in f) for f in fixtures)
    meetings = desk.inspect("Chelsea", f"meetings:{desk.fixture['away_uid']}")
    assert meetings[0]["fixture"] == desk.fixture_id
    assert all(f["date"] <= "2063-08-24" for f in meetings)
