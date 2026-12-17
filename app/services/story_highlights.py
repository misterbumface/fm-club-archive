"""Read-only, optional Motion Lab reels. Stories follow editorial choices. Match pages use verified fixtures."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from flask import abort, current_app, g, make_response, send_file
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.world import BIND
from app.services import match_replays


def _folder():
    if folder := current_app.config.get("HIGHLIGHTS_DIR"):
        return Path(folder)
    tool = match_replays.tool_dir()
    if tool:
        return tool / "news-reels" / match_replays.career_slug()
    return Path(current_app.instance_path) / "highlights"


def status():
    """Private settings summary. Opening this panel never triggers a capture."""
    try:
        tool = match_replays.tool_dir()
        if tool and (tool / "sync-replays").is_file():
            folder = _folder()
            ready = sum(1 for item in _catalog().values() if isinstance(item, dict)
                        and re.fullmatch(r"[a-f0-9]{64}", str(item.get("key")))
                        and (folder / (item["key"] + ".html")).is_file())
            return {"ready": ready}
    except (OSError, ValueError, TypeError):
        return None
    return None


def pipeline(mode, refs=()):
    """The optional private reader handles FM access. Only the edition needs capture to finish first."""
    try:
        tool = match_replays.tool_dir()
        if not tool or not (tool / "sync-replays").is_file():
            return False
        settings = match_replays.read_archive_settings(match_replays.ARCHIVE_DIR)
        database = match_replays._world_db()
        if not settings.save_file or not database or not Path(database).is_file():
            return False
        output = _folder()
        output.mkdir(parents=True, exist_ok=True)
        args = [str(tool / "sync-replays"), "capture" if mode == "before_press" else mode,
                match_replays.career(), database, Path(settings.save_file).stem, str(output), *refs]
        with (output / "refresh.log").open("ab") as log:
            if mode == "before_press":
                subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, timeout=30, check=True)
            else:
                process = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                if mode == "capture":
                    from app.services import match_text
                    match_text.schedule(process)
        return True
    except Exception:  # noqa: BLE001 - optional capture must never undo a sync or delay publication
        current_app.logger.exception("Optional replay job failed to start")
        return False


def prepare(refs=()):
    """Only the private edition job starts the optional converter. Never run it on a page request."""
    if pipeline("track", refs):
        return
    try:
        tool = match_replays.tool_dir()
        if not tool or not (tool / "build-highlights").is_file():
            return
        database = db.engines[BIND].url.database
        if not database or not Path(database).is_file():
            return
        output = _folder()
        output.mkdir(parents=True, exist_ok=True)
        with (output / "refresh.log").open("ab") as log:
            subprocess.Popen([str(tool / "build-highlights"), match_replays.career_slug(), database, str(output)],
                             stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError:
        current_app.logger.exception("Cannot start the optional highlights export")


def _catalog():
    if "story_reels" not in g:
        try:
            data = json.loads((_folder() / "index.json").read_text(encoding="utf-8"))
            g.story_reels = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            g.story_reels = {}
    return g.story_reels


def editorial_choices(leads):
    """Offer the editor only linked, played scoring matches with a captured body or a ready reel."""
    wanted = {ref for lead in leads if "preview" not in lead.kind for ref in lead.refs
              if re.fullmatch(r"match:\d{4}-\d{2}-\d{2}:\d+:\d+", ref)}
    if not wanted:
        return {}
    try:
        available = set(_catalog()) & wanted
        tool = match_replays.tool_dir()
        if tool:
            index = tool / "capture" / "careers" / match_replays.career_slug() / "index.jsonl"
            if index.is_file():
                with index.open(encoding="utf-8") as lines:
                    for line in lines:
                        try:
                            row = json.loads(line)
                            if row.get("has_body"):
                                ref = f"match:{row['date']}:{row['home']}:{row['away']}"
                                if ref in wanted:
                                    available.add(ref)
                        except (ValueError, KeyError, TypeError, AttributeError):
                            continue
        options = {}
        with db.engines[BIND].connect() as conn:
            for ref in sorted(available):
                _, day, home, away = ref.split(":")
                rows = conn.execute(text("""
                    select h.name, f.home_goals, f.away_goals, a.name from fixtures f
                    join teams h on h.fm_uid=f.home_uid join teams a on a.fm_uid=f.away_uid
                    where f.date=:day and f.home_uid=:home and f.away_uid=:away
                    and f.home_goals+f.away_goals > 0
                """), dict(day=day, home=int(home), away=int(away))).all()
                if len(rows) == 1:
                    h, x, y, a = rows[0]
                    options[ref] = f"{h} {x}–{y} {a} ({day})"
        return options
    except (OSError, ValueError, SQLAlchemyError, RuntimeError, OverflowError):
        return {}


def _matches(conn, ref, reel):
    # Local fixture IDs can change on reimport. Never select by headline or team alone.
    _, day, home, away = ref.split(":")
    rows = conn.execute(text("""
        select id, home_goals, away_goals from fixtures
        where date=:day and home_uid=:home and away_uid=:away
    """), dict(day=day, home=int(home), away=int(away))).all()
    if len(rows) != 1:
        return False
    fixture, x, y = rows[0]
    if reel["score"] != f"{x}-{y}" or not reel["goals"] or len(reel["goals"]) != x + y:
        return False
    goals = conn.execute(text("""
        select side, minute, added_time from goals
        where fixture_id=:fixture and kind in (0,1,2) order by seq
    """), dict(fixture=fixture))
    return reel["goals"] == [[side, f"{minute}" + (f"+{added}" if added else "") + "′"]
                              for side, minute, added in goals]


def story_highlights(article):
    catalog = _catalog()
    from app.services.edition_visibility import visible

    if not catalog or article.section == "Coming up" or article.issue.status != "published" or not visible(article.issue):
        return []
    refs = dict.fromkeys(link.world_ref for link in article.entity_links if link.world_ref in catalog)
    # Older articles predate editorial choices. New articles explicitly store a choice or null.
    decision = article.lead or {}
    if "replay_ref" in decision:
        refs = [ref for ref in refs if ref == decision["replay_ref"]]
    result = []
    for ref in refs:
        reel = catalog[ref]
        try:
            if not re.fullmatch(r"[a-f0-9]{64}", reel["key"]) or not re.fullmatch(
                r"match:\d{4}-\d{2}-\d{2}:\d+:\d+", ref
            ):
                continue
            if not (_folder() / (reel["key"] + ".html")).is_file():
                continue
            with db.engines[BIND].connect() as conn:
                if _matches(conn, ref, reel):
                    home, away = reel["teams"]
                    result.append(dict(key=reel["key"], title=f"{home} v {away}", count=len(reel["goals"]),
                                       poster=(_folder() / (reel["key"] + ".jpg")).is_file()))
        except (KeyError, TypeError, ValueError, OSError, SQLAlchemyError):
            continue  # An incomplete export must never prevent reading the paper.
    return result


def match_reel(fixture_id, maps=None):
    """Match access is independent of whether the editor commissioned a story."""
    catalog = _catalog()
    if not catalog or not fixture_id:
        return None
    try:
        with db.engines[BIND].connect() as conn:
            row = conn.execute(text("select date,home_uid,away_uid from fixtures where id=:id"),
                               {"id": fixture_id}).first()
            if not row:
                return None
            ref = f"match:{row[0]}:{row[1]}:{row[2]}"
            reel = catalog.get(ref)
            if (isinstance(reel, dict) and re.fullmatch(r"[a-f0-9]{64}", reel["key"])
                    and (_folder() / (reel["key"] + ".html")).is_file() and _matches(conn, ref, reel)):
                if maps:
                    from app.services.receiver_runs import receiver_runs
                    key = reel["key"]
                    return dict(reel, runs=receiver_runs(_folder() / (key + ".html"), key, maps))
                return reel
    except (KeyError, TypeError, ValueError, OSError, SQLAlchemyError):
        pass
    return None


def match_player(fixture_id, key):
    reel = match_reel(fixture_id)
    if not reel or reel["key"] != key:
        abort(404)
    return _player_response(key, match=True)


def highlight_player(article_id, key, poster=False):
    from app.models.world_soccer_article import WorldSoccerArticle

    article = db.session.get(WorldSoccerArticle, article_id)
    if article is None or not any(r["key"] == key for r in story_highlights(article)):
        abort(404)
    if poster:
        path = _folder() / (key + ".jpg")
        if not path.is_file():
            abort(404)
        return send_file(path, mimetype="image/jpeg", conditional=True)
    return _player_response(key)


def _player_response(key, match=False):
    try:
        body = (_folder() / (key + ".html")).read_bytes()
    except OSError:
        abort(404)
    if hashlib.sha256(body).hexdigest() != key:
        abort(404)
    if match:
        # Keep the exported file immutable. Only the match embed shares the outer goal selector.
        bridge = current_app.jinja_env.get_template("public/_match_player_bridge.js").render().encode()
        body += b"<script>" + bridge + b"</script>"
    response = make_response(body)
    response.headers["Content-Security-Policy"] = (
        "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
        "style-src 'unsafe-inline'; img-src data: blob:; frame-ancestors 'self'; base-uri 'none'"
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


def install(app):
    app.jinja_env.globals["match_reel"] = match_reel
    app.add_url_rule("/matches/<int:fixture_id>/highlights/<key>", view_func=match_player)
    app.jinja_env.globals["story_highlights"] = story_highlights
    app.add_url_rule("/story/<int:article_id>/highlights/<key>", view_func=highlight_player)
    app.add_url_rule("/story/<int:article_id>/highlights/<key>/poster.jpg", endpoint="highlight_poster",
                     view_func=highlight_player, defaults={"poster": True})
