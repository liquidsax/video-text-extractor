from core.transcriber import _postprocess_segments
from core.types import Segment


def test_postprocess_merges_short_adjacent_segments() -> None:
    segments = [
        Segment(index=1, start=0.0, end=0.8, text="你好"),
        Segment(index=2, start=0.85, end=1.6, text="世界"),
        Segment(index=3, start=2.2, end=3.0, text="下一句。"),
    ]

    processed = _postprocess_segments(segments)
    assert len(processed) == 2
    assert processed[0].text == "你好世界"
    assert processed[1].text == "下一句。"


def test_postprocess_normalizes_spaces_for_cjk_text() -> None:
    segments = [Segment(index=1, start=0.0, end=1.0, text="  我 们  试 一下 , 好 吗 ?  ")]
    processed = _postprocess_segments(segments)
    assert processed[0].text == "我们试一下，好吗？"
