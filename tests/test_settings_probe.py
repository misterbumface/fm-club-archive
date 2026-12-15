"""The settings page asks the picture and model servers at once and never waits out their timeouts (15 Dec 2026)."""
import time

import pytest

from app import create_app
from app.extensions import db
from app.routes import settings


@pytest.fixture()
def settings_app():
    flask_app = create_app("testing")
    with flask_app.app_context():
        db.create_all()
        yield flask_app
        db.session.remove()
        db.drop_all()


def test_slow_servers_do_not_hold_the_settings_page(settings_app, monkeypatch):
    app = settings_app
    settings._ASKED.clear()
    settings._ASKING.clear()
    monkeypatch.setattr(settings, "ASK_FOR", 0.3)
    monkeypatch.setattr(settings, "ASK_IN_THREADS", True)
    calls = []

    def slow():
        calls.append(1)
        time.sleep(2)
        return {"create": ["a model"], "edit": []}
    monkeypatch.setattr(settings.picture_makers, "invoke_models", slow)
    client = app.test_client()
    t = time.monotonic()
    assert client.get("/settings/").status_code == 200
    assert time.monotonic() - t < 1.5
    client.get("/settings/")  # still asking: no second question
    assert len(calls) == 1
    settings._ASKING["invoke"].join(3)
    assert "a model" in client.get("/settings/").get_data(as_text=True)  # the late answer, kept
    assert len(calls) == 1
    for job in settings._ASKING.values():  # nothing may outlive the test
        job.join(5)
    settings._ASKED.clear()
    settings._ASKING.clear()
