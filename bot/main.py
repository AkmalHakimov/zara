"""
Zara Telegram bot — real agent interface.

Any message → agent runs (browser, search, weather, Gmail, Calendar, memory)
              → sends answer + screenshots
Write actions (calendar create, email send) → confirmation inline buttons

Run: python -m bot.main
"""
from __future__ import annotations
import asyncio
import io
import json
import logging
import os
import base64
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
)
from starlette.concurrency import run_in_threadpool

from zara import config
from zara.core.agent import run_agent, execute_confirmed
from zara.memory.vault import init_vault, list_note_paths

logging.basicConfig(level=logging.INFO, format="%(asctime)s [bot] %(levelname)s %(message)s")
log = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")

# ── In-memory pending confirmations {callback_data_key: payload} ──────────────
_PENDING: dict[str, dict] = {}

# ── Per-user conversation history {user_id: [{"role": ..., "content": ...}]} ──
_HISTORY: dict[int, list] = {}
_HISTORY_MAX = 20  # max messages to keep per user (10 exchanges)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _encode_path(path: Path) -> str:
    return base64.urlsafe_b64encode(str(path).encode()).decode()


def _decode_path(s: str) -> Path:
    return Path(base64.urlsafe_b64decode(s.encode()).decode())


def _get_pending_memories(limit: int = 5) -> list[dict]:
    import frontmatter as fm_lib
    results = []
    paths = list_note_paths(config.MEMORIES_DIR)
    paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)
    for p in paths:
        try:
            post = fm_lib.loads(p.read_text(encoding="utf-8"))
            if post.metadata.get("status") == "pending":
                results.append({
                    "path":       p,
                    "path_id":    _encode_path(p),
                    "title":      post.metadata.get("title", p.stem)[:80],
                    "type":       post.metadata.get("type", "note"),
                    "confidence": post.metadata.get("confidence", 1.0),
                })
        except Exception:
            pass
        if len(results) >= limit:
            break
    return results


def _store_pending(payload: dict) -> str:
    """Store a confirmation payload, return a short key."""
    import uuid
    key = uuid.uuid4().hex[:10]
    _PENDING[key] = payload
    return key


# ── Handlers ──────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        f"hey. i'm zara.\n\n"
        "think of me as that friend who actually remembers everything and gets shit done.\n\n"
        "gmail, calendar, imessage, web, your notes — i've got it all. just talk."
    )


async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    _HISTORY.pop(user_id, None)
    await update.message.reply_text("conversation history cleared.")


