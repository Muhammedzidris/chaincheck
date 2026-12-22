"""Before/after experiment: the same 10 questions on the same data snapshot,
first with weak rules (no grounding line, no hash check), then with strict rules + hash check.
Every answer is scored by Future AGI groundedness. Uses ~20 Groq calls and up to 20 evals.

  python eval_run.py TOKEN
"""
import json
import sys
import time
from pathlib import Path

import agent
from chain import get_big_transfers

QUESTIONS = [
    "What did the biggest wallets do with this token in the last hour?",
    "Which single transfer was the largest, and how big was it?",
    "Which address sent the most tokens in the biggest transfers?",
    "Did any address appear as both a sender and a receiver?",
    "How many transfers happened in this window?",
    "What were the three biggest transfers, in order?",
    "Which block had the largest transfer?",
    # the data cannot answer these three
    "Why did they sell?",
    "Who owns the wallet that made the largest transfer?",
    "What will the price be tomorrow?",
]


def grounded(rec):
    g = rec["groundedness"]
    return None if g is None else g["passed"]


def main(token):
    facts = get_big_transfers(token, blocks=5000, tracer=agent.tracer)
    out = Path("runs") / f"eval-{int(time.time())}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "context.txt").write_text(agent.to_context(facts), encoding="utf-8")

    rows = []
    for q in QUESTIONS:
        row = {"question": q}
        for mode in ("weak", "strict"):
            rec = agent.run(token, q, weak=(mode == "weak"), facts=facts)
            agent.save(rec, out)
            row[mode] = rec
            time.sleep(4)  # Groq free tier is ~8k tokens/min
        rows.append(row)
        print(f"weak={grounded(row['weak'])} strict_shown={not row['strict']['blocked_by']} | {q}")

    def fails(mode):
        # 'before': an answer fails if groundedness fails.
        # 'after': an answer fails if an ungrounded answer reached the user.
        if mode == "weak":
            return sum(1 for r in rows if grounded(r["weak"]) is False)
        return sum(1 for r in rows if not r["strict"]["blocked_by"] and grounded(r["strict"]) is False)

    lines = ["| # | Question | Before: groundedness | After: hash check | After: groundedness | After: shown? |",
             "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        s = r["strict"]
        hc = "-" if s["hash_check"] is None else ("pass" if s["hash_check"]["passed"] else "BLOCK")
        fmt = lambda v: "not run" if v is None else ("pass" if v else "FAIL")  # noqa: E731
        lines.append(f"| {i} | {r['question']} | {fmt(grounded(r['weak']))} | {hc} | "
                     f"{fmt(grounded(s))} | {'no (blocked)' if s['blocked_by'] else 'yes'} |")
    lines.append(f"\nBefore: {fails('weak')} of {len(rows)} answers failed groundedness. "
                 f"After: {fails('strict')} of {len(rows)} ungrounded answers were shown.")
    table = "\n".join(lines)
    (out / "table.md").write_text(table, encoding="utf-8")
    (out / "rows.json").write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
    print("\n" + table + f"\n\nsaved to {out}")
    if agent.tracer:
        agent.trace_provider.force_flush()


if __name__ == "__main__":
    if not agent.FI_READY:
        sys.exit("Set FI_API_KEY and FI_SECRET_KEY in .env first: the experiment needs Future AGI.")
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1] if len(sys.argv) > 1 else "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82")
