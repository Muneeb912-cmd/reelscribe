from reelscribe.subtitles import parse_subtitles
from reelscribe.transcribers.base import distribute_segments, parse_timestamp
from reelscribe.transcribers.gemini import GeminiTranscriber


def test_parse_timestamp():
    assert parse_timestamp("01:05") == 65
    assert parse_timestamp("1:02:03.5") == 3723.5
    assert parse_timestamp(12) == 12
    assert parse_timestamp("90s") == 90
    assert parse_timestamp("bad") == 0


def test_distribute_segments():
    segs = distribute_segments("First one. Second sentence here! Third?", 100, 130)
    assert [s.text for s in segs] == ["First one.", "Second sentence here!", "Third?"]
    assert segs[0].start == 100 and abs(segs[-1].end - 130) < 0.01
    long = distribute_segments("word " * 200, 0, 10, max_chars=100)
    assert all(len(s.text) <= 100 for s in long)


def test_gemini_parse_offsets(settings, tmp_path):
    t = GeminiTranscriber(settings)
    raw = (
        '[{"start":"00:05","end":"00:09","speaker":"Speaker 1","text":"Hi"},'
        '{"start":"00:10","end":"00:12","text":""}]'
    )
    segs = t._parse(raw, tmp_path / "x.mp3", 600)
    assert len(segs) == 1 and segs[0].start == 605 and segs[0].speaker == "Speaker 1"


def test_parse_srt_and_vtt():
    srt = "1\n00:00:01,000 --> 00:00:02,500\nAlice: Hello there\n\n2\n00:00:03,000 --> 00:00:04,000\nBye\n"
    t = parse_subtitles(srt)
    assert [(s.start, s.speaker, s.text) for s in t.segments] == [
        (1.0, "Alice", "Hello there"), (3.0, None, "Bye")]
    vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\n<v Bob>Hi\n"
    assert parse_subtitles(vtt).segments[0].speaker == "Bob"
