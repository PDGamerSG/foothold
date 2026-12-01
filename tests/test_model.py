import pytest

from foothold.model import Evidence, Graph, combine_verdicts


def test_combine_verdicts():
    assert combine_verdicts("reachable", "reachable") == "reachable"
    assert combine_verdicts("reachable", "unknown") == "unknown"
    assert combine_verdicts("unknown", "unreachable") == "unreachable"


def test_edges_merge_evidence_and_keep_strongest_verdict():
    g = Graph()
    a = g.add_node("Principal", "a")
    b = g.add_node("Principal", "b")
    e1 = Evidence("f.json", "/x", "one", 1)
    e2 = Evidence("f.json", "/y", "two", 2)
    g.add_edge("CAN_ASSUME", a, b, verdict="unknown", evidence=[e1])
    edge = g.add_edge("CAN_ASSUME", a, b, verdict="reachable", evidence=[e2])
    assert len(g.edges) == 1
    assert edge.verdict == "reachable"
    assert edge.evidence == [e1.key, e2.key]


def test_unknown_label_and_missing_endpoint_rejected():
    g = Graph()
    with pytest.raises(ValueError):
        g.add_node("Nope", "x")
    a = g.add_node("Principal", "a")
    with pytest.raises(KeyError):
        g.add_edge("CAN_ASSUME", a, ("Principal", "missing"))
