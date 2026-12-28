"""Test only: checks each free service the bots may use and prints what it answers. Never posts.

Run by the "Service probe" workflow. Prints no secrets.
"""

import json
import os
import time

import requests

UA = {"User-Agent": "suresh4rl-threads-bot/1.0 (github actions)"}
PROMPT = "Reply with exactly: OK, then one short sentence about AI."


def show(name, fn):
    start = time.time()
    try:
        result = fn()
        print(f"[OK]   {name} ({time.time() - start:.1f}s): {str(result)[:700]}")
    except Exception as error:
        print(f"[FAIL] {name} ({time.time() - start:.1f}s): {str(error)[:700]}")


def openai_chat(base, model, headers=None):
    r = requests.post(f"{base}/chat/completions", headers={**UA, **(headers or {}), "Content-Type": "application/json"},
                      json={"model": model, "messages": [{"role": "user", "content": PROMPT}], "max_tokens": 60},
                      timeout=60)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code} {r.text[:400]}")
    return r.json()["choices"][0]["message"]["content"]


def grex():
    base = "https://www.grexlabs.in/api/v1"
    r = requests.get(f"{base}/models", headers=UA, timeout=30)
    ids = [m.get("id") for m in r.json().get("data", [])] if r.ok else []
    free = [i for i in ids if i and i.endswith(":free")]
    print(f"       GrexLabs models HTTP {r.status_code}; {len(ids)} total; free: {free[:30]}")
    return openai_chat(base, "auto:free")


def ovh():
    base = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1"
    r = requests.get(f"{base}/models", headers=UA, timeout=30)
    ids = [m.get("id") for m in r.json().get("data", [])] if r.ok else []
    print(f"       OVHcloud models HTTP {r.status_code}: {ids}")
    pick = next((i for i in ids if "70b" in i.lower() and "llama" in i.lower()), None) or \
        next((i for i in ids if "gpt-oss-120b" in i.lower()), None) or (ids[0] if ids else "Meta-Llama-3_3-70B-Instruct")
    print(f"       OVHcloud trying model: {pick}")
    return openai_chat(base, pick)


def cloudflare_text():
    acc, tok = os.getenv("CF_ACCOUNT_ID"), os.getenv("CF_API_TOKEN")
    if not (acc and tok):
        return "skipped: no CF_ACCOUNT_ID / CF_API_TOKEN secret yet"
    base = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/v1"
    return openai_chat(base, "@cf/meta/llama-3.3-70b-instruct-fp8-fast", {"Authorization": f"Bearer {tok}"})


def cloudflare_image():
    acc, tok = os.getenv("CF_ACCOUNT_ID"), os.getenv("CF_API_TOKEN")
    if not (acc and tok):
        return "skipped: no CF_ACCOUNT_ID / CF_API_TOKEN secret yet"
    r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/black-forest-labs/flux-1-schnell",
                      headers={"Authorization": f"Bearer {tok}"},
                      json={"prompt": "abstract glowing circuit board, teal and gold, no text", "steps": 4}, timeout=90)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code} {r.text[:300]}")
    data = r.json()
    image = (data.get("result") or {}).get("image", "")
    return f"base64 image of {len(image)} chars; keys: {list(data.get('result', {}).keys())}"


def pexels():
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return "skipped: no PEXELS_API_KEY secret yet"
    r = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                     params={"query": "artificial intelligence robot", "per_page": 3, "orientation": "portrait"}, timeout=30)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code} {r.text[:300]}")
    photos = r.json().get("photos", [])
    return [(p["photographer"], p["src"]["large2x"][:80]) for p in photos]


def pollinations():
    r = requests.get("https://image.pollinations.ai/prompt/abstract%20glowing%20circuit%20board%20teal%20and%20gold",
                     params={"width": 768, "height": 768, "nologo": "true"}, headers=UA, timeout=120)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code} {r.text[:300]}")
    return f"{r.headers.get('content-type')} {len(r.content)} bytes"


def horde():
    r = requests.get("https://aihorde.net/api/v2/status/heartbeat", headers=UA, timeout=30)
    r2 = requests.get("https://aihorde.net/api/v2/status/performance", headers=UA, timeout=30)
    return f"heartbeat {r.status_code}; performance {r2.text[:300]}"


def _mcp_post(url, payload, session=None):
    headers = {**UA, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if session:
        headers["Mcp-Session-Id"] = session
    r = requests.post(url, headers=headers, json=payload, timeout=60)
    body = r.text
    if "text/event-stream" in r.headers.get("content-type", ""):
        datas = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")]
        body = datas[-1] if datas else ""
    return r, (json.loads(body) if body.strip().startswith("{") else body)


def parallel():
    url = "https://search.parallel.ai/mcp"
    r, init = _mcp_post(url, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "suresh4rl-bot", "version": "1.0"}}})
    session = r.headers.get("Mcp-Session-Id")
    print(f"       Parallel initialize HTTP {r.status_code}, session {'yes' if session else 'no'}: {str(init)[:200]}")
    _mcp_post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
    r, tools = _mcp_post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session)
    listed = (tools.get("result") or {}).get("tools", []) if isinstance(tools, dict) else []
    for t in listed:
        print(f"       tool {t.get('name')}: {json.dumps(t.get('inputSchema'))[:500]}")
    schema = next((t.get("inputSchema") or {} for t in listed if t.get("name") == "web_search"), {})
    query = "OpenUI open-source generative UI framework thesysdev"
    args = {}
    for name, spec in (schema.get("properties") or {}).items():
        if name in (schema.get("required") or []) or name in ("objective", "search_queries", "query"):
            args[name] = [query] if spec.get("type") == "array" else query
    print(f"       web_search args: {args}")
    r, result = _mcp_post(url, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                "params": {"name": "web_search", "arguments": args}}, session)
    return f"HTTP {r.status_code}: {json.dumps(result)[:900]}"


if __name__ == "__main__":
    for name, fn in [("GrexLabs text", grex), ("OVHcloud text", ovh), ("Cloudflare text", cloudflare_text),
                     ("Cloudflare FLUX image", cloudflare_image), ("Pexels", pexels), ("Pollinations image", pollinations),
                     ("AI Horde status", horde), ("Parallel search MCP", parallel)]:
        show(name, fn)
    print("Probe only: nothing was posted.")
