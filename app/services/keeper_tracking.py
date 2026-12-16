"""Read-only, replay-hash-bound FM shot windows. Never run the game in a web request."""
from pathlib import Path
import math
import json
import re
from sqlalchemy import text

ROOT = Path.home() / "fm24-matchlab" / "keeper-windows"


def analyse(doc, side, keeper, scorer):
    length = doc["pitch"]["length"]
    fs = doc["frames"]
    if len(fs) != 21 or doc["ticks_per_second"] != 4:
        return
    tick = fs[8]["tick"]
    if any(f["tick"] != tick+i-8 for i, f in enumerate(fs)):
        return
    shot = next((k for k in doc["kicks"] if k["kick_tick"] == tick and k["uid"] == scorer
                 and k["event"] == "shot_gone_in" and k["side"] == side), None)
    if not shot:
        return
    sign = 1 if fs[8]["ball"]["y"] > 0 else -1

    def xy(p):
        return [round(length/2 + sign*p["y"], 3), round(-sign*p["x"], 3)]

    ball = [xy(f["ball"]) for f in fs]
    players = [{p["uid"]: xy(p) for p in f["players"] if p["on_pitch"]} for f in fs]
    if any(keeper not in row for row in players):
        return
    # Match the reset to the striker, even when two kick records share an event.
    resets = sorted(c["tick"]-tick+8 for c in doc.get("contacts", []))
    if not resets:
        for i in range(1,len(fs)):
            prev, age = [f["ball"].get("raw",{}).get("f52840") for f in fs[i-1:i+1]]
            if age is not None and prev is not None and 0 <= age < prev:
                resets.append(i-age)
    release = next((r for r in resets if 8 <= r < 10.1 and scorer in players[round(r)]
                    and math.dist(ball[round(r)], players[round(r)][scorer]) < 2.2
                    and fs[math.floor(r)+1]["ball"]["last_touch_uid"] == scorer), None)
    verified = release is not None
    if not verified:
        # A first-time strike can fall between two widely separated samples.
        # Show the keeper but do not attribute an intervention on timing alone.
        release = min(10,max(9,8+shot["leaves_tick"]-tick))
        if fs[9]["ball"]["last_touch_uid"] != scorer:
            return
    end = next((i for i in range(math.floor(release)+1,len(fs))
                if ball[i-1][0] < length <= ball[i][0]), None)
    if not end:
        return
    a,b = ball[end-1], ball[end]
    cross = end-1+(length-a[0])/(b[0]-a[0])
    if abs(a[1]+(b[1]-a[1])*(cross-end+1)) > 3.66:
        return
    def at(series, r):
        j = int(r)
        if j == r:
            return series[j]
        return [round(x+(y-x)*(r-j),3) for x,y in zip(series[j], series[j+1])]

    def phase(r):
        return round((r-release)/(end-release), 5)

    # A clock reset alone may be the net or post. Require nearby keeper,
    # separation from all outfielders, airborne ball and a change of flight.
    touch = None
    goalies = [row[keeper] for row in players]
    for r in (resets if verified else []):
        if not release+.45 < r < cross:
            continue
        i = round(r)
        if i <= release or i >= end:
            continue
        point = at(ball,r)
        if point[0] > length-.22 or math.dist(point,at(goalies,r)) > 1.65:
            continue
        if any(math.dist(ball[i],p) < 2.1 for uid,p in players[i].items() if uid != keeper):
            continue
        if (fs[i]["ball"]["z"] or 0) < .25 or fs[i]["ball"]["z"] > 3.15:
            continue
        before = [x-y for x,y in zip(ball[i],ball[i-1])]
        after = [x-y for x,y in zip(ball[i+1],ball[i])]
        if math.dist(before,after) > max(.85, .21*math.hypot(*before)):
            touch = phase(r)
            break
    # Keep measured samples, including the first frame across the line.
    times = [release, *range(int(release)+1,end+1)]
    return dict(path=[[phase(r),*at(ball,r)] for r in times],
                keeper=[[phase(r),*at(goalies,r)] for r in [*range(0,math.ceil(release)),*times]],
                touch=touch, seconds=(end-release)/4)


def lookup(c, fid, sha, seq, side, scorer=None, diagram=None):
    if not re.fullmatch('[a-f0-9]{64}', sha or '') or not isinstance(seq,int):
        return
    path = ROOT / sha / f"{seq}.json"
    try:
        if not path.is_file():
            return
        d = json.loads(path.read_bytes())
        if d["fixture_id"] != fid:
            return
        starters = [p for p in d["frames"][8]["players"] if p["side"]==1-side and p["slot"]==0 and p["on_pitch"]]
        if len(starters)!=1:
            return
        uid = starters[0]["uid"]
        row = c.execute(text("""select s.person_uid, :keeper, n.name, p.shirt_number
            from match_replay_shots s left join match_players p on p.fixture_id=s.fixture_id
            and p.person_uid=:keeper left join people n on n.fm_uid=:keeper
            where s.fixture_id=:fid and s.seq=:seq and s.outcome='goal' and s.side=:side
            and (p.start_position is null or p.start_position='GK')"""),dict(fid=fid,seq=seq,side=side,keeper=uid)).first()
        if not row or (scorer and scorer != row[0]):
            return
        flight = analyse(d,side,row[1],row[0])
        if flight:
            flight.update(name=row[2] or "Goalkeeper",number=row[3])
            if diagram is not None:
                meta=path.with_name("events.map")
                info=json.loads(meta.read_bytes()).get(str(seq),{}) if meta.is_file() else {}
                defence(c,fid,side,uid,d,diagram,flight,info)
            return flight
    except (OSError,ValueError,TypeError,KeyError,IndexError,ArithmeticError):
        return


