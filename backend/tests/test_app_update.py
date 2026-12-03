"""v3.3.3: in-app update. The APK is served only through a short-lived link (synthetic APK bytes)."""

import dataclasses
import json

from fastapi.testclient import TestClient

from acf import api, auth, db


def _client(settings, tmp_path, with_apk=True):
    s = dataclasses.replace(settings, apk_dir=tmp_path / "app")
    s.apk_dir.mkdir()
    if with_apk:
        (s.apk_dir / "acf-v9.9.9.apk").write_bytes(b"PK\x03\x04synthetic-apk")
        (s.apk_dir / "latest.json").write_text(json.dumps({"version": "9.9.9", "sha256": "ab" * 32}))
    c = db.connect(s.db_path)
    db.migrate(c)
    code = auth.new_enrollment_code(c, 15)
    c.close()
    client = TestClient(api.create_app(s))
    token = client.post("/api/v1/auth/enroll", json={"code": code, "device_name": "Pixel"}).json()["token"]
    return client, {"Authorization": f"Bearer {token}"}


def test_latest_and_download_through_a_short_lived_link(settings, tmp_path):
    client, h = _client(settings, tmp_path)
    assert client.get("/api/v1/app/latest").status_code == 401
    j = client.get("/api/v1/app/latest", headers=h).json()
    assert j["available"] and j["version"] == "9.9.9" and j["bytes"] == 17
    link = client.post("/api/v1/app/download-link", headers=h).json()
    assert link["version"] == "9.9.9" and link["path"].startswith("/api/v1/app/apk/") and link["expires_in_s"] == 600
    r = client.get(link["path"])  # the phone's browser: no device token, only the link
    assert r.status_code == 200 and r.content == b"PK\x03\x04synthetic-apk"
    assert r.headers["content-type"] == "application/vnd.android.package-archive"
    assert "auckland-smart-car-finder-v9.9.9.apk" in r.headers["content-disposition"]


def test_wrong_old_or_expired_links_are_refused(settings, tmp_path, monkeypatch):
    client, h = _client(settings, tmp_path)
    assert client.get("/api/v1/app/apk/guess").status_code == 404
    first = client.post("/api/v1/app/download-link", headers=h).json()["path"]
    second = client.post("/api/v1/app/download-link", headers=h).json()["path"]
    assert client.get(first).status_code == 404  # a new link replaces the old one
    assert client.get(second).status_code == 200
    real = api.time.time
    monkeypatch.setattr(api.time, "time", lambda: real() + 601)
    assert client.get(second).status_code == 404


def test_no_apk_on_the_server(settings, tmp_path):
    client, h = _client(settings, tmp_path, with_apk=False)
    assert client.get("/api/v1/app/latest", headers=h).json()["available"] is False
    assert client.post("/api/v1/app/download-link", headers=h).status_code == 404
