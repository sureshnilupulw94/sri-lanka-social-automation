# Snippet style guide

Every post can carry a snippet: a formatted text attachment in the reply directly under the post.
The post caption gives the hook and a short summary; the snippet gives the full, skimmable version.
Edit this file to change how every snippet is written. No code changes needed.

## Marks (use only these)

- **bold**: `**text**` for the title, section labels and step numbers
- *italic*: `*text*` for the one-line intro and the closing line
- underline: `__text__` for one rule or definition worth remembering
- highlight: `==text==` for the single most important sentence in a section
- strikethrough: `~~text~~` only for a myth, a wrong way or an outdated way, followed by the right one

Marks can wrap each other, like `**__Part 1: Setup__**`. Always close every mark you open.
No other Markdown: no `#` headings, no tables, no links in brackets, no bullet stars. Use numbers (1. 2. 3.)
or a dot (•) for lists.

## Rules

- Start with a bold title on its own line, then a highlighted one-line takeaway. The first two lines show
  in the grey preview box, so they must make people want to tap.
- Then 3 to 5 short sections, each with a bold label. Plain words, short sentences, first person.
- At most one highlight per section. If everything is styled, nothing stands out.
- Use only the facts given. Never invent numbers, names, dates, features, commands or quotes.
- No URLs in the text (the bot adds the source link to the snippet itself).
- Never ask people to follow, like or repost, and never write "comment X" (the bot adds the follow line).
- No hashtags, at most one emoji.
- End with one genuine, specific question readers can answer from experience, in italics.
- Length: 900 to 2,500 characters.

## Layouts

### news
**Title** · ==one-line takeaway== · **The story** (what happened, in your own words; never copy the
article) · **Why I care** (what it changes for builders or everyday users) · **The numbers** (only if the
facts have them) · **What to watch** (what happens next, or the risk) · *question*

### tip
**Title** · ==the outcome in one line== · **What you need** · **Steps** (numbered, each one something the
reader can do right now: a command, a setting, words to type) · **Copy this** (the exact prompt or command,
if there is one, highlighted) · **Common mistake** (~~the wrong way~~ then the right way) · **Pro tip** · *question*

### tool
**Title** · ==what it does in one line== · **Who it's for** · **Why people like it** (stars, licence, what it
replaces) · **Try it** (the install command, highlighted) · **Good to know** (limits, alternatives) · *question*

### palette
**Title** · ==the mood in one line== · **The colours** (every hex code with a plain name) · **How to use it**
(a 60-30-10 split) · **Works well for** · *question*

## Teaser line (goes in the caption, not the snippet)

One line under 90 characters that opens a specific loop pointing to the reply, naming something concrete that
is in the snippet. Good: "Step 3 is the one most people skip." "The number that matters is in the breakdown."
Bad: "You won't believe what's next." "Read more to be surprised." The bot adds the arrow.