def note(flight):
    return f"{flight['name']} appeared to get a touch, but the ball went in."


def defence(c, fid, side, keeper, d, diagram, flight, info):
    """Align both teams to the same event clock as the attacking steps."""
    fs = d["frames"]
    tick = fs[8]["tick"]
    sign = 1 if fs[8]["ball"]["y"] > 0 else -1
    length = d["pitch"]["length"]
    if diagram["length"] != length:
        return
    roster = {uid:(name,number) for uid,name,number in c.execute(text("""
        select m.person_uid,n.name,m.shirt_number from match_players m
        left join people n on n.fm_uid=m.person_uid where m.fixture_id=:fid
    """),dict(fid=fid))}
    def xy(x,y):
        return [round(length/2+sign*y,2),round(-sign*x,2)]
    lead = d.get("lead",[])
    rows = [{uid:xy(x,y) for uid,x,y in f["players"]} for f in lead]
    rows.extend({p["uid"]:xy(p["x"],p["y"]) for p in f["players"] if p["on_pitch"]} for f in fs)
    first = tick-8-len(lead)
    if any(f["tick"]!=first+i for i,f in enumerate(lead)):
        return
    actors = []
    for p in fs[8]["players"]:
        uid = p["uid"]
        if not p["on_pitch"] or not uid:
            continue
        name,number=roster.get(uid,(None,None))
        actors.append(dict(attacking=p["side"]==side, keeper=uid==keeper, number=number, contact=uid==info.get("touch"),
                           name=name if uid==info.get("touch") else None,
                           positions=[r.get(uid) for r in rows]))
    if not actors:
        return
    final = diagram["steps"][-1]
    save = info.get("save")
    if save and save["uid"]==keeper and len(diagram["steps"])==1:
        steps=[]
        for action in save["actions"]:
            name,number=roster.get(action["uid"],(None,None))
            if not name or not all(isinstance(v,(float,int)) for v in action["a"]+action["b"]):
                break
            if steps and math.dist(steps[-1]["b"],action["a"])>.6:
                steps.append(dict(kind="carry",a=steps[-1]["b"],b=action["a"],name=name,number=number))
            steps.append(dict(kind=action["kind"],a=action["a"],b=action["b"],seq=action["seq"],name=name,number=number))
        else:
            if steps and steps[-1]["kind"]=="attempt":
                # Locate closest approach on the recorded incoming flight.
                attempt=steps[-1]
                candidates=[]
                for i in range(1,9):
                    if fs[i]["tick"]<save["tick"] or keeper not in rows[len(lead)+i]:
                        continue
                    a,b=[xy(f["ball"]["x"],f["ball"]["y"]) for f in fs[i-1:i+1]]
                    pos=rows[len(lead)+i][keeper]
                    dx,dy=b[0]-a[0],b[1]-a[1]
                    t=max(0,min(1,((pos[0]-a[0])*dx+(pos[1]-a[1])*dy)/(dx*dx+dy*dy or 1)))
                    hit=[a[0]+t*dx,a[1]+t*dy]
                    candidates.append((math.dist(pos,hit),hit,fs[i]["tick"]-1+t))
                gap,hit,when=min(candidates,default=(99,None,None))
                if gap<1.8:
                    attempt["b"]=hit
                else:
                    when=save["tick"]+1
                steps.append(dict(kind="parry",a=attempt["b"],b=final["a"],name=flight["name"],
                                  number=flight["number"],clock=when))
                diagram["steps"]=[*steps,final]
                diagram["rebound_note"]=f"{flight['name']} parried {attempt['name']}’s shot and {final['name']} scored from the rebound."
                diagram["story"]=diagram["rebound_note"]
    # Map each action to the recorded release. Carries start at reception.
    releases={k["kick_tick"]:k["leaves_tick"] for k in d["kicks"] if k.get("event")}
    start = flight["keeper"][0][0]
    release = tick-8-start*flight["seconds"]*4
    final["clock"]=release
    steps=diagram["steps"]
    for s in steps[:-1]:
        t=info.get("ticks",{}).get(str(s.get("seq")))
        if t is not None:
            s["clock"]=releases.get(t,t+1)
    for i,s in enumerate(steps):
        if s["kind"]=="attempt" and i+1<len(steps):
            s["clock"]=min(s["clock"],steps[i+1]["clock"]-.4)
        if s["kind"]=="carry" and i and i+1<len(steps):
            a,b=steps[i-1].get("clock"),steps[i+1].get("clock")
            if a is not None and b is not None:
                travel=math.dist(steps[i-1]["a"],steps[i-1]["b"])/4
                s["clock"]=a+min(max(.5,travel),.8*(b-a))
    diagram["defence"]=dict(first=first,players=actors)
