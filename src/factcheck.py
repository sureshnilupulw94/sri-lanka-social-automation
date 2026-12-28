"""Fact check before posting: compare a draft with the facts we have plus a quick web search.

Uses Parallel's free search (no account) and one call to the free writers. Returns the sentences
that look wrong, so the caller can rewrite once or drop them. Any failure returns no problems:
the check never blocks a post.
"""

import json
import re

import requests

from . import ai
from .llm import gemini_chat

PARALLEL_MCP = "https://search.parallel.ai/mcp"
UA = {"User-Agent": "suresh4rl-threads-bot/1.0"}

CHECK_PROMPT = """You check a social media draft for factual mistakes before it is posted.

Draft:
<<<
{draft}
>>>

Evidence (the source facts, then web search excerpts):
<<<
{evidence}
>>>

Find sentences in the draft that the evidence contradicts, or that state specific facts (numbers, names,
prices, dates, what a product does or doesn't do, a "catch") the evidence does not support.
Only flag clear errors or invented specifics; do not flag small wording or tense differences
(for example "will reach" vs "reached") or reasonable summaries. Opinions, questions and general reactions are fine. Read AI words in their AI sense: a "token" is a unit
of text a model processes, not cryptocurrency, unless the evidence says crypto.

Reply with exactly PASS if nothing is wrong. Otherwise reply with one line per problem:
PROBLEM: <the exact sentence copied from the draft> | <short reason>"""


def _mcp(payload: dict, session: str | None = None):
    headers = {**UA, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if session:
        headers["Mcp-Session-Id"] = session
    response = requests.post(PARALLEL_MCP, headers=headers, json=payload, timeout=30)
    body = response.text
    if "text/event-stream" in response.headers.get("content-type", ""):
        datas = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")]
        body = datas[-1] if datas else ""
    return response, (json.loads(body) if body.strip().startswith("{") else {})


def search(objective: str, query: str, limit_chars: int = 2500) -> str:
    """Web search excerpts for the claim being checked ('' if search is unavailable)."""
    try:
        response, _ = _mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "suresh4rl-bot", "version": "1.0"}}})
        session = response.headers.get("Mcp-Session-Id")
        _mcp({"jsonrpc": "2.0", "method": "notifications/initialized"}, session)
        _, result = _mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "web_search", "arguments": {"objective": objective[:300], "search_queries": [query[:80]]}}}, session)
        texts = [c.get("text", "") for c in (result.get("result") or {}).get("content", []) if c.get("type") == "text"]
        data = json.loads(texts[0]) if texts and texts[0].strip().startswith("{") else {}
        parts = []
        for item in (data.get("results") or [])[:4]:
            excerpt = " ".join(item.get("excerpts") or [])[:700]
            parts.append(f"[{item.get('title', '')}] {excerpt}")
        return "\n".join(parts)[:limit_chars]
    except Exception as error:
        print(f"Fact check search unavailable: {str(error)[:200]}")
        return ""


def review(draft: str, facts: str, query: str, gemini_key: str) -> list[tuple[str, str]]:
    """Return (sentence, reason) pairs for sentences that look wrong. Empty list = looks fine or no check."""
    found = search(f"Check facts about: {query}", query)
    evidence = (facts or "").strip()[:3000]
    if found:
        evidence += "\n\nWeb search:\n" + found
    if not evidence.strip():
        return []
    try:
        answer = gemini_chat(gemini_key, ai.SYSTEM, CHECK_PROMPT.format(draft=draft.strip(), evidence=evidence), 600,
                             stages=("lite", "backup"))
    except Exception as error:
        print(f"Fact check skipped (no writer free): {str(error)[:200]}")
        return []
    if answer.strip().upper().startswith("PASS"):
        print("Fact check: PASS")
        return []
    problems = []
    for line in answer.splitlines():
        match = re.match(r"\s*PROBLEM:\s*(.+?)\s*\|\s*(.+)", line)
        if match:
            sentence, reason = match.group(1).strip().strip('"'), match.group(2).strip()
            # Only trust sentences that really are in the draft.
            if len(sentence) > 8 and sentence[:40].lower() in draft.lower():
                problems.append((sentence, reason))
    for sentence, reason in problems:
        print(f"Fact check problem: {sentence!r} ({reason})")
    if not problems:
        print("Fact check: no usable problems in the answer, treating as PASS")
    return problems


def drop_sentences(text: str, problems: list[tuple[str, str]]) -> str:
    """Remove the flagged sentences, keeping line breaks tidy."""
    for sentence, _ in problems:
        start = text.lower().find(sentence[:40].lower())
        if start < 0:
            continue
        end = text.find(sentence[-12:], start) if len(sentence) > 12 else -1
        end = end + 12 if end >= 0 else start + len(sentence)
        text = text[:start] + text[end:]
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return re.sub(r"  +", " ", text).strip()
