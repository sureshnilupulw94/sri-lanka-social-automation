"""The follow-and-reply line added to every post, just above the source link.

Lines rotate and never repeat any of the ones used in the last posts, so the feed doesn't show the
same sentence over and over. They invite a reply about the post itself (a real conversation),
never "comment YES" or "like if" bait, which Threads pushes down.
"""

import random

HANDLE = "@suresh4rl"

LINES = {
    "news": [
        "Follow {h} for AI news with an actual opinion, and tell me where you land on this one.",
        "I post AI news like this every day. Follow {h} and reply with your take, I read them all.",
        "Agree or disagree? Reply and tell me, and follow {h} for more AI news worth your time.",
        "Follow {h} if you want AI news minus the hype. What's your read on this?",
        "More of this daily on {h}. Follow along and drop your view below, I reply to everyone.",
        "Follow {h} for the AI stories that matter. Curious what you think, reply below.",
        "If this was useful, {h} has a new one every day. Tell me what I missed in the replies.",
        "Follow {h} to keep up with AI without the noise, and reply if you see it differently.",
        "Following AI so you don't have to. Follow {h} and tell me how this lands for you.",
        "Reply with what you'd do here. And follow {h} for more AI news with context.",
    ],
    "tool": [
        "Follow {h} for one useful AI tool a day. Tried it? Tell me how it went.",
        "I share a tool like this every day on {h}. Follow along and reply with your favourite.",
        "Follow {h} for AI tools that are actually worth trying, and tell me what you'd use this for.",
        "Got a tool I should look at next? Reply below, and follow {h} for daily picks.",
        "More tools like this daily on {h}. Follow and tell me if it earns a place in your stack.",
        "Follow {h} so you don't miss the next one. What would you build with this?",
        "If you've used this, reply with your honest take. Follow {h} for more tools like it.",
        "Follow {h} for free AI tools and how-tos. What's one tool you can't work without?",
        "Saving you the search: follow {h} for a new tool every day. Reply if you try this one.",
        "Follow {h} for practical AI tools, no fluff. Tell me what you'd pair this with.",
    ],
    "design": [
        "Follow {h} for free design resources for developers. Would you use this? Tell me below.",
        "A new palette, gradient or icon pack every day on {h}. Follow and reply with your pick.",
        "Follow {h} for dev-friendly design freebies. What are you building with these?",
        "Got a resource I should feature next? Reply below, and follow {h} for daily drops.",
        "Follow {h} so your next project starts with better colours and icons. Which slide is your favourite?",
        "More free design resources daily on {h}. Follow along and tell me where you'd use this.",
        "Follow {h} for palettes, gradients and icons you can paste straight into code. Thoughts?",
        "If this saved you some time, {h} has one every day. Reply with what you'd make with it.",
        "Follow {h} for design resources made for developers. Light or dark mode for this one?",
        "Follow {h} and build a swipe file of free design resources. What should I share next?",
    ],
}


def follow_line(kind: str, recent_texts: list[str], text: str = "") -> str:
    """A follow-and-reply line for this kind of post that none of the recent posts used.

    If the post already asks a question, pick a line that doesn't ask another one.
    """
    pool = [line.format(h=HANDLE) for line in LINES.get(kind, LINES["tool"])]
    recent = "\n".join(recent_texts)
    fresh = [line for line in pool if line not in recent] or pool
    if "?" in text.split("\n\nSource:")[0].split("\n\nTry it:")[0]:
        fresh = [line for line in fresh if "?" not in line] or fresh
    return random.choice(fresh)


def add_follow_line(text: str, line: str) -> str:
    """Put the line just above the source / link block at the bottom of the post."""
    text = text.rstrip()
    for marker in ("\n\nSource:", "\n\nTry it:", "\n\nvia "):
        pos = text.rfind(marker)
        if pos != -1:
            return f"{text[:pos]}\n\n{line}{text[pos:]}"
    return f"{text}\n\n{line}"
