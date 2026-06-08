"""
Zara Telegram bot — multi-tenant agent interface.

Every user is mapped to a stable internal tenant_id (tg:<user_id>).
Messages from the same tenant are processed sequentially; different tenants
run concurrently.  Conversation history is persisted in SQLite between
restarts.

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

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile,
    MenuButtonWebApp, WebAppInfo,
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
)
from starlette.concurrency import run_in_threadpool

from zara import config
from zara.core.agent import run_agent, execute_confirmed
from zara.memory.vault import init_vault, list_note_paths

from bot.telegram_auth import derive_tenant_id
from bot.sessions import acquire_turn, InMemorySessionStore, get_session_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s [bot] %(levelname)s %(message)s")
log = logging.getLogger(__name__)

TELEGRAM_TOKEN   = os.getenv("TELEGRAM_BOT_TOKEN", "")
MINI_APP_URL     = os.getenv("MINI_APP_URL", "")    # e.g. https://yourapp.example.com

# ── Session storage (SQLite for durability) ───────────────────────────────────
_sessions = get_session_store()

# ── In-process pending confirmations {callback_key: payload} ─────────────────
_PENDING: dict[str, dict] = {}

# ── i18n strings ─────────────────────────────────────────────────────────────

_STRINGS = {
    "en": {
        "start": (
            "hey. i'm zara.\n\n"
            "think of me as that friend who actually remembers everything "
            "and gets stuff done.\n\n"
            "gmail, calendar, web, your notes — just talk."
        ),
        "reset_done":       "conversation history cleared.",
        "no_pending":       "no pending memories.",
        "pending_count":    "{n} pending memories:",
        "on_it":            "on it…",
        "cancelled":        "cancelled.",
        "done":             "done.",
        "error":            "error: {e}",
        "action_expired":   "⚠️ action expired. please repeat your request.",
        "executing":        "executing…",
        "approved":         "✅ approved: {title}",
        "rejected":         "❌ rejected: {title}",
        "memory_btn":       "Memory",
    },
    "ru": {
        "start": (
            "привет. я зара.\n\n"
            "думай обо мне как о друге, который всё помнит и всё делает.\n\n"
            "gmail, календарь, интернет, твои заметки — просто говори."
        ),
        "reset_done":       "история разговора очищена.",
        "no_pending":       "нет ожидающих воспоминаний.",
        "pending_count":    "{n} ожидающих воспоминаний:",
        "on_it":            "работаю…",
        "cancelled":        "отменено.",
        "done":             "готово.",
        "error":            "ошибка: {e}",
        "action_expired":   "⚠️ действие устарело. повторите запрос.",
        "executing":        "выполняю…",
        "approved":         "✅ одобрено: {title}",
        "rejected":         "❌ отклонено: {title}",
        "memory_btn":       "Память",
    },
    "uz": {
        "start": (
            "salom. men zara.\n\n"
            "meni hamma narsani eslab qoladigan va ishlarni bajaradigan "
            "do'st sifatida o'yla.\n\n"
            "gmail, taqvim, internet, eslatmalar — shunchaki gapir."
        ),
        "reset_done":       "suhbat tarixi tozalandi.",
        "no_pending":       "kutayotgan xotiralar yo'q.",
        "pending_count":    "{n} ta kutayotgan xotira:",
        "on_it":            "ishlayapman…",
        "cancelled":        "bekor qilindi.",
        "done":             "tayyor.",
        "error":            "xato: {e}",
        "action_expired":   "⚠️ amal muddati o'tdi. iltimos qayta so'rang.",
        "executing":        "bajarilmoqda…",
        "approved":         "✅ tasdiqlandi: {title}",
        "rejected":         "❌ rad etildi: {title}",
        "memory_btn":       "Xotira",
    },
}


def _t(lang: str, key: str, **kw) -> str:
    strings = _STRINGS.get(lang, _STRINGS["en"])
    tmpl = strings.get(key, _STRINGS["en"].get(key, key))
    return tmpl.format(**kw) if kw else tmpl


def _lang(update: Update) -> str:
    lc = (update.effective_user.language_code or "en").lower()[:2]
    return lc if lc in _STRINGS else "en"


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
    import uuid
    key = uuid.uuid4().hex[:10]
    _PENDING[key] = payload
    return key


# ── Handlers ──────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lang = _lang(update)
    await update.message.reply_text(_t(lang, "start"))

    # Set bot menu button to open Mini App if configured
    if MINI_APP_URL:
        try:
            await context.bot.set_chat_menu_button(
                chat_id=update.effective_chat.id,
                menu_button=MenuButtonWebApp(
                    text=_t(lang, "memory_btn"),
                    web_app=WebAppInfo(url=MINI_APP_URL),
                ),
            )
        except Exception as e:
            log.debug("menu button set failed: %s", e)


async def cmd_reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    tenant_id = derive_tenant_id(user_id)
    _sessions.clear(tenant_id)
    await update.message.reply_text(_t(_lang(update), "reset_done"))


async def cmd_memories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lang = _lang(update)
    pending = _get_pending_memories(limit=5)
    if not pending:
        await update.message.reply_text(_t(lang, "no_pending"))
        return
    await update.message.reply_text(_t(lang, "pending_count", n=len(pending)))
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
    data  = query.data or ""
    lang  = _lang(update)
    if ":" not in data:
        return

    action, payload_key = data.split(":", 1)

    if action == "confirm":
        payload = _PENDING.pop(payload_key, None)
        if not payload:
            await query.edit_message_text(_t(lang, "action_expired"))
            return
        await query.edit_message_text(_t(lang, "executing"))
        try:
            result = await run_in_threadpool(execute_confirmed, payload)
            await query.edit_message_text(result)
        except Exception as e:
            await query.edit_message_text(_t(lang, "error", e=e))
        return

    if action == "cancel":
        _PENDING.pop(payload_key, None)
        await query.edit_message_text(_t(lang, "cancelled"))
        return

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
        await query.edit_message_text(_t(lang, "approved", title=title))
    elif action == "mem_reject":
        post.metadata["status"] = "rejected"
        path.write_text(fm_lib.dumps(post), encoding="utf-8")
        await query.edit_message_text(_t(lang, "rejected", title=title))


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.message.text or "").strip()
    if not text:
        return

    user_id   = update.effective_user.id
    tenant_id = derive_tenant_id(user_id)
    lang      = _lang(update)

    await update.message.chat.send_action("typing")
    thinking = await update.message.reply_text(_t(lang, "on_it"))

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

    # Serialize turns per tenant; different tenants run concurrently
    async with acquire_turn(tenant_id):
        history = _sessions.get_history(tenant_id)

        try:
            result = await run_in_threadpool(
                run_agent, text, send_update_sync, None, history
            )
        except Exception as e:
            await thinking.delete()
            await update.message.reply_text(_t(lang, "error", e=e))
            log.exception("agent error for tenant %s", tenant_id)
            return

        await thinking.delete()

        if result.get("confirmation_required"):
            summary = result["summary"]
            key     = _store_pending(result["payload"])
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ yes, do it", callback_data=f"confirm:{key}"),
                InlineKeyboardButton("❌ cancel",     callback_data=f"cancel:{key}"),
            ]])
            await update.message.reply_text(summary, reply_markup=kb, parse_mode="Markdown")
            _sessions.append_turn(tenant_id, text, summary)
            for i, png in enumerate(result.get("screenshots", [])):
                await update.message.reply_photo(
                    photo=InputFile(io.BytesIO(png), filename=f"shot_{i}.png"),
                )
            return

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
            await update.message.reply_text(_t(lang, "done"))

        response_text = answer or _t(lang, "done")
        _sessions.append_turn(tenant_id, text, response_text)

        asyncio.create_task(_learn(tenant_id, text, response_text))


async def _learn(tenant_id: str, user_msg: str, zara_response: str) -> None:
    try:
        loop = asyncio.get_event_loop()
        from zara.core.learn import learn_from_exchange
        await loop.run_in_executor(
            None, learn_from_exchange, user_msg, zara_response, "telegram",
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
    log.info("Zara multi-tenant bot starting…")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
