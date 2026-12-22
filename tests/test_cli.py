import json

from reelscribe.cli import main


def test_templates_list(capsys, settings):
    assert main(["templates", "list", "--json"]) == 0
    names = [t["name"] for t in json.loads(capsys.readouterr().out)]
    assert "meeting-notes" in names


def test_templates_show(capsys, settings):
    assert main(["templates", "show", "sales-call"]) == 0
    assert "## Pain points" in capsys.readouterr().out


def test_init(tmp_path, settings):
    target = tmp_path / "reelscribe.yaml"
    assert main(["init", str(target)]) == 0
    assert "providers:" in target.read_text()
    assert main(["init", str(target)]) == 1


def test_review_existing_transcript(tmp_path, capsys, settings):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(f"cache_dir: {tmp_path / 'cache'}\nllms: [fake]\n")
    tr = tmp_path / "call.txt"
    tr.write_text("We agreed to ship on Friday.\n\nAlice owns the release notes.")
    code = main(["review", str(tr), "-t", "meeting-notes", "-c", str(cfg), "--json"])
    assert code == 0
    files = json.loads(capsys.readouterr().out)["files"]
    assert files["review"][0].endswith("review.md")
    assert files["template-review"][0].endswith("review.meeting-notes.md")


def test_run_local_video(tmp_path, video, capsys, settings):
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(f"cache_dir: {tmp_path / 'cache'}\ntranscriber: fake\nllms: [fake]\n")
    out = tmp_path / "o"
    code = main(["run", str(video), "-c", str(cfg), "-o", str(out), "--no-review", "--json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert "review" not in data["files"] and "transcript" in data["files"]


def test_errors_are_reported(capsys, settings):
    assert main(["run", "/nope/missing.mp4"]) == 1
    assert "error:" in capsys.readouterr().err
