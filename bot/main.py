"""
Zara Telegram bot — multi-tenant agent interface.

Every validated Telegram user is mapped to a stable opaque tenant_id.
Messages from the same tenant are processed sequentially; different tenants
run concurrently.  Conversation history is persisted in SQLite between
restarts.

Run: python -m bot.main
"""
from __future__ import annotations
import asyncio
import io
import logging
import os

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

from zara.core.agent import run_agent, execute_confirmed
from zara.memory.vault import init_vault

from api.deps import (
    get_context_service,
    get_memory_platform,
    get_memory_service,
    resolve_telegram_tenant,
)
from bot.sessions import acquire_turn, get_session_store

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

def _telegram_identity(update: Update) -> dict:
    user = update.effective_user
    return {
        "user_id": user.id,
        "first_name": user.first_name or "",
        "last_name": user.last_name or "",
        "username": user.username or "",
        "language_code": user.language_code or "",
    }


def _tenant_id(update: Update) -> str:
    return resolve_telegram_tenant(_telegram_identity(update))


def _get_pending_memories(tenant_id: str, limit: int = 5) -> list[dict]:
    memories = get_memory_service().list_memories(tenant_id, limit=limit * 4)
    return [m for m in memories if m.get("status") == "pending"][:limit]


def _store_pending(payload: dict, tenant_id: str) -> str:
    import uuid
    key = uuid.uuid4().hex[:10]
    _PENDING[key] = {"tenant_id": tenant_id, "payload": payload}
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
    tenant_id = _tenant_id(update)
    _sessions.clear(tenant_id)
    await update.message.reply_text(_t(_lang(update), "reset_done"))


async def cmd_memories(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lang = _lang(update)
    tenant_id = _tenant_id(update)
    pending = _get_pending_memories(tenant_id, limit=5)
    if not pending:
        await update.message.reply_text(_t(lang, "no_pending"))
        return
    await update.message.reply_text(_t(lang, "pending_count", n=len(pending)))
    for m in pending:
        conf = int(m["confidence"] * 100)
        await update.message.reply_text(
            f"[{m['type'].upper()}] {conf}%\n{m['text'][:300]}",
        )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data  = query.data or ""
    lang  = _lang(update)
    if ":" not in data:
        return

    action, payload_key = data.split(":", 1)
    tenant_id = _tenant_id(update)

    if action == "confirm":
        pending = _PENDING.pop(payload_key, None)
        if not pending or pending["tenant_id"] != tenant_id:
            await query.edit_message_text(_t(lang, "action_expired"))
            return
        await query.edit_message_text(_t(lang, "executing"))
        try:
            result = await run_in_threadpool(execute_confirmed, pending["payload"])
            await query.edit_message_text(result)
        except Exception as e:
            await query.edit_message_text(_t(lang, "error", e=e))
        return

    if action == "cancel":
        pending = _PENDING.get(payload_key)
        if pending and pending["tenant_id"] == tenant_id:
            _PENDING.pop(payload_key, None)
        await query.edit_message_text(_t(lang, "cancelled"))
        return


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.message.text or "").strip()
    if not text:
        return

    tenant_id = _tenant_id(update)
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
        context_packet = await run_in_threadpool(
            get_context_service().build_context,
            tenant_id,
            text,
            history,
            4000,
        )

        try:
            result = await run_in_threadpool(
                run_agent, text, send_update_sync, None, history, context_packet
            )
        except Exception as e:
            await thinking.delete()
            await update.message.reply_text(_t(lang, "error", e=e))
            log.exception("agent error for tenant %s", tenant_id)
            return

        await thinking.delete()

        if result.get("confirmation_required"):
            summary = result["summary"]
            key     = _store_pending(result["payload"], tenant_id)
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
        platform = get_memory_platform()
        await loop.run_in_executor(None, platform.language_style.observe_message, tenant_id, user_msg)
        await loop.run_in_executor(
            None,
            platform.memory.learn_exchange,
            tenant_id,
            user_msg,
            zara_response,
            "telegram",
        )
    except Exception:
        log.exception("tenant learning failed for %s", tenant_id)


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
