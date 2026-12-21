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

_To be filled in from `python eval_run.py` with real numbers and Future AGI dashboard screenshots._

| | Rules | Hash check | Ungrounded answers |
|---|---|---|---|
| Before | loose | off | _x of 10_ |
| After | strict | on | _y of 10_ |

## Limits

- One token at a time; one kind of question (big recent moves).
- **Recent blocks only.** The free publicnode RPC serves `eth_getLogs` for about the last 10,000 blocks. At ~0.45 s per block that is about 75 minutes, so the default window is 5,000 blocks (~37 minutes). Older ranges need a paid or tokened RPC.
- The data is the 10 biggest *transfers*, not holder balances. Many of the biggest movers are DEX pools and routers, not people.
- One transaction can contain several transfers, so one hash can back more than one line.
- Groundedness is itself an AI judge and can be wrong.

No trading, no wallet, no funds.
