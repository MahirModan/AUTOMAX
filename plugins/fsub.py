#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import asyncio
from logging import getLogger
from pyrogram import Client, filters, enums
from pyrogram.errors import FloodWait, MessageNotModified
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, Message

from info import ADMINS, AUTH_CHANNELS, REQ_CHANNELS
from database.users_chats_db import db
from utils import temp, get_active_fsub_channels, check_single_fsub_channel

logger = getLogger(__name__)
_CHAT_TITLE_CACHE = {}


def set_global_invite(url: str):
    temp.FSUB_INVITE_LINKS["default"] = url


_DIALOGS_REFRESHED = False


async def _fetch_chat_title(bot: Client, channel_id):
    global _DIALOGS_REFRESHED
    ch_key = str(channel_id)
    cached = _CHAT_TITLE_CACHE.get(ch_key)
    if cached and not cached.startswith("Channel "):
        return cached, None

    try:
        chat = await bot.get_chat(channel_id)
        resolved_title = getattr(chat, "title", None) or getattr(chat, "first_name", None)
        if resolved_title:
            _CHAT_TITLE_CACHE[ch_key] = resolved_title
            uname = getattr(chat, "username", None)
            return resolved_title, (f"https://t.me/{uname}" if uname else None)
    except Exception as e:
        logger.warning(f"Failed fetching chat info for {channel_id}: {e}")

    # Refresh peer cache once via get_dialogs if peer isn't resolved yet (common on private/join-req channels)
    if not _DIALOGS_REFRESHED:
        try:
            _DIALOGS_REFRESHED = True
            async for _ in bot.get_dialogs(limit=50):
                pass
            chat = await bot.get_chat(channel_id)
            resolved_title = getattr(chat, "title", None) or getattr(chat, "first_name", None)
            if resolved_title:
                _CHAT_TITLE_CACHE[ch_key] = resolved_title
                uname = getattr(chat, "username", None)
                return resolved_title, (f"https://t.me/{uname}" if uname else None)
        except Exception:
            pass

    return f"Channel {channel_id}", None


async def _get_channel_title_and_link(bot: Client, channel_id, is_req: bool):
    cache_key = (str(channel_id), bool(is_req))
    title, chat_username_url = await _fetch_chat_title(bot, channel_id)
    invite_link = temp.FSUB_INVITE_LINKS.get(cache_key) or (None if is_req else chat_username_url)

    if not invite_link:
        try:
            link_obj = await bot.create_chat_invite_link(
                chat_id=channel_id,
                creates_join_request=bool(is_req),
            )
            invite_link = link_obj.invite_link
            if getattr(link_obj, "chat", None) and getattr(link_obj.chat, "title", None):
                title = link_obj.chat.title
                _CHAT_TITLE_CACHE[str(channel_id)] = title
        except FloodWait as e:
            await asyncio.sleep(getattr(e, "value", getattr(e, "x", 1)))
            link_obj = await bot.create_chat_invite_link(
                chat_id=channel_id,
                creates_join_request=bool(is_req),
            )
            invite_link = link_obj.invite_link
        except Exception as e:
            logger.error(f"Unable to create invite link for {channel_id} (is_req={is_req}): {e}")
            try:
                chat = await bot.get_chat(channel_id)
                if getattr(chat, "title", None):
                    title = chat.title
                    _CHAT_TITLE_CACHE[str(channel_id)] = title
                invite_link = getattr(chat, "invite_link", None) or (
                    f"https://t.me/{chat.username}" if getattr(chat, "username", None) else "https://t.me/CinemaRoom"
                )
            except Exception:
                invite_link = "https://t.me/CinemaRoom"

        temp.FSUB_INVITE_LINKS[cache_key] = invite_link

    return title, invite_link


