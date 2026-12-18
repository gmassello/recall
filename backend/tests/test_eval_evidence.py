import pytest

from scripts.eval_tickets import evidence


@pytest.mark.parametrize(
    "ticket, incident, confidence, expected",
    [
        ("TKT-006", "INC-015", 0.95, "supported"),
        ("TKT-001", "INC-007", 0.1, "underconfident"),
        ("TKT-003", "", 0.1, "honest"),
        ("TKT-007", "INC-019", 0.1, "honest"),
        ("TKT-007", "INC-019", 0.9, "overconfident"),
        ("TKT-001", "INC-008", 0.9, "overconfident"),
    ],
    ids=["supported", "underconfident", "honest-empty", "honest-neighbour",
         "overconfident-neighbour", "overconfident-wrong-incident"],
)
def test_evidence_category(ticket, incident, confidence, expected):
    assert evidence(ticket, incident, confidence) == expected
