"""Offline tests for graph.router.rule_route."""
import pytest

from graph.router import rule_route


@pytest.mark.parametrize(
    "text, expected",
    [
        # 8 clear cases
        ("pumped 100ml for 30 min at 2pm", "log"),
        ("pumped a bit", "log"),
        ("gave 4oz formula 20 min ago, wet diaper", "log"),
        ("napped 10:05-11:40", "log"),
        ("how much did I pump today?", "question"),
        ("did she eat at 2?", "question"),
        ("when can I start solid foods?", "question"),
        ("fed 90 ml at 2, is that enough for a 3 week old?", "both"),
        # 2 unsure cases
        ("she seems fussy", None),
        ("bottle", None),
    ],
)
def test_rule_route(text, expected):
    assert rule_route(text) == expected

