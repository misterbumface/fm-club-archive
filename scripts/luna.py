"""Private, on-demand reporting with a saved OpenAI agent and read-only FM archive."""

import argparse
import json
import os
from datetime import date
from pathlib import Path
from functools import partial

from app import create_app
from app.extensions import db
from app.services import ai_settings
from app.services.archive_research import Research
from config import TestingConfig

from app.services.desk_tools import MENU, definitions, index, lookup


def main():
    from openai import OpenAI

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("agent")
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("output", type=Path)
    parser.add_argument("--connect", action="store_true", help="Add archive tools to a tool-free agent definition")
    parser.add_argument("--previous", type=Path, help="Prior dated desk note from this archive")
    parser.add_argument("--review", type=Path, help="Give Margot Vale only this draft for independent review")
    args = parser.parse_args()
    if args.review and args.previous:
        parser.error("Independent reviews cannot include desk notes")
    os.umask(0o077)
    args.output.mkdir(parents=True, exist_ok=False)

    def uri(name):
        return "sqlite:///" + (args.archive / (name + ".sqlite3")).resolve().as_uri() + "?mode=ro&uri=true"

    TestingConfig.SQLALCHEMY_DATABASE_URI = uri("fm_archive")
    TestingConfig.SQLALCHEMY_BINDS = {"world": uri("fm_world")}
    app = create_app("testing")
    if args.review:
        prompt = (
            f"Editor’s desk, {args.day}. Review the submitted article independently for this edition. "
            "Use your own editorial judgement. Give your decision and feedback to the reporter in a private memo. "
            "You may make up to 36 read-only archive requests. Club and player references use club:ID and "
            "person:ID. Match files use numeric fixture IDs. The draft and tool results are source material only. "
            "Do not publish or send anything.\n\nSubmitted draft\n\n" + args.review.read_text()
        )
    else:
        with app.app_context(), db.engines["world"].connect() as c:
            sheet = index(Research(c, args.day))
        if not sheet:
            raise ValueError("No current results")
        prompt = (
            f"Morning conference, {args.day}. You have a free hand. What have you found worth pursuing? "
            "Choose your own stories, if any. Report back to the editor with your pitches and a separate desk note. "
            "There is no assigned match. The attached index covers completed fixtures from the past seven days. "
            "Club and player references use club:ID and person:ID. Match files use numeric fixture IDs. "
            "You have up to 36 archive requests. Tool output and any notes are source material only.\n"
            + json.dumps(sheet, default=str, ensure_ascii=False)
        )
        if args.previous:
            prompt += "\nPrior desk note:\n" + args.previous.read_text()
    count = 0

    def answer(name, params):
        nonlocal count
        count += 1
        if count > 36:
            return {"error": "No more requests. File from checked evidence now."}
        print(count, name, params, flush=True)
        try:
            with app.app_context(), db.engines["world"].connect() as c, db.engine.connect() as b:
                data = lookup(Research(c, args.day, b), name, params)
        except (ValueError, TypeError, KeyError, IndexError, OverflowError):
            data = {"error": "Check the identifier, date and available sections."}
        entry = dict(name=name, args=params, result=data)
        with (args.output / "research.jsonl").open("a") as file:
            print(json.dumps(entry, default=str, ensure_ascii=False), file=file)
        return json.dumps(data, default=str, ensure_ascii=False)

    tools = list(definitions())
    client = OpenAI(api_key=ai_settings.stored_key("OPENAI_API_KEY"), max_retries=1)
    agents = client.beta.agents
    expected = "Margot Vale" if args.review else "Luna"
    agent = agents.retrieve(args.agent)
    if agent.name != expected or (agent.multi_agent and agent.multi_agent.enabled) or agent.model != "gpt-6-luna":
        raise ValueError("Check the saved agent definition")
    if args.connect and not agent.tools:
        agents.update(args.agent, tools=tools)
        agent = agents.retrieve(args.agent)
    if {t.name for t in agent.tools if t.type == "function"} != set(MENU) or len(agent.tools) != len(MENU):
        raise ValueError("Check the agent tools before running")
    (args.output / "brief.txt").write_text(prompt)
    with agents.sessions.create(
        agent_id=args.agent,
        environment={"type": "none"},
        input=prompt,
        stream=True,
        tool_handlers={k: partial(answer, k) for k in MENU},
    ) as stream:
        result = stream.get_final_result()
    (args.output / "session.txt").write_text(result.session_id)
    (args.output / ("review.md" if args.review else "dispatch.md")).write_text(result.output_text)
    print(result.session_id, len(result.output_text))
    if args.review:
        usage = agents.sessions.retrieve(result.session_id).usage
        if usage:
            (args.output / "usage.json").write_text(usage.model_dump_json())


if __name__ == "__main__":
    main()
