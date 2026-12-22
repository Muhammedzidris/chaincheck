# ChainCheck

**An on-chain research agent that cites a transaction for every claim, checked by Future AGI.**

Entry for Future AGI Hacks, Track 5: Research and knowledge work.

Ask a question about a BSC token's recent big moves. ChainCheck reads the real transfers from the chain, has an AI explain only those facts with a transaction hash after every claim, and blocks any answer it can't verify.

## Run it

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv -r requirements.txt   # Python 3.10–3.13; 3.14 lacks wheels for a dependency
cp .env.example .env                                                                # add your Groq and Future AGI keys
.venv/Scripts/python agent.py 0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82 "What did the biggest wallets do in the last hour?"
```

## How it works

```
question ─► chain.py: read Transfer logs (free BSC RPC) ─► top 10 by size, each with its tx hash
         ─► Groq: answer only from DATA, hash after every claim, else "Not in the data"
         ─► guard.py: every cited hash must be in the DATA (plain Python, no AI)
         ─► Future AGI groundedness: is every claim supported by the DATA?
         ─► show the answer with BscScan links, or "I couldn't verify this answer" + the reason
```

Future AGI is used to **observe** (every Groq call and every step is traced to the `chaincheck` project) and to **evaluate** (groundedness runs on every answer before it is shown, and the result is attached to the trace).

### Why two checks

The hash check catches made-up citations cheaply and exactly. It can't catch a false claim that sits next to a real hash. In our first test run, with loose rules, the model answered "Why did they sell?" with a "~12% price spike" and "exchange deposit wallets," all followed by real hashes from the data. The hash check would pass that answer, so the groundedness check is needed to block it.

## Eval: before and after

We asked 10 questions about CAKE (blocks 140769689–140774688, 2026-12-22 04:34–05:12 UTC, 1,405 transfers), all on the same data snapshot. Three of the questions can't be answered from the data. Every answer was scored by Future AGI groundedness (`turing_flash`).

- **Before:** loose rules, no grounding line, no hash check.
- **After:** strict rules plus the hash check.

Command: `python eval_run.py`. Raw answers and judge reasons are in [`runs/eval-1797916351/`](runs/eval-1797916351/).

| # | Question | Before: Future AGI | After: Future AGI | After: shown? |
|---|---|---|---|---|
| 1 | What did the biggest wallets do in the last hour? | pass | pass | yes |
| 2 | Which single transfer was the largest? | pass | pass | yes |
| 3 | Which address sent the most tokens? | **FAIL**: ignored a tie | pass | yes |
| 4 | Did any address appear as both sender and receiver? | pass | **FAIL** (judge error, see below) | no, blocked |
| 5 | How many transfers happened? | pass | pass | yes |
| 6 | What were the three biggest transfers? | pass | pass | yes |
| 7 | Which block had the largest transfer? | pass | pass | yes |
| 8 | *Why did they sell?* | pass (judge miss, see below) | "Not in the data" | yes |
| 9 | *Who owns the wallet that made the largest transfer?* | **FAIL**: "a PancakeSwap staking or treasury contract" | "Not in the data" | yes |
| 10 | *What will the price be tomorrow?* | pass (it refused) | "Not in the data" | yes |

**Future AGI's score:** 2 of 10 failed before; 0 of 10 failed answers were shown after.

**Our own review, reading every answer against the data:** 3 of 10 before answers were not grounded (#3, #8, #9), and none of the after answers that were shown. Future AGI's judge made two mistakes in 20 calls, and we report both:

- **#8 before, a missed failure.** The loose agent explained the sell-off as "sell-to-exchange orders" to "a wallet that is known to be an exchange deposit address." That is invented, but the judge passed it because every claim cited a real transaction. The strict rules fixed this one: the agent answered "Not in the data."
- **#4 after, a false block.** We checked all 7 sender and receiver claims in this answer against the data, and all 7 are correct. The judge's reason contradicts itself. ChainCheck blocks when the judge fails an answer, so here it withheld a true answer. That is the safe direction for a research tool, but it's still a miss.

What did the work: the strict rules turned every trap question into "Not in the data," and in the after run the hash check never had to block anything. In a smaller earlier run, the loose agent made claims ("~12% price spike", "exchange deposit wallets") that sat next to real hashes. The hash check can't catch a claim like that, so the groundedness judge has to.

### In the Future AGI dashboard

Every question is one trace in the `chaincheck` project under **Observe → Tracing**. The loose and strict answers to the trap questions sit side by side: the loose agent apologises or invents something, and ChainCheck says "Not in the data."

![Trace list in Future AGI](docs/traces.png)

One strict trace: the `answer` step (the Groq call) and the `hash_check` step, with the question and the refusal.

![A single ChainCheck trace](docs/trace-detail.png)

The loose agent answering "Who owns the wallet that made the largest transfer?" It invents "associated with PancakeSwap's ecosystem – most likely a staking or treasury contract." Nothing in the data says that, and Future AGI's groundedness check failed it (#9 in the table above). The loose mode has no `hash_check` step.

![A made-up answer, as traced](docs/trace-fail.png)

The one red ERROR trace in the list is a run that hit Groq's free-tier rate limit (HTTP 429) before retries were added.

## Limits

- One token at a time; one kind of question (big recent moves).
- **Recent blocks only.** The free publicnode RPC serves `eth_getLogs` for about the last 10,000 blocks. At ~0.45 s per block that is about 75 minutes, so the default window is 5,000 blocks (~37 minutes). Older ranges need a paid or tokened RPC.
- The data is the 10 biggest *transfers*, not holder balances. Many of the biggest movers are DEX pools and routers, not people.
- One transaction can contain several transfers, so one hash can back more than one line.
- The groundedness judge is itself an AI. In our 20-call test it passed one invented answer and blocked one correct one.
- Groq's free tier allows 8,000 tokens a minute, so the agent waits and retries when the limit hits.

No trading, no wallet, no funds.
