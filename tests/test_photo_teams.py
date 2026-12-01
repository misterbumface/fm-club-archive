# ruff: noqa: F811  (pytest fixtures imported from test_world_pages)
"""The teams a photo shows (22 Nov 2026): a Copa photo of Colombia v Argentina illustrated Argentina v Mexico."""

from datetime import date

from PIL import Image

from app.extensions import db
from app.models.archive_image import ArchiveImage, ArchiveImageLink
from app.services import photo_teams, world_images
from tests.test_world_images import pictures  # noqa: F401
from tests.test_world_pages import ARSENAL, CHELSEA, LEAGUE, LIVERPOOL, app, small_world  # noqa: F401


def _photo(app, url: str, source: str, ref: str, caption: str | None = None, kind: str = "matchday") -> ArchiveImage:
    image = ArchiveImage(url=url, kind=kind, source=source, caption=caption)
    entity, uid = ref.split(":")[:2]
    image.links.append(ArchiveImageLink(entity_type=entity, entity_id=int(uid) if uid.isdigit() else 0, relation="subject", world_ref=ref))
    db.session.add(image)
    db.session.commit()
    return image


def test_a_photo_with_teams_illustrates_only_their_stories(app, small_world):
    image = _photo(app, "/static/generated/world/photos/competition-11-a.png", "upload", f"competition:{LEAGUE}")
    assert world_images.fits(image, {CHELSEA})  # no teams: any story of its competition
    image, unknown = world_images.set_teams(image.id, "Chelsea, Arsenal, Nowhere Rovers")
    assert unknown == ["Nowhere Rovers"] and world_images.teams_shown(image) == {CHELSEA, ARSENAL}
    assert world_images.fits(image, {CHELSEA, ARSENAL}, {CHELSEA, ARSENAL})  # their match
    assert not world_images.fits(image, {CHELSEA, LIVERPOOL}, {CHELSEA, LIVERPOOL})  # another match of one of them
    assert world_images.fits(image, {CHELSEA}) and not world_images.fits(image, {LIVERPOOL})  # a story about one of them; not another's
    assert world_images.fits(image, set())  # a story that names no team (a round-up)
    assert world_images.story_teams([f"match:2063-09-01:{CHELSEA}:{LIVERPOOL}", f"club:{CHELSEA}"]) == ({CHELSEA}, {CHELSEA, LIVERPOOL})
    assert world_images.images_of(f"club:{CHELSEA}") == []  # the teams it shows give it to no club's pool
    world_images.set_teams(image.id, "")
    assert world_images.teams_shown(image) == set()


def test_the_pool_photos_are_read_from_their_captions_and_the_uploads_by_the_model(app, small_world, pictures):
    generated = _photo(app, "/static/generated/world/photos/competition-11-b.png", "generated", f"competition:{LEAGUE}",
                       "Premier Division: a Chelsea striker in the Chelsea home kit holding off an Arsenal defender")
    folder = app.config["GENERATED_DIR"] / "world" / "photos"
    folder.mkdir(parents=True)
    Image.new("RGB", (1200, 800), "blue").save(folder / "competition-11-c.png")
    upload = _photo(app, "/static/generated/world/photos/competition-11-c.png", "upload", f"competition:{LEAGUE}")
    player = _photo(app, "/static/generated/world/photos/person-1-d.png", "generated", "person:1", "Scoring against Arsenal", kind="photograph")
    seen = {}

    def ask(picture: bytes, teams: list[str]) -> list[str]:
        seen["teams"], seen["size"] = sorted(teams), Image.open(__import__("io").BytesIO(picture)).size
        return ["Liverpool"]

    counts = photo_teams.tag_all(lambda text: None, ask)
    assert world_images.teams_shown(generated) == {CHELSEA, ARSENAL}
    assert world_images.teams_shown(upload) == {LIVERPOOL} and "Chelsea" in seen["teams"] and max(seen["size"]) == photo_teams.SIDE
    assert world_images.teams_shown(player) == set() and photo_teams.checked(player)  # a player's photo follows him
    assert counts["tagged"] == 2 and photo_teams.tag_all(lambda text: None, ask)["looked at"] == 0  # once each


