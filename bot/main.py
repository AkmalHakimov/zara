"""
Zara Telegram bot.

Commands:
  /start              – greeting
  /search <query>     – hybrid search results
  /memories           – list pending memories with approve/reject buttons

Any other text → pipeline.process_text() + pipeline.ask() → reply

Run with:
    python -m bot.main
"""
from __future__ import annotations
import logging
import os
import base64
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from zara.core.pipeline import get_pipeline
from zara.memory.vault import init_vault, list_note_paths, read_note
from zara import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [bot] %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")


# ── Helpers ────────────────────────────────────────────────────────────────

def _encode_path(path: Path) -> str:
    return base64.urlsafe_b64encode(str(path).encode()).decode()


def _decode_path(s: str) -> Path:
    return Path(base64.urlsafe_b64decode(s.encode()).decode())


def _get_pending_memories(limit: int = 5) -> list[dict]:
    """Return up to `limit` pending memory notes."""
    import frontmatter as fm_lib

    results = []
    paths = list_note_paths(config.MEMORIES_DIR)
    paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)
    for p in paths:
        try:
            raw = p.read_text(encoding="utf-8")
            post = fm_lib.loads(raw)
            if post.metadata.get("status") == "pending":
                results.append({
                    "path": p,
                    "path_id": _encode_path(p),
                    "title": post.metadata.get("title", p.stem)[:80],
                    "type": post.metadata.get("type", "note"),
                    "confidence": post.metadata.get("confidence", 1.0),
                })
        except Exception:
            pass
        if len(results) >= limit:
            break
    return results


# ── Handlers ───────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = config.OWNER_NAME
    await update.message.reply_text(
        f"Hi {name}! I'm Zara, your personal memory agent.\n\n"
        "Send me anything — a thought, a task, a decision — and I'll remember it.\n"
        "Use /search <query> to find memories, or /memories to review pending extractions."
    )


async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = " ".join(context.args or [])
    if not query:
        await update.message.reply_text("Usage: /search <your query>")
        return

    await update.message.reply_text(f"Searching for: {query}…")
    pipeline = get_pipeline()
    results = pipeline.search(query, top_k=5)

    if not results:
        await update.message.reply_text("No results found.")
        return

    lines = []
    for i, r in enumerate(results, 1):
        title = r.get("note_title", "Untitled")
        score = r.get("score", 0.0)
        snippet = r.get("content", "")[:120].replace("\n", " ")
        lines.append(f"{i}. *{title}* (score={score:.2f})\n{snippet}")

    await update.message.reply_text("\n\n".join(lines), parse_mode="Markdown")


async def cmd_memories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    pending = _get_pending_memories(limit=5)
    if not pending:
        await update.message.reply_text("No pending memories to review.")
        return

    await update.message.reply_text(f"📋 {len(pending)} pending memories:")

    for m in pending:
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Approve", callback_data=f"approve:{m['path_id']}"),
                InlineKeyboardButton("❌ Reject",  callback_data=f"reject:{m['path_id']}"),
            ]
        ])
        conf_pct = int(m["confidence"] * 100)
        text = (
            f"*[{m['type'].upper()}]* ({conf_pct}% confidence)\n"
            f"{m['title']}"
        )
        await update.message.reply_text(text, reply_markup=keyboard, parse_mode="Markdown")


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    data = query.data or ""
    if ":" not in data:
        return

    action, path_id = data.split(":", 1)
    try:
        path = _decode_path(path_id)
    except Exception:
        await query.edit_message_text("Error: could not decode memory path.")
        return

    if not path.exists():
        await query.edit_message_text("Memory file no longer exists.")
        return

    import frontmatter as fm_lib
    raw = path.read_text(encoding="utf-8")
    post = fm_lib.loads(raw)

    if action == "approve":
        post.metadata["status"] = "approved"
        path.write_text(fm_lib.dumps(post), encoding="utf-8")
        await query.edit_message_text(f"✅ Approved: {post.metadata.get('title','')[:60]}")
    elif action == "reject":
        post.metadata["status"] = "rejected"
        path.write_text(fm_lib.dumps(post), encoding="utf-8")
        await query.edit_message_text(f"❌ Rejected: {post.metadata.get('title','')[:60]}")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or ""
    if not text.strip():
        return

    # Show typing indicator
    await update.message.chat.send_action("typing")

    pipeline = get_pipeline()

    # Ingest
    result = pipeline.process_text(text, source="telegram")
    notes_saved = result.get("notes_saved", 0)

    # Answer
    try:
        answer = pipeline.ask(text)
    except Exception as e:
        answer = f"(Zara could not answer: {e})"

    reply = answer
    if notes_saved > 0:
        reply += f"\n\n_[{notes_saved} memory note(s) saved]_"

    await update.message.reply_text(reply, parse_mode="Markdown")


# ── Main ───────────────────────────────────────────────────────────────────

def main() -> None:
    if not TELEGRAM_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in .env")

    init_vault()

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("search", cmd_search))
    app.add_handler(CommandHandler("memories", cmd_memories))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    log.info("Zara bot starting (polling)…")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
