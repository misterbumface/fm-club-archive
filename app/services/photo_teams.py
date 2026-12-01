"""The teams a photo shows, found for it (22 Nov 2026): a Copa photo of Colombia v Argentina illustrated Argentina v Mexico.

A photo of the archive's own tournament or league pool names its teams in its caption ("a Greece striker in the Greece home
kit"): those are read from it. An uploaded photo, or one from the old archive, is shown to a local vision model with the
teams it may show (its competition's, its club and their opponents, its match's two), and the model names the ones whose
shirts it sees; an answer it is not sure of tags nothing. A club's pool and a player's photos follow their subject already
and are left alone. Each photo is looked at once (``CHECKED`` in its tags); one the model could not be asked about (oMLX
busy, 507) is tried again on the next run. The gallery's "Teams in it" field corrects a tag by hand.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import re
import threading
from datetime import timedelta
from pathlib import Path
from typing import Callable

import requests
from flask import current_app

from app.extensions import db
from app.models.archive_image import ArchiveImage
from app.services import world_images

log = logging.getLogger(__name__)

MODEL = "omlx:gemma-4-31B-it-oQ4e-mtp"  # 22 Nov 2026: right on both test photos, under a second a photo once loaded
MODEL_SETTING = "photo_teams_model"
CHECKED = "teams-checked"
GUESSED = "teams-guessed"  # the model's teams, until confirmed in the gallery (it is right about two times in three)
KINDS = ("photograph", "matchday", "trophy")  # a "trophy" upload is often a team's photo (Spain's Euro celebration)
SIDE = 768  # the longest side sent to the model
RECENT_DAYS = 400  # a league's or a club's teams: those it played in this long before the game date
TIMEOUT = 180  # the first photo loads the model

RULES = ("You look at a football photograph and say which teams' players are in it, from the shirts (colours, crests, flags). "
         "Choose only from the list. Answer only with JSON: {\"teams\": [names from the list], \"sure\": true|false, "
         "\"why\": \"a few words\"}. If you cannot tell, answer {\"teams\": [], \"sure\": false}.")


class NotAsked(RuntimeError):
    """The model could not be asked; the photo is tried again on the next run."""


def model() -> str:
    """The vision model: the setting ``photo_teams_model`` when set, else the local Gemma 4 Q4."""
    from app.services.site_publish import setting

    return setting(MODEL_SETTING) or MODEL


def checked(image: ArchiveImage) -> bool:
    return CHECKED in (image.tags_json or [])


def guessed(image: ArchiveImage) -> bool:
    return GUESSED in (image.tags_json or [])


def _mark(image: ArchiveImage, *tags: str) -> None:
    """A new list, or the database does not see the change."""
    image.tags_json = [*(image.tags_json or []), *(tag for tag in (CHECKED, *tags) if tag not in (image.tags_json or []))]


def confirm(image: ArchiveImage) -> None:
    """The teams were set or confirmed by hand: no longer the model's guess."""
    image.tags_json = [tag for tag in (image.tags_json or []) if tag != GUESSED] + ([] if checked(image) else [CHECKED])


def _subject(image: ArchiveImage) -> str | None:
    return next((link.world_ref for link in image.links if link.relation == "subject" and link.world_ref), None)


def candidates(ref: str) -> dict[str, int]:
    """The teams a photo of this subject may show, name -> uid: a match's two sides; a competition's teams (of its recent
    games); a club and the teams it played lately."""
    from sqlalchemy import text

    from app.models import world as world_models
    from app.services import world_queries as q

    kind, _, rest = ref.partition(":")
    with db.engines[world_models.BIND].connect() as c:
        def names(uids) -> dict[str, int]:
            marks = ",".join(str(int(u)) for u in uids) or "0"
            return {r[1]: r[0] for r in c.execute(text(f"select fm_uid, name from teams where fm_uid in ({marks})"))}

        if kind == "match":
            return names(rest.split(":")[1:3])
        today = q.game_date(c)
        since = str(today - timedelta(days=RECENT_DAYS)) if today else "1900-01-01"
        uid = int(rest.split(":")[0]) if rest.split(":")[0].isdigit() else None
        if uid is None:
            return {}
        if kind == "competition":
            rows = c.execute(text("select distinct home_uid, away_uid from fixtures where competition_uid = :u and date >= :s"), {"u": uid, "s": since})
            return names({t for r in rows for t in r})
        if kind == "club":
            rows = c.execute(text("select distinct home_uid, away_uid from fixtures where (home_uid = :u or away_uid = :u) and date >= :s"),
                             {"u": uid, "s": since})
            return names({uid} | {t for r in rows for t in r})
    return {}


def from_caption(caption: str | None, teams: dict[str, int]) -> list[str]:
    """The candidate teams a caption names, the longest names first so "Real Madrid" is not read as "Madrid"."""
    found, text = [], " " + (caption or "") + " "
    for name in sorted(teams, key=len, reverse=True):
        pattern = r"(?<![\w])" + re.escape(name) + r"(?![\w])"
        if re.search(pattern, text):
            found.append(name)
            text = re.sub(pattern, " ", text)
    return found


