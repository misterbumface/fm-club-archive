"""Small synthetic windows with no career records or engine dependency."""
import pytest
from app.services.keeper_tracking import analyse


def window():
    frames = []
    for i in range(21):
        x,y = {9:(-7,39),10:(-5,44),11:(-3.3,50),12:(-3.2,54)}.get(i,(-7,39))
        frames.append(dict(tick=100+i, ball=dict(x=x,y=y,z=1,last_touch_uid=7),
                           players=[dict(uid=7,x=-7,y=39,on_pitch=True),
                                    dict(uid=13,x=-2.2,y=50,on_pitch=True)]))
    return dict(pitch=dict(length=105),ticks_per_second=4,frames=frames,
                kicks=[dict(kick_tick=108,event="shot_gone_in",side=1,uid=7,leaves_tick=111.05)],
                contacts=[dict(tick=109),dict(tick=111.05),dict(tick=112.1)])


def test_separate_shot_from_keeper_and_net():
    result=analyse(window(),1,13,7)
    assert result["touch"]==pytest.approx(2.05/3,abs=.00001)
    assert result["path"][-1]==[1,106.5,3.2]
    assert result["seconds"]==.75


@pytest.mark.parametrize("reason",["net","ground","defender","distant","no_change"])
def test_no_keeper_claim_without_corroboration(reason):
    d=window()
    if reason=="net":
        del d["contacts"][1]
    if reason=="ground":
        d["frames"][11]["ball"]["z"]=0
    if reason=="defender":
        d["frames"][11]["players"].append(dict(uid=6,x=-3.3,y=49,on_pitch=True))
    if reason=="distant":
        d["frames"][11]["players"][1]["y"]=45
    if reason=="no_change":
        d["frames"][12]["ball"].update(x=-1.6,y=56)
    assert analyse(d,1,13,7)["touch"] is None


def test_wrong_scorer_and_missing_frames():
    assert analyse(window(),1,13,99) is None
    d=window()
    d["frames"].pop()
    assert analyse(d,1,13,7) is None
