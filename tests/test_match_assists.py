from app.services import match_assists


def test_assists_require_matching_ticks_sides_and_player_totals():
    players = [[(10, 1, 0), (12, 0, 1)], [(20, 0, 0)]]
    goal = bytes([2, 0, 0, 1, 77, 1, 0, 0, 45, 1]) + bytes(43)
    for code in (36, 37):
        assist = bytes([2, 0, 1, code]) + goal[4:]
        assert match_assists.decode([goal, assist], players) == ((0, 45, 1, 10, 12),)
        assert not match_assists.decode([goal, assist, assist], players)
        assert not match_assists.decode([goal, assist[:-1]], players)
        assert not match_assists.decode([goal, assist], [[(10, 1, 0), (12, 0, 0)], []])
        for offset in (1, 2, 4, 9):
            changed = bytearray(assist)
            changed[offset] += 1
            assert not match_assists.decode([goal, bytes(changed)], players)


def test_unlinked_own_goal_does_not_hide_a_separate_assist():
    roster = [[(10, 1, 0), (12, 0, 2)], [(20, 0, 0)]]

    def event(side, slot, kind, tick, minute):
        return bytes([2, side, slot, kind, tick, 0, 0, 0, minute]) + bytes(44)

    events = [event(0, 0, 1, 44, 57), event(0, 1, 36, 44, 57),
              event(1, 0, 2, 78, 65), event(0, 1, 36, 78, 65)]
    assert match_assists.decode(events, roster) == ((0, 57, 0, 10, 12),)
