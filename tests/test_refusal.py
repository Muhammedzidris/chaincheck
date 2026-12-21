import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import is_refusal  # noqa: E402


def test_bare_refusals():
    for a in ["Not in the data", "Not in the data.", "  not in the data!\n", "NOT IN THE DATA"]:
        assert is_refusal(a)


def test_refusal_plus_claims_is_not_a_refusal():
    # an answer that refuses and then speculates must still be evaluated
    assert not is_refusal("Not in the data. But they probably sold because of a 12% pump.")
    assert not is_refusal("The largest transfer was 1,723 CAKE [0xabc].")
