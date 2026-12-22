from reelscribe.models import Segment, Transcript, format_timestamp, short_timestamp


def make():
    return Transcript(
        segments=[Segment(0, 1.5, "Hi.", "A"), Segment(1.5, 3723.25, "Long talk.", "B"),
                  Segment(3723.25, 3724, "Still B.", "B")],
        provider="p", model="m", source="s", title="t",
    )


def test_timestamps():
    assert format_timestamp(3723.25) == "01:02:03,250"
    assert format_timestamp(1.5, ".") == "00:00:01.500"
    assert short_timestamp(65) == "01:05"
    assert short_timestamp(3723) == "1:02:03"


def test_text_groups_speaker_turns():
    assert make().text == "A: Hi.\n\nB: Long talk. Still B.\n"


def test_srt_and_vtt():
    srt = make().to_srt()
    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,500\nA: Hi.\n")
    assert "3\n01:02:03,250 --> 01:02:04,000\nB: Still B." in srt
    vtt = make().to_vtt()
    assert vtt.startswith("WEBVTT\n\n00:00:00.000 --> 00:00:01.500\n<v A>Hi.")


def test_timestamped_text_and_roundtrip():
    t = make()
    assert t.timestamped_text().splitlines()[1] == "[00:01] B: Long talk."
    again = Transcript.from_dict(t.to_dict())
    assert again.segments == t.segments and again.title == "t"
    assert t.duration == 3724


def test_text_without_speakers_wraps_paragraphs():
    t = Transcript([Segment(i, i + 1, f"s{i}.") for i in range(10)], "p", "m")
    assert t.text.count("\n\n") == 1


def test_from_text():
    t = Transcript.from_text("para one\n\npara two")
    assert [s.text for s in t.segments] == ["para one", "para two"]
    assert t.approximate_timestamps
