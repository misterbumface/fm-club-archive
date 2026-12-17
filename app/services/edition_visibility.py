"""One game clock for the archive newspapers and World Sport."""
from datetime import date

from flask import has_request_context, request

from app.extensions import db
from app.models import world
from app.models.world_soccer_issue import WorldSoccerIssue
from app.services.world_queries import game_date


def cutoff():
    if has_request_context() and "archive.edition_cutoff" in request.environ:
        return request.environ["archive.edition_cutoff"]
    with db.engines[world.BIND].connect() as connection:
        day = game_date(connection) or date.max  # legacy archives without an imported world
    if has_request_context():
        request.environ["archive.edition_cutoff"] = day
    return day


def visible(issue=WorldSoccerIssue):
    day = cutoff()
    return (issue.publication_date <= day) & (issue.knowledge_cutoff <= day)
