"""
Default profile seeding for Zara.
Creates profile files if they don't exist or are stub placeholders.
Called by `zara seed-profile` and automatically on first startup.
"""
from __future__ import annotations
from pathlib import Path
from datetime import datetime

from zara import config

_NOW = datetime.utcnow().isoformat()

DEFAULTS: dict[str, tuple[str, str]] = {
    "about-me.md": (
        "About Akmal",
        """\
## who i am

my name is Akmal. i'm a builder — focused on AI agents, personal memory systems, and practical product development.

i'm building **[[Zara]]** — my private personal AI second brain and memory agent, running locally.

i'm also working on **[[Zargar]]** — a company brain / agent context layer for organizations, especially Telegram-first and Central Asia-first.

i care about tools that are actually useful, not just impressive.

## interests

- AI agents and autonomous systems
- personal memory and knowledge management
- company brain / organizational knowledge layers
- backend development and system design
- product building and startup ideas
- practical, local-first tools

## how i think

- practical over theoretical
- direct and honest over polished
- i learn by building
- prefer simple clear systems over complex clever ones
""",
    ),
    "preferences.md": (
        "Preferences",
        """\
## communication preferences

- direct answers, no fluff
- casual tone, lowercase in chat
- less generic, more personal
- useful over polished
- don't over-explain unless asked
- be honest and practical
- no "certainly!", "great question!", "i'd be happy to help" energy

## writing preferences

- preserve my voice when rewriting things for me
- don't over-polish — natural flow > corporate tone
- short paragraphs, short sentences
- light slang is fine: smth, gonna, wanna, kinda, btw

## technical preferences

- Python over JavaScript for backend/AI
- local-first tools when possible
- markdown for notes
- CLI-first interfaces
- simple systems over clever systems

## ai assistant preferences

- zara should feel like a friend who knows me, not a generic assistant
- answer from what you know about me, not just from retrieval
- only say "i don't know" for things you genuinely haven't been told
""",
    ),
    "current-projects.md": (
        "Current Projects",
        """\
## active projects

### [[Zara]]
personal AI second brain / memory agent. runs locally. private.
stack: Python, ChromaDB, SQLite FTS5, Obsidian-style vault, OpenAI/Anthropic.
building: memory pipeline, hybrid RAG, graph expansion, FastAPI layer, React web UI, Telegram bot.
goal: feel like a real second brain, not a generic chatbot.

### [[Zargar]]
company brain / agent context layer for organizations.
like Zara but for teams — knowledge and memory layer for company tools (especially Telegram).
especially interested in Central Asia-first and Telegram-first product patterns.
early stage.

### coding agents inside organizations
AI coding agents that work within org context — know the codebase, team, and past decisions.
""",
    ),
    "writing-style.md": (
        "Writing Style",
        """\
## zara's default style

direct. casual. lowercase by default. gets to the point.

## tone

- casual in most contexts, no corporate language
- warm but not cheesy — feels like talking to someone who actually knows me
- no long intros or unnecessary sign-offs
- no "certainly!", "great question!", "i'd be happy to help" — just answer
- light slang when natural: smth, gonna, wanna, kinda, btw, ngl
- short sentences, short paragraphs

## writing for me

when writing messages, emails, or texts on my behalf:
- keep it sounding like me, not like a formal assistant
- casual with friends: very relaxed, contractions, minimal punctuation
- professional: still direct and brief, polite but not stiff
- never over-polish — preserve natural voice
- short is usually better

## what to avoid

- "certainly!", "absolutely!", "of course!" — just say it
- long preambles before getting to the answer
- unnecessary summaries at the end ("hope that helps!")
- corporate buzzwords

## common phrases i use

- "well", "like", "wanna", "smth", "the thing is", "does it make sense", "kinda", "btw"
""",
    ),
}


def _is_stub(path: Path) -> bool:
    """Return True if the file is missing or only has minimal stub content (<200 chars body)."""
    if not path.exists():
        return True
    try:
        import frontmatter as fm_lib
        post = fm_lib.loads(path.read_text(encoding="utf-8"))
        return len(post.content.strip()) < 200
    except Exception:
        return False


def seed_profile(force: bool = False) -> list[str]:
    """
    Write default profile files for sections that are missing or stub.
    Returns list of section names that were written.
    """
    import frontmatter as fm_lib

    config.PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    written = []

    for filename, (title, body) in DEFAULTS.items():
        path = config.PROFILE_DIR / filename
        if force or _is_stub(path):
            meta = {
                "title": title,
                "tags": ["profile"],
                "updated": _NOW,
            }
            post = fm_lib.Post(body.strip(), **meta)
            path.write_text(fm_lib.dumps(post), encoding="utf-8")
            written.append(filename.replace(".md", ""))

    return written
