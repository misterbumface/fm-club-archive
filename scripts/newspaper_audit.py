"""Resumable read-only published article audit. Run from repo with PYTHONPATH=."""

import argparse
import fcntl
import json
import logging
import random
import time
import traceback
from collections import Counter
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path

from app import create_app
from app.extensions import db
from app.services import ai_settings as ai, article_writer as aw, editorial_evidence as ee, fact_check as fc
from app.services import idle_research as ir
from config import TestingConfig


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, default=str))
    tmp.replace(path)


def snapshot(out):
    path = out / "published.json"
    published = ir.Article.query.join(ir.Issue).filter(ir.Issue.status == "published")
    latest = published.with_entities(db.func.max(ir.Issue.publication_date)).scalar()
    if not latest:
        raise RuntimeError("No published articles")
    start = latest - timedelta(days=6)
    if path.exists():
        saved = json.loads(path.read_text())
        if not saved or max(a["day"] for a in saved) != str(latest) or min(a["day"] for a in saved) < str(start):
            raise RuntimeError("Use a fresh output folder for the current publication week")
    else:
        rows = published.filter(ir.Issue.publication_date.between(start, latest)).order_by(ir.Article.id).all()
        data = [
            dict(
                id=a.id,
                issue=a.issue_id,
                day=str(a.issue.publication_date),
                outlet=a.issue.edition_name,
                cutoff=str(a.issue.knowledge_cutoff or a.issue.publication_date),
                headline=a.headline,
                standfirst=a.standfirst or "",
                body=a.body or "",
                byline=a.byline,
                writer_id=a.writer_id,
                model=a.model,
                lead=a.lead,
            )
            for a in rows
        ]
        save(path, data)
        db.session.remove()
    return json.loads(path.read_text())


class Failures(logging.Handler):
    def emit(self, record):
        if record.getMessage().startswith("fact check failed:"):
            self.failed = True


def check(a, full, model, errors):
    pub = date.fromisoformat(a["cutoff"])
    lead = aw.lead_from_dict(a["lead"]) if a["lead"] else aw.Lead("legacy", a["headline"], pub, 0)
    until = aw._as_of(lead, pub)
    text = aw._all_text(a)
    output = dict(id=a["id"], until=str(until), findings=[], coverage="brief" if a["lead"] else "legacy")
    if not full:
        key = (a["lead"] or {}).get("research_key")
        if key and key.startswith("journalist:"):
            note = ir.ResearchNote.query.filter_by(key=key).first()
            output["research"] = (
                "missing"
                if not note
                else ("eligible" if ir.verified_clips(note, lead, {"id": a["writer_id"]}) else "excluded")
            )
        with db.engines["world"].connect() as conn:
            n = dict(story=dict(kind=lead.kind.replace("_", " "), date=str(lead.date), facts=lead.facts))
            sides = aw._sides(conn, lead)
            if 1 <= len(sides) <= 2:
                n["recent_results"] = ee.recent_results(conn, sides, until)
            output["findings"] = [asdict(f) for f in ee.review(text, n)]
        return output
    with db.engines["world"].connect() as conn:
        try:
            n = aw.article_notebook(conn, lead, pub)
        except Exception as exc:
            output["coverage"] = "limited " + type(exc).__name__
            n = dict(story=dict(kind=lead.kind, date=str(lead.date), facts=lead.facts))
        game = aw._game(conn, lead)
    if ai.ai_model_provider(model) != "omlx":
        raise RuntimeError("Only oMLX is allowed")
    errors.failed = False
    claims = fc.claims(model, ai.resolve_ai_api_key(None, model=model), text, n)
    if errors.failed or not claims:
        raise RuntimeError("Extraction failed or no claims returned")
    with db.engines["world"].connect() as conn:
        checker = fc.Checker(conn, until, game)
        checks = list(ee.model_checks(checker, claims, text))
        output["counts"] = Counter(f.verdict for f in checks)
        output["findings"] = [asdict(f) for f in aw._faults(lead, fc.problems(checks)) if f.sentence in text]
        output["unmatched"] = sum(f.sentence not in text for f in checks)
        output["model"] = model
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("mode", choices=["offline", "local"])
    args = parser.parse_args()
    folder = args.out / args.mode
    folder.mkdir(parents=True, exist_ok=True)
    lock = (folder / ".lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def uri(name):
        return "sqlite:///" + (args.archive / (name + ".sqlite3")).resolve().as_uri() + "?mode=ro&uri=true"

    TestingConfig.SQLALCHEMY_DATABASE_URI = uri("fm_archive")
    TestingConfig.SQLALCHEMY_BINDS = {"world": uri("fm_world")}
    app = create_app("testing")
    errors = Failures()
    app.logger.addHandler(errors)
    with app.app_context():
        articles = snapshot(args.out)
        random.Random(2064).shuffle(articles)
        model = ai.get_papers_model()
        full = args.mode == "local"
        if full and not model.startswith("omlx:"):
            raise RuntimeError("Expected the configured local oMLX model")
        print(len(articles), args.mode, model, flush=True)
        for _attempt in range(3 if full else 1):
            consecutive = 0
            for i, a in enumerate(articles):
                dest = folder / f"{a['id']}.json"
                if dest.exists():
                    continue
                started = time.time()
                try:
                    result = check(a, full, model, errors)
                    result["seconds"] = round(time.time() - started, 2)
                    save(dest, result)
                    consecutive = 0
                    if full or i % 250 == 0:
                        print(i + 1, a["id"], result["seconds"], len(result["findings"]), flush=True)
                except Exception:
                    traceback.print_exc()
                    print("failed", a["id"], flush=True)
                    consecutive += 1
                    if full and consecutive >= 3:
                        time.sleep(120)
                finally:
                    db.session.remove()
            if all((folder / f"{a['id']}.json").exists() for a in articles):
                break
        print("Finished", len(list(folder.glob("*.json"))), flush=True)


if __name__ == "__main__":
    main()
