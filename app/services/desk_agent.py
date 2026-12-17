"""Fresh sessions with bounded read-only archive access."""

import json
from functools import partial
from app.services import desk_tools, writer_answers
from app.services.archive_research import Research


def session(agent_name, key, day, prompt, connections, record=None, connect=False, limit=18, evidence=None):
    from openai import OpenAI

    if not key:
        raise ValueError("This agent needs the project's OpenAI key.")
    agents = OpenAI(api_key=key, timeout=100, max_retries=0).beta.agents
    matches = [a for a in agents.list() if a.name == agent_name]
    if len(matches) != 1:
        raise ValueError(f"Expected one {agent_name} agent in this project.")
    agent = agents.retrieve(matches[0].id)
    if agent.name != agent_name or (agent.multi_agent and agent.multi_agent.enabled):
        raise ValueError("Check the saved agent settings.")
    if connect and not agent.tools:
        agents.update(agent.id, tools=list(desk_tools.definitions(agent_name)))
        agent = agents.retrieve(agent.id)
    tools = desk_tools.menu(agent_name)
    if len(agent.tools) != len(tools) or {t.name for t in agent.tools if t.type == "function"} != set(tools):
        raise ValueError("Check the agent’s archive tools.")
    remaining = limit
    previews = writer_answers.WriterAnswers() if agent_name == "Luna" else None
    if previews and limit:
        prompt += "\n" + writer_answers.GUIDE

    def answer(name, params):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            if remaining < -3 or agent_name not in ("Margot Vale", "Luna", "Vera Sokolov"):
                raise ValueError("Archive request limit exceeded.")
            return json.dumps({"error": "Lookup budget exhausted. File now using evidence already obtained."})
        def fetch():
            with connections() as (world, library):
                return desk_tools.lookup(Research(world, day, library), name, params)

        try:
            if previews:
                data = previews.ask(name, params, fetch)
            else:
                data = evidence(name, params, fetch) if evidence else fetch()
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            data = {"error": "Check the identifier, date and available sections."}
        if record:
            record(name, params, data)
        return writer_answers.encode(data) if previews else json.dumps(data, default=str, ensure_ascii=False)

    with agents.sessions.create(
        agent_id=agent.id,
        environment={"type": "none"},
        input=prompt,
        stream=True,
        tool_handlers={k: partial(answer, k) for k in tools},
    ) as stream:
        return stream.get_final_result()
