"""Web UI server: security checks, uploads, jobs and result files."""

import http.client
import json
import threading
import time

import pytest

from reelscribe.ui import server as ui_server
from reelscribe.ui.server import make_server


@pytest.fixture
def ui(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(ui_server, "USER_TEMPLATE_DIR", tmp_path / "user-templates")
    settings.data["outputs"] = ["transcript", "review"]
    srv, app = make_server(settings, "127.0.0.1", 0, token="secret-token")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv.server_address[1], app
    app.jobs.shutdown()
    srv.shutdown()
    srv.server_close()


def call(port, method, path, body=None, token="secret-token", host=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    hdrs = dict(headers or {})
    if token:
        hdrs["X-Reelscribe-Token"] = token
    if host:
        hdrs["Host"] = host
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    ctype = resp.getheader("Content-Type") or ""
    return resp.status, (json.loads(data) if "json" in ctype and data else data), resp


def wait_for(port, job_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, job, _ = call(port, "GET", f"/api/jobs/{job_id}")
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_token_and_host_are_enforced(ui):
    port, _ = ui
    assert call(port, "GET", "/api/status", token=None)[0] == 401
    assert call(port, "GET", "/api/status", token="wrong")[0] == 401
    assert call(port, "GET", "/api/status", host="evil.example:80")[0] == 403
    assert call(port, "POST", "/api/jobs", {"source": "x"}, token=None)[0] == 401
    status, page, _ = call(port, "GET", "/", token=None)
    assert status == 401
    status, page, resp = call(port, "GET", "/?token=secret-token", token=None)
    assert status == 200 and b'content="secret-token"' in page
    assert "script-src 'self'" in resp.getheader("Content-Security-Policy")
    assert call(port, "GET", "/static/app.js", token=None)[0] == 200
    assert call(port, "GET", "/static/../server.py", token=None)[0] == 404


def test_status(ui):
    port, _ = ui
    status, data, _ = call(port, "GET", "/api/status")
    assert status == 200
    assert {"transcribers", "llms", "templates", "defaults", "ffmpeg"} <= set(data)
    assert "fake" in [t["name"] for t in data["transcribers"]]
    assert "meeting-notes" in [t["name"] for t in data["templates"]]


def test_run_job_end_to_end(ui, video):
    port, _ = ui
    status, job, _ = call(port, "POST", "/api/jobs", {
        "source": str(video), "transcriber": "fake", "llms": ["fake"],
        "templates": ["meeting-notes", {"name": "inline", "content": "# Inline\n## Risks"}],
        "outputs": ["transcript", "srt", "review", "template-review"],
        "instructions": "Be brief",
    })
    assert status == 201
    job = wait_for(port, job["id"])
    assert job["status"] == "done", job
    names = {f["name"] for f in job["files"]}
    assert {"transcript.txt", "transcript.srt", "review.md", "review.meeting-notes.md",
            "review.inline.md", "run.json"} <= names
    status, text, resp = call(port, "GET", f"/api/jobs/{job['id']}/files/transcript.txt")
    assert status == 200 and b"Hello and welcome." in text
    assert resp.getheader("X-Content-Type-Options") == "nosniff"
    status, _, resp = call(port, "GET", f"/api/jobs/{job['id']}/files/review.md?download=1")
    assert "attachment" in resp.getheader("Content-Disposition")
    _, jobs, _ = call(port, "GET", "/api/jobs")
    assert jobs[0]["id"] == job["id"] and "log" not in jobs[0]


def test_files_cannot_escape_the_output_folder(ui, video):
    port, _ = ui
    _, job, _ = call(port, "POST", "/api/jobs", {"source": str(video), "llms": [],
                                                 "outputs": ["transcript"]})
    job = wait_for(port, job["id"])
    for name in ("..%2F..%2Fsecret", "run.json.bak", ".hidden", "%2Fetc%2Fpasswd"):
        assert call(port, "GET", f"/api/jobs/{job['id']}/files/{name}")[0] == 404


def test_transcript_only_job_without_llm(ui, video):
    port, _ = ui
    _, job, _ = call(port, "POST", "/api/jobs", {"source": str(video), "llms": [],
                                                 "outputs": ["transcript", "review"]})
    job = wait_for(port, job["id"])
    assert job["status"] == "done" and {f["name"] for f in job["files"]} == {"transcript.txt", "run.json"}


def test_failed_job_reports_error(ui):
    port, _ = ui
    _, job, _ = call(port, "POST", "/api/jobs", {"source": "/no/such/file.mp4"})
    job = wait_for(port, job["id"])
    assert job["status"] == "failed" and "No source" in job["error"]
    assert call(port, "POST", "/api/jobs", {"source": "  "})[0] == 400


def test_upload_streams_to_disk(ui, settings):
    port, _ = ui
    payload = b"\x01" * (3 * 1024 * 1024 + 7)
    status, data, _ = call(port, "POST", "/api/upload?filename=../../My%20Call.mp4", body=payload,
                           headers={"Content-Type": "application/octet-stream"})
    assert status == 201 and data["size"] == len(payload)
    from pathlib import Path

    saved = Path(data["path"])
    assert saved.read_bytes() == payload and saved.name == "My Call.mp4"
    assert (settings.cache_dir / "uploads") in saved.parents


def test_save_and_read_template(ui, tmp_path):
    port, _ = ui
    content = "---\ninstructions: be kind\n---\n# Retro\n## Went well\n"
    status, data, _ = call(port, "POST", "/api/templates", {"name": "retro", "content": content})
    assert status == 201 and (tmp_path / "user-templates" / "retro.md").exists()
    assert call(port, "POST", "/api/templates", {"name": "Bad Name", "content": content})[0] == 400
    assert call(port, "POST", "/api/templates", {"name": "empty", "content": "---\na: 1\n---\n"})[0] == 400
    status, tpl, _ = call(port, "GET", "/api/templates/meeting-notes")
    assert status == 200 and tpl["builtin"] and "## Decisions" in tpl["body"]


def test_cancel_queued_job(ui, settings, video):
    port, app = ui
    gate = threading.Event()
    from conftest import FakeTranscriber

    original = FakeTranscriber.transcribe

    def slow(self, media, workdir, language=None):
        gate.wait(5)
        return original(self, media, workdir, language)

    FakeTranscriber.transcribe = slow
    try:
        ids = [call(port, "POST", "/api/jobs", {"source": str(video), "llms": [], "no_cache": True,
                                                "outputs": ["transcript"]})[1]["id"] for _ in range(3)]
        _, res, _ = call(port, "POST", f"/api/jobs/{ids[2]}/cancel", {})
        assert res["cancelled"]
        gate.set()
        assert wait_for(port, ids[2])["status"] == "cancelled"
        assert wait_for(port, ids[0])["status"] == "done"
    finally:
        FakeTranscriber.transcribe = original