async def build_fsub_status_payload(bot: Client, user_id: int, file_id=False, mode="checksub"):
    """
    Evaluate all active direct ForceSub (AUTH_CHANNELS) and Join-Request (REQ_CHANNELS) channels.
    Returns (all_joined: bool, message_text: str, reply_markup: InlineKeyboardMarkup | None).
    """
    auth_list, req_list = await get_active_fsub_channels()
    combined = []
    seen = set()
    for ch in auth_list:
        if str(ch) not in seen:
            seen.add(str(ch))
            combined.append((ch, False))
    for ch in req_list:
        if str(ch) not in seen:
            seen.add(str(ch))
            combined.append((ch, True))

    if not combined:
        return True, "", None

    status_lines = []
    unjoined_buttons = []
    all_joined = True

    for idx, (ch_id, is_req) in enumerate(combined, start=1):
        joined = await check_single_fsub_channel(bot, user_id, ch_id, is_req=is_req)
        title, invite_link = await _get_channel_title_and_link(bot, ch_id, is_req=is_req)
        if joined:
            status_lines.append(f"<b>{idx}. {title}</b> - 𝗝𝗢𝗜𝗡𝗘𝗗 ✅")
        else:
            all_joined = False
            status_lines.append(f"<b>{idx}. {title}</b> - 𝗡𝗢𝗧 𝗝𝗢𝗜𝗡𝗘𝗗 ❌")
            btn_label = title if len(title) <= 24 else f"{title[:22]}…"
            unjoined_buttons.append(InlineKeyboardButton(btn_label, url=invite_link))

    if all_joined:
        return True, "✅ <b>𝙰𝙻𝙻 𝚁𝙴𝚀𝚄𝙸𝚁𝙴𝙳 𝙲𝙷𝙰𝙽𝙽𝙴𝙻𝚂 𝙹𝙾𝙸𝙽𝙴𝙳! 𝚂𝙴𝙽𝙳𝙸𝙽𝙶 𝚈𝙾𝚄𝚁 𝙵𝙸𝙻𝙴...</b>", None

    header = (
        "<b>» 𝑱𝑶𝑰𝑵 𝑻𝑯𝑬 𝑪𝑯𝑨𝑵𝑵𝑬𝑳𝑺 𝑩𝑬𝑳𝑶𝑾 / 𝑺𝑬𝑵𝑫 𝑱𝑶𝑰𝑵 𝑹𝑬𝑸𝑼𝑬𝑺𝑻</b>\n\n"
        "<b>» 𝑻𝑯𝑬𝑵 𝑪𝑳𝑰𝑪𝑲 𝑻𝑯𝑬 𝑻𝑹𝒀 𝑨𝑮𝑨𝑰𝑵 𝑩𝑼𝑻𝑻𝑶𝑵.</b>\n\n"
    )
    text = header + "\n".join(status_lines)

    rows = []
    for i in range(0, len(unjoined_buttons), 2):
        rows.append(unjoined_buttons[i:i + 2])

    if file_id is not False and file_id is not None:
        rows.append([InlineKeyboardButton("𝚃𝚁𝚈 𝙰𝙶𝙰𝙸𝙽", callback_data=f"{mode}#{file_id}")])
    else:
        rows.append([InlineKeyboardButton("𝚃𝚁𝚈 𝙰𝙶𝙰𝙸𝙽", callback_data="checksub_plain#none")])

    return False, text, InlineKeyboardMarkup(rows)


async def ForceSub(bot: Client, update: Message, file_id: str = False, mode="checksub"):
    if update.from_user and update.from_user.id in ADMINS:
        return True

    auth_list, req_list = await get_active_fsub_channels()
    if not auth_list and not req_list:
        return True

    is_cb = False
    if not hasattr(update, "chat"):
        update.message.from_user = update.from_user
        update = update.message
        is_cb = True

    user_id = update.from_user.id
    all_joined, text, markup = await build_fsub_status_payload(bot, user_id, file_id=file_id, mode=mode)
    if all_joined:
        return True

    if not is_cb:
        await update.reply(
            text=text,
            quote=True,
            reply_markup=markup,
            parse_mode=enums.ParseMode.HTML,
            disable_web_page_preview=True,
        )
    return False


@Client.on_callback_query(filters.regex(r"^checksub_plain#"))
async def checksub_plain_cb(bot: Client, query):
    all_joined, text, markup = await build_fsub_status_payload(
        bot, query.from_user.id, file_id=False, mode="checksub"
    )
    if all_joined:
        await query.answer("✅ 𝙰𝙻𝙻 𝙲𝙷𝙰𝙽𝙽𝙴𝙻𝚂 𝙹𝙾𝙸𝙽𝙴𝙳!", show_alert=False)
        try:
            await query.message.edit_text(
                "✅ <b>𝚃𝙷𝙰𝙽𝙺 𝚈𝙾𝚄! 𝚈𝙾𝚄 𝙷𝙰𝚅𝙴 𝙹𝙾𝙸𝙽𝙴𝙳 𝙰𝙻𝙻 𝚁𝙴𝚀𝚄𝙸𝚁𝙴𝙳 𝙲𝙷𝙰𝙽𝙽𝙴𝙻𝚂.</b>\n",
                parse_mode=enums.ParseMode.HTML,
            )
        except MessageNotModified:
            pass
        return

    await query.answer("⚠️ 𝙿𝙻𝙴𝙰𝚂𝙴 𝙹𝙾𝙸𝙽 𝙰𝙻𝙻 𝙻𝙸𝚂𝚃𝙴𝙳 𝙲𝙷𝙰𝙽𝙽𝙴𝙻𝚂!", show_alert=True)
    try:
        await query.message.edit_text(
            text=text,
            reply_markup=markup,
            parse_mode=enums.ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        pass
