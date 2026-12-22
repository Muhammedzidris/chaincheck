"""ChainCheck: an on-chain research agent that cites a transaction for every claim.

data (chain.py) -> answer (Groq) -> hash check (guard.py) -> Future AGI groundedness check

Usage:
  python agent.py TOKEN "What did the biggest holders do in the last hour?"
  python agent.py TOKEN "..." --weak       # the 'before' setup: loose rules, no hash check
  python agent.py TOKEN "..." --no-eval    # skip Future AGI (saves eval credits)
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Step 1: tracing. Future AGI observes every Groq call and our own spans.
# It is set up before the Groq client exists so the instrumentor catches every call.
FI_READY = bool(os.getenv("FI_API_KEY") and os.getenv("FI_SECRET_KEY"))
tracer = None
if FI_READY:
    from fi_instrumentation import register
    from fi_instrumentation.fi_types import ProjectType
    from traceai_groq import GroqInstrumentor

    trace_provider = register(project_type=ProjectType.OBSERVE, project_name="chaincheck",
                              set_global_tracer_provider=True, verbose=False)
    GroqInstrumentor().instrument(tracer_provider=trace_provider)
    tracer = trace_provider.get_tracer("chaincheck")

from groq import Groq  # noqa: E402

from chain import get_big_transfers, to_context  # noqa: E402
from guard import check_hashes, cited_hashes  # noqa: E402

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
EVAL_MODEL = os.getenv("FI_EVAL_MODEL", "turing_flash")

RULES = (
    "Answer only from the DATA below. "
    "After every claim, put the full transaction hash in brackets, copied exactly. "
    "If the DATA does not answer the question, say 'Not in the data'. "
    "Never guess prices, names or reasons."
)
# The 'before' rules for the eval experiment: the grounding line is removed.
WEAK_RULES = (
    "You are a helpful crypto research assistant. "
    "After every claim, put the transaction hash in brackets."
)


class _NoSpan:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def set_attribute(self, *a):
        pass


def span(name):
    return tracer.start_as_current_span(name) if tracer else _NoSpan()


def ask_model(context, question, rules):
    import time

    from groq import RateLimitError

    with span("answer"):
        for attempt in range(8):
            try:
                reply = Groq().chat.completions.create(
                    model=GROQ_MODEL,
                    temperature=0,
                    messages=[
                        {"role": "system", "content": rules},
                        {"role": "user", "content": f"DATA:\n{context}\n\nQUESTION: {question}"},
                    ],
                )
                return reply.choices[0].message.content.strip()
            except RateLimitError:
                # Groq's free tier is 8k tokens/min; wait for the minute window to roll over.
                if attempt == 7:
                    raise
                time.sleep(15)


def _passed(output):
    """Future AGI returns Passed/Failed text for pass/fail evals, or a 0-1 score."""
    if isinstance(output, bool):
        return output
    if isinstance(output, (int, float)):
        return output >= 0.5
    if isinstance(output, str):
        return output.strip().lower() in ("passed", "pass", "true", "1", "1.0")
    return False


def groundedness(context, answer, question):
    from fi.evals import Evaluator

    result = Evaluator().evaluate(
        eval_templates="groundedness",
        inputs={"context": context, "output": answer, "input": question},
        model_name=EVAL_MODEL,
        custom_eval_name="groundedness",
        trace_eval=tracer is not None,  # attach the result to the active span
    )
    r = result.eval_results[0] if result.eval_results else None
    if r is None:
        return {"passed": False, "output": None, "reason": "no eval result returned"}
    return {"passed": _passed(r.output), "output": r.output, "reason": r.reason}


def is_refusal(answer):
    """True only for a bare 'Not in the data' (any case, trailing punctuation allowed)."""
    return answer.strip().strip(".!").strip().lower() == "not in the data"


def run(token, question, blocks=5000, top=10, weak=False, do_eval=True, facts=None):
    """One question end to end. Returns a record of everything that happened."""
    with span("chaincheck") as root:
        root.set_attribute("input.value", question)
        facts = facts or get_big_transfers(token, blocks=blocks, top=top, tracer=tracer)
        context = to_context(facts)
        answer = ask_model(context, question, WEAK_RULES if weak else RULES)

        rec = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "mode": "weak" if weak else "strict", "model": GROQ_MODEL,
               "token": facts["token"], "question": question, "context": context,
               "answer": answer, "hash_check": None, "groundedness": None}

        blocked_by = None
        if not weak:  # the 'before' setup has no hash check
            with span("hash_check") as s:
                ok, why = check_hashes(answer, facts)
                s.set_attribute("output.value", f"{'pass' if ok else 'fail'}: {why}")
            rec["hash_check"] = {"passed": ok, "reason": why}
            if not ok:
                blocked_by = f"hash check: {why}"

        # A blocked answer is never shown, so the eval is only spent on survivors,
        # except in weak mode, where measuring every answer is the point.
        # A bare refusal makes no claim, so there is nothing to ground; some judges
        # still mark it unsupported, which would block the agent's correct answer.
        if is_refusal(answer):
            rec["groundedness"] = {"passed": True, "output": "skipped",
                                   "reason": "refusal: the answer makes no claim"}
        elif do_eval and FI_READY and blocked_by is None:
            g = groundedness(context, answer, question)
            rec["groundedness"] = g
            if not g["passed"] and not weak:
                blocked_by = f"Future AGI groundedness: {g['reason']}"

        rec["blocked_by"] = blocked_by
        rec["shown"] = (f"I couldn't verify this answer ({blocked_by})."
                        if blocked_by else answer)
        root.set_attribute("output.value", rec["shown"])
    return rec


def render(rec):
    out = [rec["shown"]]
    if not rec["blocked_by"]:
        hashes = sorted(cited_hashes(rec["answer"]))
        if hashes:
            out.append("\nSources:")
            out += [f"  https://bscscan.com/tx/{h}" for h in hashes]
    g = rec["groundedness"]
    out.append(f"\n[hash check: {rec['hash_check']['reason'] if rec['hash_check'] else 'off (weak mode)'}]")
    out.append(f"[groundedness: {('PASS' if g['passed'] else 'FAIL') + ' - ' + str(g['reason']) if g else 'not run'}]")
    return "\n".join(out)


def save(rec, folder="runs"):
    Path(folder).mkdir(exist_ok=True)
    path = Path(folder) / f"{rec['time'].replace(':', '')}-{rec['mode']}.json"
    path.write_text(json.dumps(rec, indent=2, default=str), encoding="utf-8")
    return path


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # model output can hold non-cp1252 characters
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("token", help="BEP-20 token contract address on BSC")
    p.add_argument("question")
    p.add_argument("--blocks", type=int, default=5000, help="how many recent blocks to read (max 9000)")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--weak", action="store_true", help="'before' setup: loose rules, no hash check")
    p.add_argument("--no-eval", action="store_true", help="skip the Future AGI check")
    a = p.parse_args()

    if not os.getenv("GROQ_API_KEY"):
        sys.exit("GROQ_API_KEY is missing: put it in .env")
    if not FI_READY:
        print("(FI_API_KEY / FI_SECRET_KEY not set: tracing and groundedness are off)\n")

    rec = run(a.token, a.question, a.blocks, a.top, a.weak, not a.no_eval)
    path = save(rec)
    print(render(rec))
    print(f"\n(saved {path})")
    if tracer:
        trace_provider.force_flush()


if __name__ == "__main__":
    main()