def test_a_busy_model_leaves_the_uploads_for_the_next_run(app, small_world, pictures):
    folder = app.config["GENERATED_DIR"] / "world" / "photos"
    folder.mkdir(parents=True)
    Image.new("RGB", (100, 100)).save(folder / "competition-11-e.png")
    upload = _photo(app, "/static/generated/world/photos/competition-11-e.png", "upload", f"competition:{LEAGUE}")

    def busy(picture, teams):
        raise photo_teams.NotAsked("the model answered 507")

    assert photo_teams.tag_all(lambda text: None, busy)["left for later"] == 1 and not photo_teams.checked(upload)
    assert photo_teams.from_caption("Real Madrid fans in Madrid", {"Real Madrid": 1, "Madrid": 2}) == ["Real Madrid", "Madrid"]
    assert date  # noqa: B018


def test_the_gallery_picker_offers_the_subject_teams_and_saves_them(app, small_world):
    image = _photo(app, "/static/generated/world/photos/competition-11-f.png", "upload", f"competition:{LEAGUE}")
    client = app.test_client()
    page = client.get("/desk/gallery").get_data(as_text=True)
    assert 'class="btn pick-teams"' in page and '"Chelsea"' in page  # the competition's teams, for the picker
    answer = client.post(f"/images/{image.id}/teams", data={f"teams-{image.id}": "Chelsea, Arsenal"},
                         headers={"X-Requested-With": "picker"}).get_json()
    assert sorted(answer["teams"]) == ["Arsenal", "Chelsea"] and answer["unknown"] == []


def test_competition_pictures_go_round_the_clubs_and_upload_names_give_teams(app, small_world, monkeypatch):
    """22 Nov 2026: the number on the Desk is new pictures, and each shows the club with the fewest; a file name names its teams."""
    import io as io_module

    from app.services import article_pictures
    from app.services import world_queries as q

    def fake_draw(prompt, seed):
        out = io_module.BytesIO()
        Image.new("RGB", (64, 40)).save(out, format="PNG")
        return out.getvalue()

    monkeypatch.setattr(article_pictures, "_draw", fake_draw)
    monkeypatch.setattr(article_pictures, "COMPETITION_SCENES", ("a {team} striker shooting past a {rival} defender",))
    with db.engines["world"].connect() as c:
        clubs = {row["fm_uid"] for row in q.league_clubs(c, LEAGUE)}
    assert len(clubs) >= 3
    assert article_pictures.draw_competition_pictures(LEAGUE, len(clubs)) == len(clubs)
    counts = article_pictures.team_counts(LEAGUE)
    assert set(counts) == clubs and max(counts.values()) - min(counts.values()) <= 1  # every club in turn, none twice ahead
    teams = photo_teams.candidates(f"competition:{LEAGUE}")
    assert photo_teams.from_file_name("chelsea-v-arsenal_2.jpg", teams) == ["Chelsea", "Arsenal"]
    assert photo_teams.from_file_name("IMG_2031.PNG", teams) == []
    upload = _photo(app, "/static/generated/world/photos/competition-11-g.png", "upload", f"competition:{LEAGUE}")
    assert photo_teams.tag_upload(upload, "Liverpool fans.jpg") == ["Liverpool"] and photo_teams.checked(upload)
    assert not photo_teams.guessed(upload)


def test_a_hidden_picture_can_come_back(app, small_world):
    image = _photo(app, "/static/generated/world/photos/competition-11-h.png", "upload", f"competition:{LEAGUE}")
    client = app.test_client()
    client.post(f"/images/{image.id}/hide")
    assert not db.session.get(ArchiveImage, image.id).is_active and "Unhide</button>" in client.get("/desk/gallery").get_data(as_text=True)
    client.post(f"/images/{image.id}/unhide")
    assert db.session.get(ArchiveImage, image.id).is_active
