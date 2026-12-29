"""Feature-posts bot: one AI tool or how-to per run, as a hook card (image) or an animated card video.

Runs at :15 and :45 past the hour (the news bot uses :00 and :30), 11 times a day, mostly at the
audience's peak hours. Writes with Google AI (GEMINI_API_KEY); falls back to OpenRouter only when
plenty of the news bot's free OpenRouter requests are left.
"""

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import ai, ghfacts, hookbook
from .brand import choose as choose_theme, theme
from .card import carousel_slides, draw_card, template_of
from .config import env
from .dedupe import drop_repeats
from .hooks import add_follow_line as add_hook, follow_line
from .llm import gemini_chat
from .storage import clean_old, upload
from .supabase_db import existing_source_ids, get_client, insert_content, log_run, recent_post_details, recent_posts
from .threads_api import publish_carousel, publish_media, publish_reply, publish_text
from .token_store import stored_threads_token
from .tools_sources import details, gather

BOT = "features"
PLATFORM = "ai_tools"
BRIEF = Path(__file__).resolve().parent.parent / "brief_tools.md"
# The Supabase jobs pass the kind for each slot; these hour maps are only the fallback for "auto".
# Sri Lanka times: tool carousels 8:45am, 12:15pm, 5:15pm, 7:45pm, 8:45pm, 9:45pm, 10:45pm; list 9:15pm;
# video 1:45pm; design 10:45am and 11:45pm.
VIDEO_HOURS_UTC = {8}
LIST_HOURS_UTC: set[int] = set()  # 15:45 UTC shares hour 15 with a carousel, so only its job's kind picks it
CAROUSEL_HOURS_UTC = {3, 6, 11, 14, 15, 16, 17}
TOPIC_TAG = "AI Threads"  # where the audience is: 1.7K of the top communities vs 877 for Tech Threads
# Design-resource carousels (palettes, gradients, icon packs) replace three single tool cards.
DESIGN_HOURS_UTC = (5, 18)  # 10:45am and 11:45pm Sri Lanka time
OPENROUTER_RESERVE = 20  # leave at least this many free OpenRouter requests for the news bot
# Tools whose main uses shouldn't be promoted from this account (copyright, consent, scams).
RISKY = re.compile(
    r"\b(watermark|face[- ]?swap|deep[- ]?fake|undress|nudif|clothes remov|captcha solv|keygen|"
    r"scrap(e|er|ing) (linkedin|instagram|profiles|emails)|ai detector bypass|humaniz(e|er) .*detect)",
    re.I,
)
BANNED = re.compile(
    r"\b(breaking|game[- ]?changer|revolutionary|99% of|like and repost|like & repost|repost this|"
    r"comment ['\"]?\w+['\"]? below|drop ['\"]?\w+['\"]? in the|plot twist|buckle up|let that sink in|"
    r"follow @|follow me|follow suresh|you won't believe|insane)\b",
    re.I,
)
# Text layouts rotate so the feed never looks like one template (the card image carries the checklist).
LAYOUTS = ("numbered", "prose", "use_and_catch")
CARD_BAR = "@suresh4rl · AI TOOLS I'D ACTUALLY TRY"

PICK_PROMPT = """You choose AI tools for the Threads account described in this brief:
=== BRIEF ===
{brief}
=== END BRIEF ===

Candidate tools found today (name - description [source, popularity]):
{candidates}

Recently featured (don't pick these or near-copies):
{recent}

Choose the 3 candidates most worth featuring for this audience, best first, following the brief's
"What makes a good pick". Reply with JSON only: {{"picks": [n1, n2, n3]}}
If none is good enough, reply {{"picks": []}}"""

WRITE_PROMPT = """You write a Threads post and its card for the account described in this brief:
=== BRIEF ===
{brief}
=== END BRIEF ===

Facts about the tool (use ONLY these; never invent numbers, prices, features or claims):
{facts}

This post will be a {kind}. {question_rule}
{template_rule}
{hook_rule}
Recent posts started like this. Do NOT start the same way or reuse their structure:
{openings}

Reply with JSON only, no markdown, in exactly this shape:
{{
  "hook": "first line in your own voice, under 90 characters: the benefit, a surprising detail or your opinion",
  "body": "1-2 sentences: what it is and who it helps, under 170 characters",
  "steps": ["3 short steps or features, each under 45 characters, no emojis"],
  "catch": "one honest limit or catch from the facts, under 80 characters, or empty",
  "question": "one specific question under 70 characters, or empty",
  "reply": "one extra tip, gotcha or related use for a reply under the post, under 200 characters, from the facts",
  "card": {{
    "template": "checklist, number or steps (see the brief's card templates)",
    "headline": "under 48 characters",
    "accent": "1-3 words from the headline to show in green",
    "subline": "under 34 characters",
    "ticks": ["3-4 items, each under 34 characters"],
    "badge_value": "a real number from the facts, up to 6 characters, or empty",
    "badge_label": "1-3 words, or empty"
  }},
  "script": "{script_rule}"
}}
{feedback}"""


