"""The nine hook formulas from the growth strategy. Each post is told which one to use, and none of the
last five posts' formulas is picked again, so the feed never opens the same way twice in a row.
The weekly review ranks the formulas by views and interactions (stored as buffer_result.hook).
"""

import random

FORMULAS = {
    "outcome": ("Turn [messy thing] into [result].", "Turn any codebase into a chat-ready knowledge base."),
    "stat_shock": ("[Number] of [things] [surprising fact].", "1 in 4 public AI agent skills fails a basic security scan."),
    "small_but_mighty": ("[Big thing] in [tiny number].", "A full inference engine in about 1,200 lines of Python."),
    "beats_the_giant": ("[Tool] is [X]% faster or cheaper than [famous tool].", "5% faster than vLLM on a single 8 GB GPU."),
    "save_you_from": ("This can save you from [pain].", "This can save you from installing a malicious MCP server."),
    "free_alternative": ("A free, open-source [famous paid tool].", "A free, self-hosted alternative to Notion AI."),
    "problem_first": ("Your [thing] [problem]. Fix it with:", "Your RAG answers sound sure and are wrong. Fix it with:"),
    "list_promise": ("[N] free [things] every [role] should bookmark.", "10 free repos every AI builder should bookmark."),
    "credible_maker": ("[Known org] just open-sourced [thing].", "NVIDIA just open-sourced a scanner for AI agent skills."),
}

# Formulas that need something specific in the facts; the writer is told to fall back to "outcome".
NEEDS = {
    "stat_shock": "only if the facts contain a striking number",
    "small_but_mighty": "only if the facts give a small size, line count or file size",
    "beats_the_giant": "only if the facts state a comparison with a well-known tool",
    "free_alternative": "only if the facts name the paid tool it replaces or it is clearly a free alternative",
    "credible_maker": "only if a well-known company or lab made it, as the facts say",
}


def pick(recent: list[str], allowed: tuple[str, ...] | None = None) -> str:
    pool = [k for k in (allowed or tuple(FORMULAS)) if k not in recent[:5]] or list(allowed or FORMULAS)
    return random.choice(pool)


def rule(name: str) -> str:
    pattern, example = FORMULAS[name]
    need = NEEDS.get(name)
    text = (f'Hook formula for this post: "{name}". Pattern: {pattern} Example of the shape (not the facts): {example} '
            "Only use numbers and names from the facts.")
    if need:
        text += f' Use this formula {need}; otherwise write an "outcome" hook (Turn [messy thing] into [result].).'
    return text + (" The hook must be under 90 characters, state rather than ask, and carry a number or a known name."
                   ' Never: "game-changer", "revolutionary", "mind-blowing", "you won\'t believe", "plot twist".')
