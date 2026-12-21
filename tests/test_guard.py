import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guard import check_hashes, cited_hashes  # noqa: E402

H1 = "0x" + "a" * 64
H2 = "0x" + "b" * 64
FAKE = "0x" + "c" * 64
ADDR = "0x" + "d" * 40
FACTS = {"biggest": [{"tx_hash": H1}, {"tx_hash": H2}]}


def test_real_hashes_pass():
    ok, _ = check_hashes(f"Wallet sent 5 tokens [{H1}] and 3 more [{H2.upper().replace('0X', '0x')}].", FACTS)
    assert ok


def test_made_up_hash_blocks():
    ok, why = check_hashes(f"Sent 5 [{H1}] and sold everything [{FAKE}].", FACTS)
    assert not ok and FAKE in why


def test_no_citation_blocks():
    ok, _ = check_hashes("The whale sold because of bad news.", FACTS)
    assert not ok


def test_refusal_passes():
    ok, _ = check_hashes("Not in the data.", FACTS)
    assert ok


def test_addresses_are_not_hashes():
    assert cited_hashes(f"from {ADDR} [{H1}]") == {H1}


def test_longer_hex_is_not_a_hash():
    assert cited_hashes("0x" + "e" * 70) == set()
