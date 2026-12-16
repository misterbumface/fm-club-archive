from app.services.player_timeline import timeline


def test_split_seasons_and_prose():
    rows = [dict(team_uid=i, apps=5 + i, goals=i, season=2063, won=[42] if i == 1 else []) for i in (1, 2)]
    teams = {1: {"name": "Chelsea"}, 2: {"name": "Lyon"}}
    text = "2063/64 · A move to Lyon and a new beginning\n\nHe played for Lyon.\n\nNational team\n\nHe won 12 caps."
    data = timeline(rows, teams, text, "")
    assert data["player_seasons"] == [dict(year=2063, rows=rows, apps=13, cups=1)]
    first, second = data["bio_sections"]
    assert first["stamp"] == "2063/64" and first["club"]["apps"] == 7
    assert second["international"] and "club" not in second
    assert timeline([], {}, "2099 · Unverified\n\nText.", "")["bio_sections"][0]["stamp"] == ""
