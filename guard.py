"""Step 4: a plain-Python hash check. No AI.

Every transaction hash in the answer must appear in the data. A hash that doesn't is
made up, so the answer is blocked. An answer that makes claims but cites no hash at all
is blocked too, unless it is the agreed refusal "Not in the data".
"""
import re

HASH_RE = re.compile(r"0x[0-9a-fA-F]{64}(?![0-9a-fA-F])")
REFUSAL = "not in the data"


def cited_hashes(answer):
    return {h.lower() for h in HASH_RE.findall(answer)}


def check_hashes(answer, facts):
    """Returns (ok, reason)."""
    known = {t["tx_hash"].lower() for t in facts["biggest"]}
    cited = cited_hashes(answer)
    unknown = sorted(cited - known)
    if unknown:
        return False, f"{len(unknown)} cited hash(es) are not in the data: {', '.join(unknown)}"
    if not cited and REFUSAL not in answer.lower():
        return False, "the answer cites no transaction hash and is not a 'Not in the data' refusal"
    return True, f"all {len(cited)} cited hash(es) are in the data"
