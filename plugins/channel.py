import logging
from pyrogram import Client, filters
from info import CHANNELS, ADMINS
from database.ia_filterdb import save_file, unpack_new_file_id, is_allowed_media
from database.users_chats_db import db
from utils import temp, get_active_db_channels
from plugins.autopost import queue_autopost_file

logger = logging.getLogger(__name__)
media_filter = filters.document | filters.video | filters.audio


async def _is_monitored_db_channel(_, __, message):
    if not message.chat:
        return False
    active_channels = await get_active_db_channels()
    return message.chat.id in active_channels


monitored_db_channel = filters.create(_is_monitored_db_channel)


def _parse_channel_id(raw_val: str):
    val = raw_val.strip()
    if val.lstrip("-").isdigit():
        num = int(val)
        if num > 0:
            num = int(f"-100{num}")
        return num
    return None


@Client.on_message(filters.command("adddbch") & filters.user(ADMINS))
async def add_db_channel_cmd(bot, message):
    """Add a DB channel dynamically without restarting the bot."""
    target_id = None
    if len(message.command) > 1:
        target_id = _parse_channel_id(message.command[1])
        if target_id is None:
            try:
                chat = await bot.get_chat(message.command[1].strip())
                target_id = chat.id
            except Exception:
                target_id = None
    elif message.reply_to_message:
        fwd_chat = getattr(message.reply_to_message, "forward_from_chat", None)
        if fwd_chat:
            target_id = fwd_chat.id

    if target_id is None:
        return await message.reply(
            "<b>Usage:</b>\n"
            "• <code>/adddbch -1001234567890</code>\n"
            "• <code>/adddbch @channelusername</code>\n"
            "• Ya channel ke kisi forwarded message par reply karke <code>/adddbch</code> bhejein."
        )

    try:
        chat = await bot.get_chat(target_id)
        title = chat.title or str(target_id)
    except Exception as e:
        return await message.reply(
            f"❌ Channel access nahi ho pa raha (<code>{target_id}</code>).\n"
            f"Ensure karein ki bot us channel mein <b>Admin</b> hai.\n"
            f"<code>{e}</code>"
        )

    current_list = list(await get_active_db_channels())
    if target_id in current_list:
        return await message.reply(f"ℹ️ <b>{title}</b> (<code>{target_id}</code>) pehle se active DB channels mein hai.")

    current_list.append(target_id)
    updated_list = await db.set_db_channels(current_list)
    temp.DB_CHANNELS = updated_list
    await message.reply(
        f"✅ <b>DB Channel Added (Live, No Restart Needed)</b>\n"
        f"• <b>Channel:</b> {title}\n"
        f"• <b>ID:</b> <code>{target_id}</code>\n"
        f"• <b>Total Active DB Channels:</b> <code>{len(updated_list)}</code>"
    )


@Client.on_message(filters.command("remdbch") & filters.user(ADMINS))
async def remove_db_channel_cmd(bot, message):
    """Remove a DB channel dynamically without restarting the bot."""
    target_id = None
    if len(message.command) > 1:
        target_id = _parse_channel_id(message.command[1])
        if target_id is None:
            try:
                chat = await bot.get_chat(message.command[1].strip())
                target_id = chat.id
            except Exception:
                target_id = None
    elif message.reply_to_message:
        fwd_chat = getattr(message.reply_to_message, "forward_from_chat", None)
        if fwd_chat:
            target_id = fwd_chat.id

    if target_id is None:
        return await message.reply(
            "<b>Usage:</b>\n"
            "• <code>/remdbch -1001234567890</code>\n"
            "• Ya channel ke kisi forwarded message par reply karke <code>/remdbch</code> bhejein."
        )

    current_list = list(await get_active_db_channels())
    if target_id not in current_list:
        return await message.reply(f"⚠️ Channel <code>{target_id}</code> active DB channels list mein nahi mila.")

    current_list.remove(target_id)
    updated_list = await db.set_db_channels(current_list)
    temp.DB_CHANNELS = updated_list
    await message.reply(
        f"🗑 <b>DB Channel Removed (Live, No Restart Needed)</b>\n"
        f"• <b>Removed ID:</b> <code>{target_id}</code>\n"
        f"• <b>Remaining Active DB Channels:</b> <code>{len(updated_list)}</code>"
    )