async def cmd_memories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    pending = _get_pending_memories(limit=5)
    if not pending:
        await update.message.reply_text("no pending memories.")
        return
    await update.message.reply_text(f"{len(pending)} pending memories:")
    for m in pending:
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ approve", callback_data=f"mem_approve:{m['path_id']}"),
            InlineKeyboardButton("❌ reject",  callback_data=f"mem_reject:{m['path_id']}"),
        ]])
        conf = int(m["confidence"] * 100)
        await update.message.reply_text(
            f"[{m['type'].upper()}] {conf}%\n{m['title']}", reply_markup=kb,
        )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if ":" not in data:
        return

    action, payload_key = data.split(":", 1)

    # ── Write-action confirmation ─────────────────────────────────────────────
    if action == "confirm":
        payload = _PENDING.pop(payload_key, None)
        if not payload:
            await query.edit_message_text("⚠️ action expired. please repeat your request.")
            return
        await query.edit_message_text("executing…")
        try:
            result = await run_in_threadpool(execute_confirmed, payload)
            await query.edit_message_text(result)
        except Exception as e:
            await query.edit_message_text(f"❌ failed: {e}")
        return

    if action == "cancel":
        _PENDING.pop(payload_key, None)
        await query.edit_message_text("cancelled.")
        return

    # ── Memory approve/reject ─────────────────────────────────────────────────
    try:
        path = _decode_path(payload_key)
    except Exception:
        await query.edit_message_text("error: bad path")
        return

    if not path.exists():
        await query.edit_message_text("memory no longer exists")
        return

    import frontmatter as fm_lib
    post  = fm_lib.loads(path.read_text(encoding="utf-8"))
    title = post.metadata.get("title", "")[:60]

    if action == "mem_approve":
        post.metadata["status"] = "approved"
        path.write_text(fm_lib.dumps(post), encoding="utf-8")
        await query.edit_message_text(f"✅ approved: {title}")
    elif action == "mem_reject":
        post.metadata["status"] = "rejected"
        path.write_text(fm_lib.dumps(post), encoding="utf-8")
        await query.edit_message_text(f"❌ rejected: {title}")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.message.text or "").strip()
    if not text:
        return

    await update.message.chat.send_action("typing")
    thinking = await update.message.reply_text("on it…")

    loop = asyncio.get_event_loop()

    async def send_update_async(msg: str):
        try:
            await update.message.reply_text(f"⏳ {msg}")
        except Exception:
            pass

    def send_update_sync(msg: str):
        future = asyncio.run_coroutine_threadsafe(send_update_async(msg), loop)
        try:
            future.result(timeout=8)
        except Exception:
            pass

    user_id = update.effective_user.id
    history = _HISTORY.get(user_id, [])

    try:
        result = await run_in_threadpool(run_agent, text, send_update_sync, None, history)
    except Exception as e:
        await thinking.delete()
        await update.message.reply_text(f"error: {e}")
        log.exception("agent error")
        return

    await thinking.delete()

    # ── Write action needs confirmation ───────────────────────────────────────
    if result.get("confirmation_required"):
        summary = result["summary"]
        key     = _store_pending(result["payload"])
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ yes, do it", callback_data=f"confirm:{key}"),
            InlineKeyboardButton("❌ cancel",     callback_data=f"cancel:{key}"),
        ]])
        await update.message.reply_text(summary, reply_markup=kb, parse_mode="Markdown")

        # Save partial history so context is preserved after confirmation
        history.append({"role": "user", "content": text})
        history.append({"role": "assistant", "content": summary})
        _HISTORY[user_id] = history[-_HISTORY_MAX:]

        # Send any screenshots taken before the confirmation
        for i, png in enumerate(result.get("screenshots", [])):
            await update.message.reply_photo(
                photo=InputFile(io.BytesIO(png), filename=f"shot_{i}.png"),
            )
        return

    # ── Normal answer ─────────────────────────────────────────────────────────
    answer      = (result.get("answer") or "").strip()
    screenshots = result.get("screenshots", [])

    if answer:
        for chunk in _split(answer, 4000):
            try:
                await update.message.reply_text(chunk, parse_mode="Markdown")
            except Exception:
                await update.message.reply_text(chunk)

    for i, png in enumerate(screenshots):
        try:
            await update.message.reply_photo(
                photo=InputFile(io.BytesIO(png), filename=f"shot_{i}.png"),
                caption="📸" if i == 0 else "",
            )
        except Exception as e:
            log.warning("screenshot send failed: %s", e)

    for f in result.get("files", []):
        try:
            await update.message.reply_document(
                document=InputFile(io.BytesIO(f["data"]), filename=f["name"]),
                caption=f["name"],
            )
        except Exception as e:
            log.warning("file send failed: %s", e)

    if not answer and not screenshots and not result.get("files"):
        await update.message.reply_text("done.")

    # Update conversation history
    history.append({"role": "user", "content": text})
    history.append({"role": "assistant", "content": answer or "done."})
    _HISTORY[user_id] = history[-_HISTORY_MAX:]

    # Background memory learning from the full exchange
    asyncio.create_task(_learn(text, answer))


async def _learn(user_msg: str, zara_response: str):
    try:
        loop = asyncio.get_event_loop()
        from zara.core.learn import learn_from_exchange
        await loop.run_in_executor(
            None, learn_from_exchange, user_msg, zara_response, "telegram"
        )
    except Exception:
        pass


def _split(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks = []
    while text:
        chunks.append(text[:limit])
        text = text[limit:]
    return chunks


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    if not TELEGRAM_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not set in .env")
    init_vault()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CommandHandler("memories", cmd_memories))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    log.info("Zara agent bot starting…")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
