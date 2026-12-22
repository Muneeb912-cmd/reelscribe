from conftest import FakeLLM

from reelscribe.models import Segment, Transcript
from reelscribe.review import Reviewer, render, split_text
from reelscribe.templates import parse_template


def transcript(n=3):
    return Transcript([Segment(i * 10, i * 10 + 9, f"Sentence number {i}.") for i in range(n)],
                      "p", "m", source="src", title="Demo")


def test_render_keeps_template_braces():
    out = render("A {x} {{placeholder}} {unknown}", x="1")
    assert out == "A 1 {{placeholder}} {unknown}"


def test_split_text():
    text = "".join(f"line {i}\n" for i in range(100))
    parts = split_text(text, 50)
    assert "".join(parts) == text and all(len(p) <= 50 for p in parts)
    assert split_text("x" * 120, 50) == ["x" * 50, "x" * 50, "x" * 20]


def test_general_and_template_prompts():
    llm = FakeLLM("fake", {})
    reviewer = Reviewer(llm, {"extra_instructions": "Focus on risks."})
    reviewer.general(transcript())
    tpl = parse_template("---\ninstructions: Quote people.\n---\n# {{title}}\n## Risks", "risk")
    reviewer.templated(transcript(), tpl)
    general, templated = FakeLLM.calls
    assert "[00:10] Sentence number 1." in general and "Focus on risks." in general
    assert '<template name="risk">' in templated and "## Risks" in templated
    assert "Quote people." in templated and "{{title}}" in templated


def test_long_transcripts_are_condensed_once():
    llm = FakeLLM("fake", {})
    reviewer = Reviewer(llm, {"max_input_chars": 200, "chunk_chars": 120})
    t = transcript(40)
    reviewer.general(t)
    reviewer.templated(t, parse_template("# X", "x"))
    condense = [c for c in FakeLLM.calls if "<transcript part=" in c]
    finals = [c for c in FakeLLM.calls if "<transcript part=" not in c]
    assert len(condense) > 1 and len(finals) == 2
    assert "condensed into detailed notes" in finals[0]