@Client.on_message(filters.command("dbchannels") & filters.user(ADMINS))
async def list_db_channels_cmd(bot, message):
    """Show currently active DB channels."""
    active_list = await get_active_db_channels()
    if not active_list:
        return await message.reply("📭 Koi active DB channel configured nahi hai. Add karne ke liye <code>/adddbch &lt;id&gt;</code> use karein.")

    lines = ["<b>📂 Active DB Channels:</b>\n"]
    for ch_id in active_list:
        try:
            chat = await bot.get_chat(ch_id)
            title = chat.title or "Channel"
            lines.append(f"• <b>{title}</b> — <code>{ch_id}</code>")
        except Exception:
            lines.append(f"• <code>{ch_id}</code>")

    lines.append(f"\n<b>Default Env/Info CHANNELS:</b> <code>{CHANNELS}</code>")
    await message.reply("\n".join(lines))


@Client.on_message(filters.command("autoindex") & filters.user(ADMINS))
async def toggle_autoindex(bot, message):
    """Toggle or set auto-indexing for DB channels."""
    if len(message.command) > 1:
        arg = message.command[1].strip().lower()
        if arg in ("on", "enable", "true", "1"):
            new_state = True
        elif arg in ("off", "disable", "false", "0"):
            new_state = False
        elif arg == "status":
            active_list = await get_active_db_channels()
            state_str = "✅ ON" if temp.AUTO_INDEX else "❌ OFF"
            channels_str = ", ".join(f"<code>{c}</code>" for c in active_list) if active_list else "None"
            return await message.reply(
                f"<b>Auto-Index Status:</b> {state_str}\n"
                f"<b>Monitored DB Channels:</b> {channels_str}"
            )
        else:
            return await message.reply(
                "<b>Usage:</b>\n"
                "• <code>/autoindex</code> — Toggle ON/OFF\n"
                "• <code>/autoindex on</code> — Enable auto-indexing\n"
                "• <code>/autoindex off</code> — Disable auto-indexing\n"
                "• <code>/autoindex status</code> — Check current status"
            )
    else:
        new_state = not temp.AUTO_INDEX

    temp.AUTO_INDEX = new_state
    await db.set_bot_setting("auto_index", new_state)

    state_str = "✅ <b>ENABLED (ON)</b>" if new_state else "❌ <b>DISABLED (OFF)</b>"
    await message.reply(
        f"Auto-Indexing ab {state_str} hai.\n"
        f"DB Channels mein aane wali nayi files {'ab automatically index hongi.' if new_state else 'ab auto-index nahi hongi.'}"
    )


@Client.on_message(monitored_db_channel & media_filter)
async def media(bot, message):
    """Auto-index new media files posted/forwarded in active DB channels."""
    if not temp.AUTO_INDEX:
        return

    for file_type in ("document", "video", "audio"):
        media_obj = getattr(message, file_type, None)
        if media_obj is not None:
            break
    else:
        return

    if not is_allowed_media(media_obj):
        logger.info(f"[AUTO-INDEX] Skipped disallowed file: {getattr(media_obj, 'file_name', 'NO_NAME')}")
        return

    media_obj.file_type = file_type
    media_obj.caption = message.caption
    saved, status = await save_file(media_obj)
    if saved:
        raw_name = getattr(media_obj, 'file_name', None) or ''
        file_id, _ = unpack_new_file_id(media_obj.file_id)
        logger.info(f"[AUTO-INDEX] Saved: {raw_name or 'Unknown'}")
        if raw_name:
            # AutoPost extracts technical details from the actual media streams via FFprobe.
            # Telegram captions are intentionally not used as metadata sources.
            await queue_autopost_file(bot, raw_name, file_id=file_id, source_message=message)
