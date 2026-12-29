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
        "I post one AI tool like this every day. Follow {h} so tomorrow's shows up in your feed.",
        "Part of a daily series: one free AI tool a day on {h}. Follow so you don't miss the next.",
        "Follow {h} for one useful AI tool a day. Tried this one? Tell me how it went.",
        "Tomorrow's tool is already lined up. Follow {h} so it finds you, and reply with your pick.",
        "I test a new AI tool every day so you don't have to. Follow {h} for the next one.",
        "Got a tool I should cover next? Reply below, and follow {h} for the daily drop.",
        "One AI tool a day, the honest version. Follow {h} and tell me if this earns a spot in your stack.",
        "Follow {h} so tomorrow's free AI tool lands in your feed. What would you pair this with?",
    ],
    "tip": [
        "AI tip #{n}. I post one every few hours; follow {h} so the next one finds you.",
        "That's AI tip #{n}. Follow {h} for the next one, and reply with your own trick.",
        "AI tip #{n} of a daily series. Follow {h} so you don't miss tomorrow's.",
        "Save this, and follow {h} for AI tip #{m}. Got a better way? Reply below.",
        "AI tip #{n}. Follow {h} for practical AI tricks all day, no fluff.",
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


def follow_line(kind: str, recent_texts: list[str], text: str = "", number: int = 0) -> str:
    """A follow-and-reply line for this kind of post that none of the recent posts used.

    If the post already asks a question, pick a line that doesn't ask another one.
    """
    pool = [line.format(h=HANDLE, n=number, m=number + 1) for line in LINES.get(kind, LINES["tool"])]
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
