"""National editions keep their local results and major news even on a short cycle."""

from app.services import story_leads_now as now

ROUNDUPS = {"league_round", "cup_round", "european_nights"}


def required(outlet, pool):
    nations = {b for b in outlet.beats if b.startswith("nation:")}
    if not nations:
        return set()
    keep = set()
    moves, bids, previews = [], [], []
    for lead in pool:
        if not nations.intersection(lead.beats):
            continue
        f = lead.facts
        if f.get("domestic_beat") and f["domestic_beat"] not in nations:
            continue
        if (
            lead.kind in ROUNDUPS | {"title_clinched", "fall"}
            or (lead.kind == "manager_out" and f.get("how") == "sacked")
            or (lead.kind == "title" and f.get("major_title"))
        ):
            keep.add(lead.key)
        elif lead.kind == "transfer":
            moves.append(lead)
            if major_move(f):
                keep.add(lead.key)
        elif lead.kind == "transfer_bid" and (f.get("fee_pounds") or 0) >= now.BID_FEE:
            bids.append(lead)
        elif lead.kind in {"preview", "tie_preview"} and f.get("european_weight"):
            previews.append(lead)
    # A completed deal outranks speculation. A bid is still a bid.
    if moves:
        keep.add(max(moves, key=lambda x: x.score).key)
    elif bids:
        keep.add(max(bids, key=lambda x: x.score).key)
    if previews:
        best = max(previews, key=lambda x: (x.facts["european_weight"], x.score))
        club_version = next(
            (lead for lead in pool if lead.kind == "club_preview" and best.refs and best.refs[0] in lead.refs), None
        )
        keep.add((club_version or best).key)
    return keep


def major_move(f):
    return (
        (f.get("fee_pounds") or 0) >= now.BID_FEE
        or (f.get("world_reputation") or 0) >= 8000
        or any("record" in angle for angle in f.get("angles", []))
    )


def bulletin(lead, outlet):
    # Missing fields in older imports must not take down the rest of the edition.
    try:
        return _render(lead, outlet)
    except (KeyError, TypeError, ValueError):
        return None


def _render(lead, outlet):
    """Render only primary lead fields. Never reuse text from a rejected draft."""
    f = lead.facts
    headline = lead.headline
    if lead.kind == "league_round":
        headline = f"{f['competition']} · {f['match_day']}"
        lines = [g["result"] for g in f["big_games"]] + (f.get("other_results") or [])
        lines += [
            "Top of the table\n" + "\n".join(f["table_top"]),
            "Bottom of the table\n" + "\n".join(f["table_bottom"]),
        ]
    elif lead.kind in {"cup_round", "european_nights"}:
        lines = f["results"]
    elif lead.kind == "transfer":
        lines = [
            f"{f['player']} joined {f['to']}"
            + (f" from {f['from']}" if f.get("from") else "")
            + (" on loan" if f.get("kind") == "Loan" else "")
            + f" on {lead.date:%-d %B %Y}."
        ]
    elif lead.kind == "transfer_bid":
        lines = [f"{f['bidder']} submitted an offer for {f['player']} on {f['bid_date']}. Bid status: {f['status']}."]
    elif lead.kind == "manager_out":
        lines = [f"{f['club']} sacked {f['manager']} on {f['on']}.", f.get("record")]
    elif lead.kind in {"preview", "tie_preview", "club_preview"}:
        lines = [f"{f['home']} face {f['away']} in the {f['competition']} on {f['date']}."]
    elif lead.kind == "club_report":
        lines = [
            f"{f['date']} · {f['competition']}",
            f"{f['home']} {f['score']} {f['away']}",
            *(f.get("goals") or []),
            f.get("the_tie"),
        ]
    elif lead.kind == "title":
        lines = [
            f"{f['winner']} won the {f['competition']} on {f['decided_on']}.",
            f"Runners-up · {f['runner_up']}" if f.get("runner_up") else None,
        ]
    elif lead.kind == "title_clinched":
        lines = [
            f"{f['champions']} secured the title on {f['title_won_on']}.",
            f"They stand {f['points_clear_of_second']} points ahead of {f['second']}.",
        ]
    elif lead.kind == "fall":
        lines = [
            f"{f['club']} have been relegated from the {f['league']}.",
            f"The club have won {f['major_titles']} league and continental titles.",
        ]
    else:
        return None
    return dict(
        headline=headline,
        body="\n\n".join(str(line) for line in lines if line),
        standfirst="",
        byline=outlet.byline or "Sports desk",
        model="archive-desk",
        notebook={},
    )
