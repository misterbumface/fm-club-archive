from datetime import date
from types import SimpleNamespace

from app.services import supporter_memory as sm
from app.services.article_writer import lead_from_dict, lead_to_dict

DAY = date(2064, 12, 4)
FAN = sm.voices(1, DAY, [SimpleNamespace(name="Tom", persona={"temper": "young"})])[0]


def test_fading_and_inherited_memory():
    def recall(day, cups=(), favourites=()):
        match = dict(day="2064-11-29", opponent=2, gf=0, ga=1)
        return sm.recollection(SimpleNamespace(name=str), {"opponent": 2}, FAN, day, [match], cups, favourites)

    assert recall(DAY)["date"] == "2064-11-29"
    later = date(2066, 12, 4)
    assert recall(later) is None
    trophy = dict(name="League", year=2040, place=1)
    assert "inherited" in recall(later, [trophy])["source"]
    legend = dict(permanent=True, level=100, relation="favourite", name="Hero")
    assert recall(later, [], [legend])["standing"] == "Legend"
    assert recall(later, [], [dict(legend, permanent=False)]) is None


def test_merit_ignores_potential_and_future_results():
    row = dict(
        day="2064-12-01", pos="ST", name="Unknown", uid=1, rating=6, goals=0, started=False, potential_ability=200
    )
    assert sm.selection([row] * 5, FAN, DAY) == []
    good = dict(row, goals=1, potential_ability=60)
    assert sm.selection([good, good, dict(good, day="2065-01-01")], FAN, DAY) == []
    assert sm.selection([good] * 3, FAN, DAY)[0]["player"] == "Unknown"


def test_repeated_fan_and_editorial_cooldown():
    event = dict(team=1, opponent=2, competition_uid=11, day="2064-11-29", gf=0, ga=0, shots=13, on_target=6, id=1)

    class World:
        since, until = date(2064, 11, 26), DAY

        def rows(self, sql, **params):
            if "group by f.id" in sql:
                return [event]
            if "from transfers" in sql:
                return [dict(name="Allen", goals=2, borrowing_club="United")]
            if "from fixtures f join match_players" in sql:
                return [
                    dict(day=d, pos="ST", uid=u, started=True, goals=1, rating=7, name=str(u))
                    for u in (1, 2)
                    for d in ("2064-11-29", "2064-11-22")
                ]
            return []

        followed = lambda self, t: True
        rep = lambda self, t: 9000
        weight = lambda self, t: 4
        name = lambda self, t: str(t)
        comp = lambda self, t: {"name": "League"}
        beats_for = lambda *a, **k: {"world"}

    w = World()
    (lead,) = sm.candidates(w, {}, {})
    assert lead_from_dict(lead_to_dict(lead)).facts == lead.facts
    assert lead.facts["loan_scorer_same_day"]["goals"] == 2
    assert not list(sm.candidates(w, {}, {1: [(DAY, lead.facts)]}))
    old = dict(lead.facts, date="2064-11-01")
    (repeat,) = sm.candidates(w, {}, {1: [(date(2064, 11, 2), old)]})
    assert repeat.facts["supporters"][0]["earlier_preference"]["date"] == old["date"]