def main() -> None:
    url = env("SUPABASE_URL", required=True)
    db = get_client(url, env("SUPABASE_SERVICE_ROLE_KEY", required=True))
    try:
        outcome = run(db, url)
    except Exception as error:
        log_run(db, BOT, "error", str(error))
        raise
    from . import llm

    log_run(db, BOT, outcome, f"writer {llm.LAST_WRITER}" if llm.LAST_WRITER else "")


def run(db, supabase_url: str) -> str:
    dry_run = env("DRY_RUN", "false").lower() in ("1", "true", "yes")
    kind = env("FEATURE_KIND", "auto").lower()
    if kind not in ("card", "video", "carousel", "design", "list"):
        hour = datetime.now(timezone.utc).hour
        kind = (
            "video" if hour in VIDEO_HOURS_UTC
            else "list" if hour in LIST_HOURS_UTC
            else "carousel" if hour in CAROUSEL_HOURS_UTC
            else "design" if hour in DESIGN_HOURS_UTC
            else "card"
        )
    if kind == "design":
        return run_design(db, supabase_url, dry_run)
    if kind == "list":
        from .roundup import run_list

        return run_list(db, supabase_url, dry_run)
    print(f"Post type this run: {kind}{' (dry run)' if dry_run else ''}")
    brief = BRIEF.read_text(encoding="utf-8")

    found = gather()
    seen = existing_source_ids(db, [c["id"] for c in found])
    fresh = [c for c in found if c["id"] not in seen]
    # Skip tools already featured in the last 30 days, and stories the news bot posted this week.
    recent_names = [(r.get("source_text") or "").split("\n")[0] for r in recent_posts(db, [PLATFORM], hours=24 * 30, limit=200)]
    recent_names += [(r.get("source_text") or "").split("\n")[0] for r in recent_posts(db, ["google_news"], hours=24 * 7, limit=200)]
    latest = recent_post_details(db, 30)
    openings = "\n".join(
        f"- {((r.get('processed_text') or '').strip().splitlines() or [''])[0][:90]}" for r in latest
    ) or "- (none yet)"
    mine = [r.get("buffer_result") or {} for r in latest if r.get("source_platform") == PLATFORM]
    last_layout = next((b.get("layout", "") for b in mine), "")
    recent_themes = [(b["palette"], b.get("mode", "light")) for b in mine if b.get("palette")]
    recent_templates = [b["template"] for b in mine if b.get("template")][:2]
    recent_hooks = [b["hook"] for b in mine if b.get("hook")]
    fresh = drop_repeats(fresh, recent_names, key="name")
    print(f"{len(found)} tools found, {len(fresh)} not featured before.")
    if not fresh:
        return "nothing_new"
    shortlist = _shortlist(fresh)

    listing = "\n".join(
        f"{n}. {c['name']} - {c['description'][:160] or '(no description)'} [{c['source']}, {c['score']}]"
        for n, c in enumerate(shortlist, 1)
    )
    answer = ask(PICK_PROMPT.format(brief=brief, candidates=listing, recent="\n".join(f"- {n}" for n in recent_names[:20]) or "- (none yet)"), 300)
    if answer is None:
        return "ai_unavailable"
    picks = [int(n) - 1 for n in (_json(answer) or {}).get("picks", []) if str(n).isdigit()]
    picks = [p for p in picks if 0 <= p < len(shortlist)]
    if not picks:
        print("The AI found nothing worth featuring this run.")
        return "nothing_worth_posting"

    for index in picks:
        tool = shortlist[index]
        facts = details(tool)
        if RISKY.search(facts[:4000]):
            print(f"Skipping {tool['name']}: its features include things this account shouldn't promote.")
            continue
        if len(facts) < 250:
            print(f"Too little information about {tool['name']}; trying the next pick.")
            continue
        print(f"Picked: {tool['name']} ({tool['source']}) {tool['url']}")
        gh = None
        repo = ghfacts.repo_of(tool["url"]) or ghfacts.repo_of(tool.get("readme", ""))
        if repo:
            gh = ghfacts.facts(repo)
            if gh and gh["archived"]:
                print(f"Skipping {tool['name']}: the repo is archived.")
                continue
            if gh:
                facts = ghfacts.facts_text(gh) + "\n\n" + facts
                print(f"GitHub: {gh['stars']:,} stars, licence {gh['licence'] or 'none'}, release {gh['release'] or 'none'}")
        hook = hookbook.pick(recent_hooks)
        print(f"Hook formula: {hook}")
        written = write_post(brief, facts, kind, openings, recent_templates, hook)
        if written is None:
            print("Could not write a post that passes the checks; trying the next pick.")
            continue
        palette, mode = choose_theme(recent_themes)
        written["_hook"], written["_gh"] = hook, gh
        written["_command"] = ghfacts.install_command(facts) if gh else ""
        return publish(db, supabase_url, tool, written, kind, dry_run, pick_layout(last_layout), palette, mode)
    return "nothing_posted"


