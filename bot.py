import json
import logging
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    InputMediaPhoto, InputMediaVideo
)
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    ContextTypes, MessageHandler, filters
)

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
DB_PATH = os.getenv("DATABASE_PATH", "censorme.sqlite3")
MAX_ITEMS = int(os.getenv("MAX_DRAFT_ITEMS", "10"))
DELETE_ORIGINAL = os.getenv("DELETE_ORIGINAL", "false").lower() == "true"

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=os.getenv("LOG_LEVEL", "INFO"),
)
log = logging.getLogger("CensorMe")


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS drafts (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                item_id INTEGER NOT NULL,
                media_type TEXT NOT NULL,
                file_id TEXT NOT NULL,
                caption TEXT,
                spoiler INTEGER NOT NULL DEFAULT 0,
                source_message_id INTEGER,
                PRIMARY KEY (chat_id, user_id, item_id)
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS dashboards (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        self.db.commit()

    def items(self, chat_id, user_id):
        return self.db.execute(
            "SELECT * FROM drafts WHERE chat_id=? AND user_id=? ORDER BY item_id",
            (chat_id, user_id)
        ).fetchall()

    def add(self, chat_id, user_id, media_type, file_id, caption, source_message_id):
        count = len(self.items(chat_id, user_id))
        if count >= MAX_ITEMS:
            return False
        next_id = max([r["item_id"] for r in self.items(chat_id, user_id)] or [0]) + 1
        self.db.execute(
            "INSERT INTO drafts VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
            (chat_id, user_id, next_id, media_type, file_id, caption, source_message_id)
        )
        self.db.commit()
        return True

    def toggle(self, chat_id, user_id, item_id):
        self.db.execute(
            "UPDATE drafts SET spoiler=1-spoiler WHERE chat_id=? AND user_id=? AND item_id=?",
            (chat_id, user_id, item_id)
        )
        self.db.commit()

    def remove(self, chat_id, user_id, item_id):
        rows = self.items(chat_id, user_id)
        keep = [dict(r) for r in rows if r["item_id"] != item_id]
        self.replace(chat_id, user_id, keep)

    def move(self, chat_id, user_id, item_id, direction):
        rows = [dict(r) for r in self.items(chat_id, user_id)]
        index = next((i for i, r in enumerate(rows) if r["item_id"] == item_id), None)
        if index is None:
            return
        target = index + direction
        if target < 0 or target >= len(rows):
            return
        rows[index], rows[target] = rows[target], rows[index]
        self.replace(chat_id, user_id, rows)

    def replace(self, chat_id, user_id, rows):
        self.db.execute("DELETE FROM drafts WHERE chat_id=? AND user_id=?", (chat_id, user_id))
        for idx, row in enumerate(rows, start=1):
            self.db.execute(
                "INSERT INTO drafts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (chat_id, user_id, idx, row["media_type"], row["file_id"],
                 row["caption"], row["spoiler"], row["source_message_id"])
            )
        self.db.commit()

    def clear(self, chat_id, user_id):
        self.db.execute("DELETE FROM drafts WHERE chat_id=? AND user_id=?", (chat_id, user_id))
        self.db.commit()

    def dashboard_id(self, chat_id, user_id):
        row = self.db.execute(
            "SELECT message_id FROM dashboards WHERE chat_id=? AND user_id=?",
            (chat_id, user_id)
        ).fetchone()
        return row["message_id"] if row else None

    def set_dashboard_id(self, chat_id, user_id, message_id):
        self.db.execute(
            "INSERT OR REPLACE INTO dashboards VALUES (?, ?, ?)",
            (chat_id, user_id, message_id)
        )
        self.db.commit()


store = Store(DB_PATH)


def label(item):
    return {"photo": "📷 Foto", "video": "🎥 Video", "animation": "🎞 GIF"}.get(item["media_type"], "📎 Media")


def dashboard_text(items):
    lines = [
        "✦ *CENSOR\\ME · MEDIA COMPOSER*",
        "",
        "Media yang kamu kirim akan masuk ke draft pribadi ini.",
        "Atur urutan dan spoiler, lalu tekan *SEND ALBUM*.",
        "",
    ]
    if not items:
        lines += ["_Belum ada media._", "", "Kirim foto, video, atau GIF ke chat ini untuk menambahkannya."]
    else:
        for i, item in enumerate(items, 1):
            status = "🫣 SPOILER" if item["spoiler"] else "👁 NORMAL"
            cap = (item["caption"] or "").replace("\n", " ")
            if len(cap) > 34:
                cap = cap[:31] + "..."
            suffix = f" · _{cap}_" if cap else ""
            lines.append(f"*{i}.* {label(item)} · {status}{suffix}")
        lines += ["", f"*Total: {len(items)}/{MAX_ITEMS} media*"]
    lines += ["", "_Catatan: GIF dikirim terpisah; foto dan video dapat menjadi satu album._"]
    return "\n".join(lines)


def keyboard(items):
    rows = []
    for idx, item in enumerate(items, 1):
        item_id = item["item_id"]
        state = "🫣 ON" if item["spoiler"] else "👁 OFF"
        rows.append([
            InlineKeyboardButton(f"{idx} {state}", callback_data=f"t:{item_id}"),
            InlineKeyboardButton("⬆️", callback_data=f"u:{item_id}"),
            InlineKeyboardButton("⬇️", callback_data=f"d:{item_id}"),
            InlineKeyboardButton("✖️", callback_data=f"r:{item_id}"),
        ])
    if items:
        rows.append([
            InlineKeyboardButton("📤 SEND ALBUM", callback_data="send"),
            InlineKeyboardButton("🗑 CLEAR ALL", callback_data="clear"),
        ])
    rows.append([InlineKeyboardButton("ℹ️ HELP", callback_data="help")])
    return InlineKeyboardMarkup(rows)


async def refresh_dashboard(chat_id, user_id, context, force_new=False):
    items = store.items(chat_id, user_id)
    text = dashboard_text(items)
    markup = keyboard(items)
    message_id = None if force_new else store.dashboard_id(chat_id, user_id)
    if message_id:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id, message_id=message_id,
                text=text, parse_mode="Markdown", reply_markup=markup
            )
            return
        except BadRequest as exc:
            if "Message is not modified" in str(exc):
                return
            log.info("Dashboard edit failed, creating replacement: %s", exc)
        except TelegramError:
            log.exception("Dashboard edit failed")
    sent = await context.bot.send_message(
        chat_id=chat_id, text=text, parse_mode="Markdown", reply_markup=markup
    )
    store.set_dashboard_id(chat_id, user_id, sent.message_id)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "Hai! Aku CensorMe. Kirim foto, video, atau GIF, lalu atur semuanya lewat dashboard. "
        "Foto/video bisa digabung menjadi satu album, dan spoiler bisa diatur per media."
    )
    await refresh_dashboard(update.effective_chat.id, update.effective_user.id, context, force_new=True)


