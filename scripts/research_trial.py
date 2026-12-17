"""Private match trial. Investigations store follow-up questions separately. Pass archive directory, fixture ID, model and new output path."""

import argparse
import json
from pathlib import Path
import time
import sqlite3
import requests

from app.services import ai_settings as ai, archive_research as ar
from app import create_app
from app.extensions import db
from config import TestingConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("fixture", type=int)
    parser.add_argument("model")
    parser.add_argument("output", type=Path)
    briefs = parser.add_mutually_exclusive_group()
    briefs.add_argument("--editor", action="store_true", help="Five Ws plus one follow-up after the first lookups")
    briefs.add_argument("--five-ws", action="store_true", help="Explore who, what, when, where, why and how")
    briefs.add_argument("--world", action="store_true", help="Invite reporting beyond the fixture")
    parser.add_argument("--stats", action="store_true", help="Find the story with basic match stats")
    parser.add_argument(
        "--notebook", action="store_true", help="Let the writer select exact archive records to retain between requests"
    )
    parser.add_argument("--capacity", type=int, default=5, help="Notebook row limit, zero for unlimited")
    parser.add_argument("--reselect", action="store_true", help="Review all row labels before filing")
    parser.add_argument("--writer", type=int, help="Newsroom writer ID for a private assignment")
    parser.add_argument(
        "--feature", action="store_true", help="Commission tomorrow’s back-page feature for this fixture only"
    )
    parser.add_argument("--conference", type=Path)
    parser.add_argument("--item", type=int, help="One-based commission number")
    parser.add_argument("--investigate", action="store_true", help="Extended research and private reporter journal")
    parser.add_argument("--follow-up", action="store_true", help="Independent editor may reopen reporting twice")
    parser.add_argument("--challenge", action="store_true", help="Request a first editorial challenge before review")
    args = parser.parse_args()
    if args.challenge and not args.follow_up:
        parser.error("--challenge requires --follow-up")
    if args.follow_up and not args.investigate:
        parser.error("--follow-up requires --investigate")
    if args.investigate and not (args.writer and args.notebook and args.five_ws):
        parser.error("--investigate requires --writer --notebook --five-ws")
    if args.conference or args.item is not None:
        if not (
            args.conference
            and args.item
            and args.item > 0
            and args.writer
            and args.five_ws
            and args.notebook
            and not args.feature
        ):
            parser.error("Use --conference FILE --item N --five-ws --notebook --writer ID")
    if args.feature and not (args.five_ws and args.notebook and args.writer is not None):
        parser.error("--feature requires --five-ws, --notebook and --writer")
    if args.reselect and (not args.notebook or args.capacity <= 0):
        parser.error("--reselect requires a limited notebook")
    if args.editor and not args.notebook:
        parser.error("--editor requires --notebook")
    if args.capacity < 0:
        parser.error("Capacity cannot be negative")
    if args.output.exists():
        parser.error("Choose a new path")
    if ai.ai_model_provider(args.model) not in ("deepseek", "omlx"):
        parser.error("Specify an omlx: model or DeepSeek")
    key = ai.resolve_ai_api_key(model=args.model)
    if not key:
        parser.error("Missing key")

    def uri(name):
        return "sqlite:///file:" + str((args.archive / (name + ".sqlite3")).resolve()) + "?mode=ro&uri=true"

    TestingConfig.SQLALCHEMY_DATABASE_URI = uri("fm_archive")
    TestingConfig.SQLALCHEMY_BINDS = {"world": uri("fm_world")}
    app = create_app("testing")
    usage = []

    def complete(messages, research):
        url, headers, payload = ai.ai_request_config(
            model=args.model,
            api_key=key,
            messages=messages,
            max_tokens=1200 if research else 2400,
            temperature=0.65,
            response_format={"type": "json_object"} if research else None,
        )
        response = requests.post(url, headers=headers, json=payload, timeout=240)
        response.raise_for_status()
        result = response.json()
        choice = result["choices"][0]
        usage.append(
            dict(
                model=result.get("model"),
                phase="research" if research else "article",
                usage=result.get("usage"),
                finish=choice.get("finish_reason"),
            )
        )
        text = choice["message"]["content"] or ""
        if research:
            print(text[:1200] if not args.investigate else "Research decision", flush=True)
        return text

    with app.app_context(), db.engines["world"].connect() as c, db.engine.connect() as b:
        session = ar.Research.for_match(c, args.fixture, b)
        reporter = None
        if args.writer is not None:
            from app.services.newsroom import trial_byline

            clubs = {f"club:{session.fixture[side]}" for side in ("home_uid", "away_uid")}
            reporter = trial_byline(args.writer, session.day, clubs)
        commission = wire = None
        if args.conference:
            meeting = json.loads(args.conference.read_text())
            commission = meeting["editor"]["commissions"][args.item - 1]
            sheet = meeting["brief"]
            if sheet["table_as_of"] != str(session.day) or args.fixture not in [g["fixture"] for g in sheet["results"]]:
                parser.error("Fixture outside this briefing")
            wire = dict(
                morning=sheet["morning"],
                results=[[g["home"], g["score"], g["away"]] for g in sheet["results"]],
                table_columns="club played points goal_difference",
                table=[[x["name"], x["played"], x["points"], x["difference"]] for x in sheet["table"]],
            )
        journal = None
        earlier = []
        lessons = []
        if args.investigate:
            from app.services.reporters_journal import journal_for

            journal = journal_for(args.archive, args.writer)
            lessons = journal.lessons(session.day)
            earlier = journal.recall(session.day, clubs)
        start = time.monotonic()
        article = ar.file_match(
            session,
            complete,
            open_questions=earlier,
            lesson_codes=lessons,
            follow_up=args.follow_up,
            challenge=args.challenge,
            limit=16 if args.investigate else 8,
            with_stats=args.stats,
            notebook=args.notebook,
            capacity=args.capacity,
            world=args.world,
            five_ws=args.five_ws or args.editor,
            editor=args.editor,
            reselect=args.reselect,
            reporter=reporter,
            feature=args.feature,
            commission=commission,
            wire=wire,
        )
        if journal:
            try:
                journal.reflect(session, earlier, complete)
            except (requests.RequestException, ValueError, KeyError, IndexError, sqlite3.Error, OSError) as exc:
                print(f"Follow-up unavailable ({type(exc).__name__}). Keeping the draft.")
        record = dict(
            investigate=args.investigate,
            lesson_codes=lessons,
            model=args.model,
            world=args.world,
            five_ws=args.five_ws or args.editor,
            editor=args.editor,
            reselect=args.reselect,
            reporter=reporter,
            feature=args.feature,
            commission=commission,
            wire=wire,
            brief=session.brief(args.stats),
            trace=session.trace,
            notebook=session.notebook.export() if session.notebook else None,
            article=article,
            seconds=round(time.monotonic() - start, 1),
            calls=usage,
        )
        with args.output.open("x") as out:
            json.dump(record, out, ensure_ascii=False, indent=2)
        print(article)


if __name__ == "__main__":
    main()
