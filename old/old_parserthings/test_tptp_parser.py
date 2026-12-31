from old.old_parserthings.tptp_parser import parse_tptp

SAMPLE = """
fof(waterLevel_0,hypothesis, holdsAt(waterLevel(n0),n0)).

fof(not_filling_0,hypothesis, ~ holdsAt(filling,n0)).

cnf(example_clause,axiom, (p(a) | q(b))).
"""


def test_parse_count():
    entries = parse_tptp(SAMPLE)
    assert len(entries) == 3


def test_parse_fields():
    entries = parse_tptp(SAMPLE)
    e0 = entries[0]
    assert e0['type'] == 'fof'
    assert e0['name'] == 'waterLevel_0'
    assert e0['role'] == 'hypothesis'
    assert 'holdsAt' in e0['formula']

    e2 = entries[2]
    assert e2['type'] == 'cnf'
    assert e2['name'] == 'example_clause'
    assert e2['role'] == 'axiom'
    assert '(p(a) | q(b))' in e2['formula']