async def new_draft(update: Update, context: ContextTypes.DEFAULT_TYPE):
    store.clear(update.effective_chat.id, update.effective_user.id)
    await refresh_dashboard(update.effective_chat.id, update.effective_user.id, context, force_new=True)


async def handle_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    user = update.effective_user
    if not msg or not user:
        return
    media_type = file_id = None
    if msg.photo:
        media_type, file_id = "photo", msg.photo[-1].file_id
    elif msg.video:
        media_type, file_id = "video", msg.video.file_id
    elif msg.animation:
        media_type, file_id = "animation", msg.animation.file_id
    elif msg.document:
        doc = msg.document
        mime, name = (doc.mime_type or "").lower(), (doc.file_name or "").lower()
        if mime == "video/mp4" or name.endswith(".mp4"):
            media_type, file_id = "video", doc.file_id
        elif mime == "image/gif" or name.endswith(".gif"):
            media_type, file_id = "animation", doc.file_id
    if not media_type:
        return
    added = store.add(msg.chat_id, user.id, media_type, file_id, msg.caption, msg.message_id)
    if not added:
        await msg.reply_text(f"Draft penuh. Batasnya {MAX_ITEMS} media. Kirim album atau hapus beberapa item dulu.")
        return
    await refresh_dashboard(msg.chat_id, user.id, context)
    if DELETE_ORIGINAL:
        try:
            await msg.delete()
        except TelegramError:
            log.warning("Could not delete source media; check bot permissions.")


