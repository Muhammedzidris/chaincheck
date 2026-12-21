"""Facts from the chain: recent big BEP-20 transfers on BSC, read from a free public RPC.

No API key. publicnode serves eth_getLogs only for recent blocks (about the last
10,000, roughly 75 minutes at ~0.45 s per block, measured 2026-12-21). Older
ranges return "Archive requests require a personal token", so the window is capped.
"""
import time
from datetime import datetime, timezone

import requests

RPC_ENDPOINTS = [
    "https://bsc-rpc.publicnode.com",
    "https://bsc.drpc.org",
]
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
MAX_BLOCKS = 9000   # stay inside publicnode's free recent-block window
CHUNK = 2500        # blocks per eth_getLogs call
TIMEOUT = (5, 30)

_session = requests.Session()


def rpc(method, params):
    last = None
    for endpoint in RPC_ENDPOINTS:
        for attempt in range(2):
            try:
                r = _session.post(endpoint, json={"jsonrpc": "2.0", "id": 1,
                                                  "method": method, "params": params},
                                  timeout=TIMEOUT)
                r.raise_for_status()
                data = r.json()
                if "error" in data:
                    last = RuntimeError(f"{endpoint}: {data['error']}")
                    break  # an RPC error won't fix itself on retry; try the next endpoint
                return data["result"]
            except Exception as exc:  # network trouble: retry once, then next endpoint
                last = exc
                time.sleep(1)
    raise RuntimeError(f"all BSC RPC endpoints failed: {last}")


def _call(token, selector):
    try:
        return rpc("eth_call", [{"to": token, "data": selector}, "latest"])
    except RuntimeError:
        return None


def token_decimals(token):
    raw = _call(token, "0x313ce567")
    return int(raw, 16) if raw and raw != "0x" else 18


def token_symbol(token):
    """ABI-decoded string symbol(); returns '' if the token doesn't expose one cleanly."""
    raw = _call(token, "0x95d89b41")
    try:
        b = bytes.fromhex(raw[2:])
        length = int.from_bytes(b[32:64], "big")
        sym = b[64:64 + length].decode("utf-8", "ignore")
        return "".join(c for c in sym if c.isprintable())[:16]
    except Exception:
        return ""


def block_time(number):
    block = rpc("eth_getBlockByNumber", [hex(number), False])
    return datetime.fromtimestamp(int(block["timestamp"], 16), timezone.utc)


def _addr(topic):
    return "0x" + topic[-40:]


def read_transfers(token, blocks):
    """Every Transfer log for `token` in the last `blocks` blocks."""
    token = token.lower()
    latest = int(rpc("eth_blockNumber", []), 16)
    start = latest - blocks + 1
    logs = []
    for lo in range(start, latest + 1, CHUNK):
        hi = min(lo + CHUNK - 1, latest)
        logs += rpc("eth_getLogs", [{"address": token, "topics": [TRANSFER_TOPIC],
                                     "fromBlock": hex(lo), "toBlock": hex(hi)}]) or []
    out = []
    for log in logs:
        topics = log.get("topics", [])
        if len(topics) != 3 or log.get("data", "0x") in ("0x", ""):
            continue  # not an ERC-20 Transfer (e.g. an NFT Transfer with indexed id)
        out.append({
            "tx_hash": log["transactionHash"].lower(),
            "block": int(log["blockNumber"], 16),
            "log_index": int(log["logIndex"], 16),
            "from": _addr(topics[1]),
            "to": _addr(topics[2]),
            "raw_amount": int(log["data"][:66], 16),
        })
    return {"token": token, "from_block": start, "to_block": latest, "transfers": out}


def get_big_transfers(token, blocks=5000, top=10, tracer=None):
    """The `top` biggest transfers of `token` in the last `blocks` blocks, each with its tx hash.

    Returns a dict with the window, token info, the total number of transfers seen
    and the list of biggest transfers. Wrapped in a trace span when a tracer is given.
    """
    if not 1 <= blocks <= MAX_BLOCKS:
        raise ValueError(f"blocks must be 1..{MAX_BLOCKS} (free RPC window)")

    def run(span=None):
        if span is not None:
            span.set_attribute("input.value", f"{token} last {blocks} blocks top {top}")
        data = read_transfers(token, blocks)
        decimals = token_decimals(data["token"])
        for t in data["transfers"]:
            t["amount"] = t["raw_amount"] / 10 ** decimals
        biggest = sorted(data["transfers"], key=lambda t: t["raw_amount"], reverse=True)[:top]
        result = {
            "token": data["token"],
            "symbol": token_symbol(data["token"]),
            "decimals": decimals,
            "from_block": data["from_block"],
            "to_block": data["to_block"],
            "from_time": block_time(data["from_block"]).isoformat(timespec="seconds"),
            "to_time": block_time(data["to_block"]).isoformat(timespec="seconds"),
            "total_transfers": len(data["transfers"]),
            "biggest": biggest,
        }
        if span is not None:
            span.set_attribute("output.value", to_context(result))
        return result

    if tracer is None:
        return run()
    with tracer.start_as_current_span("get_big_transfers") as span:
        return run(span)


def to_context(facts):
    """The plain-text DATA block the model is allowed to answer from."""
    sym = facts["symbol"] or "tokens"
    lines = [
        f"TOKEN: {facts['token']} (symbol reported by contract: {facts['symbol'] or 'unknown'})",
        f"WINDOW: blocks {facts['from_block']}-{facts['to_block']} "
        f"({facts['from_time']} to {facts['to_time']} UTC)",
        f"TRANSFERS IN WINDOW: {facts['total_transfers']}",
        f"BIGGEST {len(facts['biggest'])} TRANSFERS (largest first):",
    ]
    for i, t in enumerate(facts["biggest"], 1):
        lines.append(f"{i}. tx={t['tx_hash']} block={t['block']} from={t['from']} "
                     f"to={t['to']} amount={t['amount']:,.4f} {sym}")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    tok = sys.argv[1] if len(sys.argv) > 1 else "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    print(to_context(get_big_transfers(tok, blocks=int(sys.argv[2]) if len(sys.argv) > 2 else 5000)))
