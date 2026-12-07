from app.services.story_leads_now import _goals_in_order


class _W:
    """The two lookups the goal list needs: the goal rows and the team names."""
    def rows(self, sql, **_):
        assert "order by g.minute, g.added_time, g.seq" in sql
        return [{"minute": 41, "added_time": 0, "side": 1, "kind": 0, "name": "Pablo Ferrer"},
                {"minute": 44, "added_time": 0, "side": 1, "kind": 0, "name": "Pablo Ferrer"},
                {"minute": 49, "added_time": 0, "side": 0, "kind": 0, "name": "Raul López"},
                {"minute": 51, "added_time": 0, "side": 1, "kind": 2, "name": "Lionel Messi"},
                {"minute": 90, "added_time": 3, "side": 0, "kind": 1, "name": "Bruno Duarte Ferreira"}]

    def name(self, uid):
        return {1: "FC Nantes", 2: "Chelsea"}[uid]


def test_each_goal_carries_the_score_it_made_so_nobody_leads_who_never_did():
    # 7 Dec 2026: from bare goal rows a writer gave Nantes a lead they never had at 1-4
    assert _goals_in_order(_W(), {"id": 9, "home_uid": 1, "away_uid": 2}) == [
        "Pablo Ferrer 41' (Chelsea; FC Nantes 0-1 Chelsea)",
        "Pablo Ferrer 44' (Chelsea; FC Nantes 0-2 Chelsea)",
        "Raul López 49' (FC Nantes; FC Nantes 1-2 Chelsea)",
        "Lionel Messi 51' (pen) (Chelsea; FC Nantes 1-3 Chelsea)",
        "own goal by Bruno Duarte Ferreira 90+3' (FC Nantes; FC Nantes 2-3 Chelsea)"]