def run_design(db, supabase_url: str, dry_run: bool) -> str:
    import random

    from . import design
    from .brand import PALETTES

    dtype = env("DESIGN_TYPE", "auto").lower()
    if dtype not in design.TYPES:
        dtype = design.design_type_for_now(DESIGN_HOURS_UTC)
    print(f"Post type this run: design ({dtype}){' (dry run)' if dry_run else ''}")
    accent_theme = theme(random.choice(list(PALETTES)), "dark")
    post = design.make_post(db, supabase_url, dry_run, dtype, ask, _json, upload, existing_source_ids, accent_theme)
    recent_texts = [r.get("processed_text") or "" for r in recent_post_details(db, 15)] if db else []
    post["text"] = add_hook(post["text"], follow_line("design", recent_texts, post["text"]))
    print(f"Post text:\n{post['text']}\n")
    for url in post["urls"]:
        print(f"Slide: {url}")
    if dry_run:
        print("DRY RUN: not publishing and not saving.")
        return "dry_run"

    token = stored_threads_token(db, env("THREADS_ACCESS_TOKEN", required=True))
    user_id = env("THREADS_USER_ID", required=True)
    try:
        result = publish_carousel(token, user_id, post["text"], post["urls"], topic_tag="Design Threads")
        posted_as = "carousel"
    except Exception as error:
        print(f"Carousel failed ({str(error)[:300]}); posting the cover on its own instead.")
        result = publish_media(token, user_id, post["text"], image_url=post["urls"][0], topic_tag="Design Threads")
        posted_as = "card_fallback"
    first, *rest = post["ids"]
    insert_content(db, {
        "source_platform": design.PLATFORM, "source_id": first, "source_text": f"{post['label']}\n{post['url']}",
        "target_platform": "threads", "processed_text": post["text"], "status": "posted",
        "buffer_result": {"threads_post_id": result.get("id"), "kind": f"design_{dtype}", "posted_as": posted_as,
                          "media": post["urls"][0]},
    })
    for other in rest:  # remember the other gradients in the set so they aren't reused
        insert_content(db, {"source_platform": design.PLATFORM, "source_id": other, "source_text": other,
                            "target_platform": "threads", "processed_text": "", "status": "used"})
    print(f"Published to Threads: {result.get('id')} (design {dtype}, {posted_as})")
    clean_old(db)
    return f"posted_design_{dtype}"


def _shortlist(items: list[dict], per_source: int = 5, total: int = 36) -> list[dict]:
    """Best few from each source, so one busy source can't crowd out the rest."""
    by_source: dict[str, list[dict]] = {}
    for item in items:
        by_source.setdefault(item["source"], []).append(item)
    picked = []
    for group in by_source.values():
        picked += sorted(group, key=lambda c: c["score"], reverse=True)[:per_source]
    return picked[:total]


