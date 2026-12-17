"""Marquee commissions for the saved Luna agent."""

import json
import re
from contextlib import contextmanager

from app.extensions import db
from app.services.writer_answers import LOOKUP_LIMIT
from app.services.desk_agent import session
from app.services.story_writer import StoryError


def write(key, day, messages, notebook, limit=LOOKUP_LIMIT):
    world, library = db.engines["world"], db.engine

    @contextmanager
    def connections():
        with world.connect() as c, library.connect() as b:
            yield c, b

    def record(name, params, data):
        if not data or (isinstance(data, dict) and data.get("error")):
            return
        notebook.setdefault("answers_from_the_archive", []).append(
            {"question": name, "arguments": params, "answer": json.loads(json.dumps(data, default=str))}
        )

    prompt = messages[0]["content"]
    if len(messages) > 2:
        prompt += "\n" + messages[1]["content"]
        prompt += "\nYour previous draft\n" + messages[-2]["content"] + "\nDesk corrections\n" + messages[-1]["content"]
    try:
        result = session("Luna", key, day, prompt, connections, record=record, limit=0 if len(messages) > 2 else limit)
        # Literal paragraph breaks in otherwise valid JSON are common in feature copy.
        raw = result.output_text.strip()
        if raw.count("```") == 2 and "```json" in raw:
            raw = raw.split("```json", 1)[1].split("```", 1)[0]
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", raw):
            raise ValueError("Invalid control character in article")
        data = json.loads(raw, strict=False)
        if isinstance(data, dict) and data.get("spike") and not data.get("body"):
            return data  # the writer says the story cannot stand: article_writer._article spikes it
        if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("headline", "body")):
            raise ValueError("Invalid article")
        data["body"] = re.sub(r"(?im)^\s*(?:by\s+|[—–-]\s*)?Luna\s*$", "", data["body"]).strip()
        return data
    except Exception as exc:
        raise StoryError(
            f"Luna could not file the marquee story ({type(exc).__name__}). Check the agent and project."
        ) from exc