async def send_item(context, chat_id, item):
    common = {"chat_id": chat_id, "caption": item["caption"], "has_spoiler": bool(item["spoiler"])}
    if item["media_type"] == "photo":
        await context.bot.send_photo(photo=item["file_id"], **common)
    elif item["media_type"] == "video":
        await context.bot.send_video(video=item["file_id"], supports_streaming=True, **common)
    else:
        await context.bot.send_animation(animation=item["file_id"], **common)


async def publish_draft(chat_id, user_id, context):
    items = [dict(r) for r in store.items(chat_id, user_id)]
    if not items:
        return "Draft masih kosong."
    # Telegram media groups support photo/video only. Send contiguous photo/video runs
    # as albums, and send GIF/animation as individual spoiler-capable messages.
    i = 0
    while i < len(items):
        item = items[i]
        if item["media_type"] == "animation":
            await send_item(context, chat_id, item)
            i += 1
            continue
        run = []
        while i < len(items) and items[i]["media_type"] in ("photo", "video"):
            run.append(items[i])
            i += 1
        if len(run) == 1:
            await send_item(context, chat_id, run[0])
        else:
            media = []
            for x in run:
                kwargs = {
                    "media": x["file_id"],
                    "caption": x["caption"],
                    "has_spoiler": bool(x["spoiler"]),
                }
                if x["media_type"] == "photo":
                    media.append(InputMediaPhoto(**kwargs))
                else:
                    media.append(InputMediaVideo(**kwargs, supports_streaming=True))
            await context.bot.send_media_group(chat_id=chat_id, media=media)
    store.clear(chat_id, user_id)
    return "Album berhasil dikirim. Draft sudah dikosongkan."


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    chat_id = query.message.chat_id
    data = query.data or ""
    # Dashboard belongs to the user who created it; do not let other group members edit it.
    if store.dashboard_id(chat_id, user_id) != query.message.message_id:
        await query.answer("Dashboard ini bukan milikmu. Kirim /start untuk membuat dashboard sendiri.", show_alert=True)
        return
    try:
        if data.startswith("t:"):
            store.toggle(chat_id, user_id, int(data.split(":")[1]))
        elif data.startswith("u:"):
            store.move(chat_id, user_id, int(data.split(":")[1]), -1)
        elif data.startswith("d:"):
            store.move(chat_id, user_id, int(data.split(":")[1]), 1)
        elif data.startswith("r:"):
            store.remove(chat_id, user_id, int(data.split(":")[1]))
        elif data == "clear":
            store.clear(chat_id, user_id)
        elif data == "send":
            result = await publish_draft(chat_id, user_id, context)
            await query.message.reply_text(result)
        elif data == "help":
            await query.message.reply_text(
                "Tombol per media: ON/OFF spoiler, panah untuk mengubah urutan, ✖️ untuk menghapus. "
                "SEND ALBUM menerbitkan draft. Foto/video dapat digabung; GIF dikirim terpisah."
            )
        await refresh_dashboard(chat_id, user_id, context)
    except Exception as exc:
        log.exception("Button action failed")
        await query.message.reply_text(f"Terjadi kesalahan saat memproses aksi: {exc}")


def main():
    if not TOKEN:
        raise RuntimeError("Isi TELEGRAM_BOT_TOKEN di .env")
    if not 1 <= MAX_ITEMS <= 10:
        raise RuntimeError("MAX_DRAFT_ITEMS harus 1 sampai 10")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("new", new_draft))
    app.add_handler(CommandHandler("help", start))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(
        filters.PHOTO | filters.VIDEO | filters.ANIMATION | filters.Document.ALL,
        handle_media
    ))
    log.info("CensorMe Media Composer is running")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