def ask(prompt: str, max_tokens: int) -> str | None:
    """Google AI first; OpenRouter only when the news bot keeps enough of its free requests."""
    gemini_key, or_key = env("GEMINI_API_KEY"), env("OPENROUTER_API_KEY")
    if gemini_key:
        try:
            return gemini_chat(gemini_key, ai.SYSTEM, prompt, max(max_tokens, 1500))
        except RuntimeError as error:
            print(str(error)[:600])
    else:
        print("No GEMINI_API_KEY secret yet; using OpenRouter if enough free requests are left.")
    if or_key:
        left = ai.free_requests_left(or_key)
        if left is None or left > OPENROUTER_RESERVE:
            model = env("OPENROUTER_MODEL", "google/gemma-4-31b-it:free")
            for candidate in (model, ai.FREE_ROUTER):
                try:
                    return ai._chat_once(or_key, candidate, prompt, max_tokens)
                except RuntimeError as error:
                    print(f"OpenRouter {candidate} failed: {str(error)[:200]}")
        else:
            print(f"Only {left} OpenRouter requests left; keeping them for the news bot.")
    return None


def write_post(brief: str, facts: str, kind: str, openings: str = "- (none yet)", recent_templates=(),
               hook: str = "outcome") -> dict | None:
    import random

    template_rule = (
        "Recent cards used these templates, so prefer a different one if it fits: " + ", ".join(recent_templates)
        if recent_templates else ""
    )
    question_rule = (
        "Include a question." if random.random() < 0.5 else "Leave the question empty this time."
    )
    script_rule = (
        "35-55 word voice script as described in the brief" if kind == "video" else "empty string"
    )
    feedback = ""
    for attempt in range(2):
        answer = ask(
            WRITE_PROMPT.format(
                brief=brief, facts=facts[:6000], kind={"card": "card image post", "video": "short video post", "carousel": "5-slide carousel post"}[kind],
                question_rule=question_rule, script_rule=script_rule, feedback=feedback,
                openings=openings, template_rule=template_rule, hook_rule=hookbook.rule(hook),
            ),
            1500,
        )
        if answer is None:
            return None
        data = _json(answer)
        problems = check(data, facts, kind)
        if not problems:
            wrong = _fact_check(data, facts)
            if not wrong:
                return data
            if attempt == 1:
                return _drop_wrong(data, wrong)
            problems = [f'"{s}" is not supported by the facts ({r})' for s, r in wrong]
        print(f"Draft {attempt + 1} failed checks: {'; '.join(problems)}")
        feedback = "Your previous answer had these problems, fix them: " + "; ".join(problems)
    return None


def _fact_check(data: dict, facts: str) -> list[tuple[str, str]]:
    from . import factcheck

    card = data.get("card") or {}
    draft = "\n".join(str(x) for x in [
        data.get("hook", ""), data.get("body", ""), *(data.get("steps") or []),
        f"Honest catch: {data['catch']}" if data.get("catch") else "", data.get("question", ""), data.get("reply", ""),
        card.get("headline", ""), card.get("subline", ""), *(card.get("ticks") or []),
    ] if x)
    name = (facts.splitlines() or [""])[0].replace("Name:", "").strip()
    return factcheck.review(draft, facts, f"{name} AI tool", env("GEMINI_API_KEY"))


def _drop_wrong(data: dict, wrong: list[tuple[str, str]]) -> dict | None:
    """Last attempt still had doubtful sentences: take them out rather than skip the post."""
    from . import factcheck

    wrong = [(re.sub(r"^honest catch:\s*", "", s, flags=re.IGNORECASE), r) for s, r in wrong]
    for field in ("body", "catch", "question", "reply"):
        if data.get(field):
            data[field] = factcheck.drop_sentences(str(data[field]), wrong)
    bad = " ".join(s for s, _ in wrong).lower()
    if any(str(data.get(f, ""))[:40].lower() in bad for f in ("hook",)) or not data.get("body"):
        print("Fact check flagged the hook or emptied the body; skipping this tool.")
        return None
    card = data.get("card") or {}
    kept = [t for t in (card.get("ticks") or []) if str(t)[:30].lower() not in bad]
    if len(kept) >= 3:
        card["ticks"] = kept
    print("Posting with the unsupported sentences removed.")
    return data