def from_file_name(file_name: str | None, teams: dict[str, int]) -> list[str]:
    """The candidate teams an uploaded file's name gives: a full name ("leeds-united-v-burnley.jpg"), a word only one of
    them has ("leeds", "burnley"), or initials ("qpr", "wba"). Its words are split at - _ . and spaces."""
    stem = re.sub(r"\.[a-z0-9]+$", "", (file_name or "").lower())
    words = [w for w in re.split(r"[\s\-_.,+()]+", stem) if w]
    if not words:
        return []
    found = [name for name in from_caption(" ".join(words), {name.lower(): uid for name, uid in teams.items()})]
    found = [next(n for n in teams if n.lower() == name) for name in found]
    common = {"city", "united", "town", "fc", "afc", "club", "athletic", "rovers", "wanderers", "county", "albion", "real", "sporting", "the", "and", "de", "v", "vs"}

    def name_words(name: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", name.lower())

    for word in words:
        if any(word in name_words(name) for name in found):
            continue
        initials = [name for name in teams if len(word) >= 2 and "".join(w[0] for w in name_words(name) if w not in ("and", "of")) == word]
        owners = initials or ([name for name in teams if word in name_words(name)] if len(word) >= 4 and word not in common else [])
        if len(owners) == 1 and owners[0] not in found:
            found.append(owners[0])
    return found


def tag_upload(image: ArchiveImage, file_name: str | None) -> list[str]:
    """An uploaded photo whose file name names its teams: tagged from it at once, sure, and not shown to the model."""
    ref = _subject(image)
    if image.kind not in KINDS or not ref or ref.startswith("person:"):
        return []
    teams = candidates(ref)
    names = from_file_name(file_name, teams)
    if names:
        world_images.set_teams(image.id, ", ".join(names), uids={name: teams[name] for name in names})
        _mark(image)
        db.session.commit()
    return names


def _file(url: str) -> Path | None:
    """The picture's file: the archive's generated folder, else the app's static folder; None when it is not there."""
    if url.startswith("/static/generated/"):
        root = Path(current_app.config["GENERATED_DIR"])
        path = (root / url[len("/static/generated/"):]).resolve()
        if not path.is_relative_to(root.resolve()):
            return None
    elif url.startswith("/static/"):
        path = Path(current_app.static_folder) / url[len("/static/"):]
    else:
        return None
    return path if path.is_file() else None


def _jpeg(path: Path) -> bytes:
    from PIL import Image

    picture = Image.open(path).convert("RGB")
    picture.thumbnail((SIDE, SIDE))
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def ask_model(picture: bytes, teams: list[str], chosen: str | None = None) -> list[str]:
    """The teams the model sees in the photo, from the list; [] when it is not sure. NotAsked when it cannot be asked."""
    from app.services.ai_settings import ai_request_config, chat_content

    messages = [{"role": "system", "content": RULES},
                {"role": "user", "content": [{"type": "text", "text": "Possible teams: " + ", ".join(sorted(teams))},
                                             {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(picture).decode()}}]}]
    url, headers, payload = ai_request_config(model=chosen or model(), api_key="", messages=messages, max_tokens=200, temperature=0.1)
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise NotAsked(f"the model could not be reached: {exc}") from exc
    if response.status_code != 200:
        raise NotAsked(f"the model answered {response.status_code}: {response.text[:200]}")
    try:
        answer = json.loads(chat_content(response.json())[0])
    except (KeyError, IndexError, TypeError, ValueError):
        return []
    if not isinstance(answer, dict) or answer.get("sure") is not True:
        return []
    return [name for name in answer.get("teams") or [] if name in teams]


def tag(image: ArchiveImage, ask: Callable[[bytes, list[str]], list[str]] = ask_model) -> list[str] | None:
    """Find the teams one photo shows and keep them; None when it is left alone (not a tournament, league or uploaded photo)."""
    ref = _subject(image)
    if (image.kind not in KINDS or not ref or ref.startswith("person:") or (image.source == "generated" and not ref.startswith("competition:"))
            or (image.kind == "trophy" and image.source != "upload")):
        _mark(image)
        return None
    teams = candidates(ref)
    if image.source == "generated":
        names, by_model = from_caption(image.caption, teams), False
    else:
        path = _file(image.url)
        if path is None or not teams:
            _mark(image)
            return None
        names, by_model = ask(_jpeg(path), list(teams)), True
    if names:
        world_images.set_teams(image.id, ", ".join(names), uids={name: teams[name] for name in names})
    _mark(image, *([GUESSED] if names and by_model else []))
    return names


def tag_all(progress: Callable[[str], None] = log.info, ask: Callable[[bytes, list[str]], list[str]] = ask_model) -> dict[str, int]:
    """Every photo not looked at yet, the uploads by the model. Stops asking the model when it cannot be asked."""
    counts = {"looked at": 0, "tagged": 0, "left for later": 0}
    pending = [image for image in ArchiveImage.query.filter(ArchiveImage.kind.in_(KINDS), ArchiveImage.is_active.is_(True)).all()
               if not checked(image) and not world_images.teams_shown(image)]
    model_down = False
    for image in pending:
        if model_down and image.source != "generated":
            counts["left for later"] += 1
            continue
        try:
            names = tag(image, ask)
        except NotAsked as exc:
            progress(f"Teams in photos: {exc}; the uploaded photos wait for the next run")
            model_down = True
            counts["left for later"] += 1
            continue
        db.session.commit()
        counts["looked at"] += 1
        counts["tagged"] += bool(names)
        if names:
            progress(f"Photo #{image.id} shows {', '.join(names)}")
    return counts


_running = threading.Lock()


def start(app) -> bool:
    """Look at the new photos in the background; False when a run is going on already (or in tests: no model there)."""
    if app.testing or not _running.acquire(blocking=False):
        return False

    def run():
        try:
            with app.app_context():
                counts = tag_all()
                log.info("Teams in photos: %s", counts)
        except Exception:  # noqa: BLE001 - a background run must not take the app down
            log.exception("Teams in photos failed")
        finally:
            _running.release()

    threading.Thread(target=run, name="photo-teams", daemon=True).start()
    return True
