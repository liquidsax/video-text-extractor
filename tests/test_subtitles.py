from core.subtitles import parse_srt_text, parse_vtt_text


def test_parse_srt_text_basic() -> None:
    content = """1
00:00:00,000 --> 00:00:01,200
你好世界

2
00:00:01,500 --> 00:00:03,000
第二句
"""
    segments = parse_srt_text(content)
    assert len(segments) == 2
    assert segments[0].text == "你好世界"
    assert abs(segments[1].start - 1.5) < 0.01


def test_parse_vtt_text_basic() -> None:
    content = """WEBVTT

00:00:00.000 --> 00:00:01.000
hello world

00:00:01.250 --> 00:00:02.500
second line
"""
    segments = parse_vtt_text(content)
    assert len(segments) == 2
    assert segments[0].text == "hello world"
    assert abs(segments[1].end - 2.5) < 0.01