def check(data: dict | None, facts: str, kind: str) -> list[str]:
    if not isinstance(data, dict):
        return ["answer was not valid JSON"]
    problems = []
    card = data.get("card") if isinstance(data.get("card"), dict) else {}
    if not data.get("hook") or not data.get("body"):
        problems.append("hook and body are required")
    if not isinstance(data.get("steps"), list) or len(data.get("steps") or []) < 2:
        problems.append("give 3 steps")
    hook = str(data.get("hook") or "")
    if len(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", " ".join([hook, str(data.get("body") or "")]))) > 1:
        problems.append("use at most one emoji")
    if not card.get("headline") or not isinstance(card.get("ticks"), list) or len(card.get("ticks") or []) < 3:
        problems.append("card needs a headline and 3-4 ticks")
    if len(card.get("headline") or "") > 60:
        problems.append("card headline too long")
    if kind == "video" and len((data.get("script") or "").split()) < 25:
        problems.append("voice script too short")
    everything = " ".join(
        [data.get("hook", ""), data.get("body", ""), " ".join(map(str, data.get("steps") or [])), data.get("question", ""),
         data.get("reply", ""),
         data.get("catch", ""),
         card.get("headline", ""), card.get("subline", ""), " ".join(map(str, card.get("ticks") or [])),
         card.get("badge_value", ""), data.get("script", "")]
    )
    if BANNED.search(everything):
        problems.append(f"banned phrase: {BANNED.search(everything).group(0)}")
    fact_numbers = set(re.findall(r"\d+(?:[.,]\d+)?", facts.replace(",", "")))
    for number in re.findall(r"\d+(?:[.,]\d+)?", everything.replace(",", "")):
        if number not in fact_numbers and number not in {"1", "2", "3", "4", "5"}:
            problems.append(f"the number {number} is not in the facts")
            break
    return problems


def _clean_step(step) -> str:
    return re.sub(r"^[\s\u2705\u2714\u2611\-\u2022\d.)]+", "", str(step)).strip().rstrip(".")


def compose_text(data: dict, url: str, layout: str = "numbered") -> str:
    """Hook, body, the steps in one of three layouts, an optional question, then the link at the bottom."""
    steps = [_clean_step(s) for s in (data.get("steps") or [])[:3] if _clean_step(s)]
    catch = (data.get("catch") or "").strip()
    if catch and catch[-1] not in ".!?":
        catch += "."
    parts = [data["hook"].strip(), data["body"].strip()]
    if layout == "prose" and steps:
        low = [x[0].lower() + x[1:] for x in steps]
        listed = ", ".join(low[:-1]) + (", then " if len(low) > 1 else "") + low[-1]
        parts.append(f"How it works: {listed}.")
        if catch:
            parts.append(f"The catch: {catch[0].lower() + catch[1:]}")
    elif layout == "use_and_catch" and steps:
        parts.append("\n".join(f"\u2192 {x}" for x in steps))
        if catch:
            parts.append(f"Honest catch: {catch[0].lower() + catch[1:]}")
    else:
        parts.append("\n".join(f"{n}. {x}" for n, x in enumerate(steps, 1)))
    if (data.get("question") or "").strip():
        parts.append(data["question"].strip())
    return "\n\n".join(p for p in parts if p) + f"\n\nTry it: {url}"


def pick_layout(last_layout: str) -> str:
    import random

    return random.choice([x for x in LAYOUTS if x != last_layout])


def publish(db, supabase_url: str, tool: dict, data: dict, kind: str, dry_run: bool, layout: str = "numbered",
            palette: str = "kraft", mode: str = "light") -> str:
    card = dict(data["card"])
    card.update(pill="AI TOOL · TRY IT", source=tool["source"], follow_bar=CARD_BAR, theme=theme(palette, mode))
    # A version number ("0.3.0") isn't a meaningful stat for a badge, so leave the badge out.
    if re.fullmatch(r"v?\d+(?:\.\d+){2,}", str(card.get("badge_value") or "").strip()):
        card["badge_value"] = ""
    gh = data.get("_gh")
    if gh and not card.get("badge_value") and gh["stars"] >= 500:
        card["badge_value"], card["badge_label"] = ghfacts.short(gh["stars"]), "GitHub stars"
    template = template_of(card)
    if kind == "carousel" and template == "steps":
        template = "number" if card.get("badge_value") else "checklist"  # slide 3 already shows the steps
    card["template"] = template
    text = compose_text(data, tool["url"], layout)
    recent_texts = [r.get("processed_text") or "" for r in recent_post_details(db, 15)] if db else []
    text = add_hook(text, follow_line("tool", recent_texts, text))
    print(f"Theme: {palette} ({mode}), template: {template}, layout: {layout}")
    print(f"Post text:\n{text}\n")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    slug = re.sub(r"[^a-z0-9]+", "-", tool["name"].lower()).strip("-")[:40]
    folder = "dryrun" if dry_run else ("videos" if kind == "video" else "cards")
    slide_urls: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        if kind == "video":
            from .video import render_video

            path = os.path.join(tmp, "post.mp4")
            seconds = render_video(card, data["script"], path)
            print(f"Video built: {seconds:.1f}s")
            media_url = upload(db, supabase_url, f"{folder}/{stamp}-{slug}.mp4", Path(path).read_bytes(), "video/mp4")
        elif kind == "carousel":
            steps = [_clean_step(x) for x in (data.get("steps") or [])[:3] if _clean_step(x)]
            domain = re.sub(r"^www\.", "", urlparse(tool["url"]).netloc)
            preview = ghfacts.preview_card(gh["full_name"]) if gh else None
            slides = carousel_slides(card, tool["name"].split("/")[-1], data["body"].strip(), steps,
                                     (data.get("catch") or "").strip(), (data.get("question") or "").strip(), domain,
                                     gh=gh, command=data.get("_command") or "", preview=preview)
            for n, im in enumerate(slides, 1):
                path = os.path.join(tmp, f"slide{n}.png")
                im.save(path)
                slide_urls.append(upload(db, supabase_url, f"{folder}/{stamp}-{slug}-{n}.png", Path(path).read_bytes(), "image/png"))
            media_url = slide_urls[0]
            print(f"Carousel built: {len(slides)} slides")
        else:
            path = os.path.join(tmp, "card.png")
            draw_card(card).save(path)
            media_url = upload(db, supabase_url, f"{folder}/{stamp}-{slug}.png", Path(path).read_bytes(), "image/png")
    print(f"Media: {media_url}")
    for url in slide_urls[1:]:
        print(f"Slide: {url}")
    if kind == "video":
        print(f"Voice script: {data.get('script')}")
    if data.get("reply"):
        print(f"Reply under the post: {data['reply']}")

    if dry_run:
        print("DRY RUN: not publishing and not saving.")
        return "dry_run"

    topic_tag = TOPIC_TAG
    token = stored_threads_token(db, env("THREADS_ACCESS_TOKEN", required=True))
    user_id = env("THREADS_USER_ID", required=True)
    row = {
        "source_platform": PLATFORM,
        "source_id": tool["id"],
        "source_text": f"{tool['name']}\n{tool['url']}",
        "target_platform": "threads",
        "processed_text": text,
    }
    result = None
    if kind == "carousel":
        try:
            result = publish_carousel(token, user_id, text, slide_urls, topic_tag=topic_tag)
        except Exception as error:
            print(f"Carousel failed ({str(error)[:300]}); posting the cover card on its own instead.")
            kind = "card_fallback"
    if result is None:
        try:
            result = publish_media(
                token, user_id, text,
                image_url=None if kind == "video" else media_url,
                video_url=media_url if kind == "video" else None,
                made_with_ai=kind == "video",  # AI voice
                topic_tag=topic_tag,
            )
        except Exception as error:
            print(f"Media post failed ({str(error)[:300]}); posting as a text post with the link instead.")
            try:
                result = publish_text(token, user_id, text, tool["url"], topic_tag=topic_tag)
                kind = "text_fallback"
            except Exception as error2:
                insert_content(db, {**row, "status": "failed", "buffer_result": {"error": str(error2)[:1000]}})
                raise
    details_saved = {
        "threads_post_id": result.get("id"), "kind": kind, "media": media_url, "source": tool["source"],
        "layout": layout, "palette": palette, "mode": mode, "template": template, "hook": data.get("_hook", ""),
        "stars": gh["stars"] if gh else None,
    }
    reply_text = (data.get("reply") or "").strip()
    if reply_text and result.get("id") and kind in ("carousel", "card", "video", "card_fallback"):
        import time

        time.sleep(30)
        try:
            reply = publish_reply(token, user_id, reply_text, result["id"])
            details_saved["reply_id"] = reply.get("id")
            print(f"Replied under the post: {reply_text}")
        except Exception as error:
            print(f"Reply under the post failed (needs the threads_manage_replies permission?): {str(error)[:200]}")
    insert_content(db, {**row, "status": "posted", "buffer_result": details_saved})
    print(f"Published to Threads: {result.get('id')} ({kind})")
    clean_old(db)
    return f"posted_{kind}"


def _json(text: str) -> dict | None:
    text = re.sub(r"^\x60{3}(?:json)?|\x60{3}$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


if __name__ == "__main__":
    main()
