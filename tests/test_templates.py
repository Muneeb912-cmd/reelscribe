import pytest

from reelscribe.errors import ConfigError
from reelscribe.templates import list_templates, load_template, parse_template


def test_builtins_present():
    names = {t.name for t in list_templates()}
    assert {"meeting-notes", "sales-call", "product-demo", "interview", "lecture",
            "feedback"} <= names


def test_front_matter():
    t = parse_template("---\nname: x\ninstructions: be brief\n---\n# Title\n## A\n", "file")
    assert t.name == "x" and t.instructions == "be brief" and t.body == "# Title\n## A"


def test_plain_template_and_path(tmp_path):
    p = tmp_path / "custom.md"
    p.write_text("# {{title}}\n## Risks\n")
    t = load_template(str(p))
    assert t.name == "custom" and "## Risks" in t.body and not t.builtin


def test_template_dirs_override_builtins(tmp_path):
    (tmp_path / "meeting-notes.md").write_text("# Mine\n")
    assert load_template("meeting-notes", [str(tmp_path)]).body == "# Mine"
    listed = {t.name: t for t in list_templates([str(tmp_path)])}
    assert listed["meeting-notes"].body == "# Mine"


def test_errors(tmp_path):
    with pytest.raises(ConfigError):
        load_template("no-such-template")
    with pytest.raises(ConfigError):
        parse_template("---\nname: x\n---\n", "empty")
