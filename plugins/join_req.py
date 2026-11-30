#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from logging import getLogger
from pyrogram import Client, filters, enums
from pyrogram.types import ChatJoinRequest
from database.join_reqs import JoinReqs
from database.users_chats_db import db as user_db
from info import ADMINS
from utils import temp, get_active_fsub_channels

logger = getLogger(__name__)


async def _is_active_req_channel(_, __, update):
    chat = getattr(update, "chat", None)
    if not chat:
        return False
    _, req_list = await get_active_fsub_channels()
    return chat.id in req_list or str(chat.id) in [str(c) for c in req_list]


active_req_channel_filter = filters.create(_is_active_req_channel)


@Client.on_chat_join_request(active_req_channel_filter)
async def join_reqs(client, join_req: ChatJoinRequest):
    chat_id = join_req.chat.id
    jr = JoinReqs(chat_id)
    if jr.isActive():
        await jr.add_user(
            user_id=join_req.from_user.id,
            first_name=join_req.from_user.first_name,
            username=join_req.from_user.username,
            date=join_req.date,
        )


def _parse_target_chat(raw_val: str):
    val = raw_val.strip()
    if val.lstrip("-").isdigit():
        num = int(val)
        if num > 0:
            num = int(f"-100{num}")
        return num
    return val


async def _resolve_channel_from_message(bot, message):
    target = None
    if len(message.command) > 1:
        target = _parse_target_chat(message.command[1])
    elif message.reply_to_message:
        fwd_chat = getattr(message.reply_to_message, "forward_from_chat", None)
        if fwd_chat:
            target = fwd_chat.id

    if target is None:
        return None, None, "Command ke saath Channel ID, @username dein, ya channel ke kisi forwarded message par reply karein."

    try:
        chat = await bot.get_chat(target)
        return chat.id, (chat.title or str(chat.id)), None
    except Exception as e:
        return None, None, (
            f"❌ Channel access nahi ho pa raha (<code>{target}</code>).\n"
            f"Ensure karein ki bot us channel/group mein <b>Admin</b> hai (Invite Users permission ke saath).\n"
            f"<code>{e}</code>"
        )


@Client.on_message(filters.command(["fsubstatus", "fsublist", "fsub"]) & filters.user(ADMINS))
async def fsub_status_cmd(bot, message):
    auth_list, req_list = await get_active_fsub_channels()
    lines = ["<b>🛡 Active Force-Sub & Join-Request Channels:</b>\n"]

    lines.append("<b>1️⃣ Join-Request Channels (REQ_CHANNEL):</b>")
    if req_list:
        for idx, ch_id in enumerate(req_list, 1):
            try:
                c = await bot.get_chat(ch_id)
                title = c.title or str(ch_id)
            except Exception:
                title = str(ch_id)
            cnt = await JoinReqs(ch_id).get_all_users_count()
            lines.append(f"  {idx}. <b>{title}</b> — <code>{ch_id}</code> (Reqs: <code>{cnt}</code>)")
    else:
        lines.append("  • None")

    lines.append("\n<b>2️⃣ Direct Force-Sub Channels (AUTH_CHANNEL):</b>")
    if auth_list:
        for idx, ch_id in enumerate(auth_list, 1):
            try:
                c = await bot.get_chat(ch_id)
                title = c.title or str(ch_id)
            except Exception:
                title = str(ch_id)
            lines.append(f"  {idx}. <b>{title}</b> — <code>{ch_id}</code>")
    else:
        lines.append("  • None")

    lines.append(
        "\n<b>⚙️ Live Management (No Restart Needed):</b>\n"
        "• <code>/addreqch &lt;id/@user&gt;</code> — Add Join-Request channel\n"
        "• <code>/remreqch &lt;id/@user&gt;</code> — Remove Join-Request channel\n"
        "• <code>/addfsub &lt;id/@user&gt;</code> — Add Direct Force-Sub channel\n"
        "• <code>/remfsub &lt;id/@user&gt;</code> — Remove Direct Force-Sub channel\n"
        "• <code>/clearfsub</code> — Disable/clear all Force-Sub & Join-Req channels"
    )
    await message.reply("\n".join(lines), parse_mode=enums.ParseMode.HTML)


@Client.on_message(filters.command("addreqch") & filters.user(ADMINS))
async def add_req_channel_cmd(bot, message):
    chat_id, title, err = await _resolve_channel_from_message(bot, message)
    if err:
        return await message.reply(err, parse_mode=enums.ParseMode.HTML)

    auth_list, req_list = await get_active_fsub_channels()
    if chat_id in req_list:
        return await message.reply(f"ℹ️ <b>{title}</b> (<code>{chat_id}</code>) pehle se Join-Request channels mein hai.")

    auth_list = [c for c in auth_list if c != chat_id]
    req_list.append(chat_id)
    new_auth, new_req = await user_db.set_fsub_channels(auth_list, req_list)
    temp.FSUB_AUTH_CHANNELS = new_auth
    temp.FSUB_REQ_CHANNELS = new_req
    temp.FSUB_INVITE_LINKS.pop((str(chat_id), True), None)
    temp.FSUB_INVITE_LINKS.pop((str(chat_id), False), None)

    await message.reply(
        f"✅ <b>Join-Request Channel Added (Live)</b>\n"
        f"• <b>Channel:</b> {title}\n"
        f"• <b>ID:</b> <code>{chat_id}</code>\n"
        f"• <b>Total Join-Req Channels:</b> <code>{len(new_req)}</code> | <b>Direct FSub:</b> <code>{len(new_auth)}</code>",
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_message(filters.command("remreqch") & filters.user(ADMINS))
async def rem_req_channel_cmd(bot, message):
    if len(message.command) > 1 and message.command[1].lstrip("-").isdigit():
        chat_id = _parse_target_chat(message.command[1])
        title = str(chat_id)
    else:
        chat_id, title, err = await _resolve_channel_from_message(bot, message)
        if err:
            return await message.reply(err, parse_mode=enums.ParseMode.HTML)

    auth_list, req_list = await get_active_fsub_channels()
    if chat_id not in req_list:
        return await message.reply(f"⚠️ Channel <code>{chat_id}</code> active Join-Request channels mein nahi mila.")

    req_list = [c for c in req_list if c != chat_id]
    new_auth, new_req = await user_db.set_fsub_channels(auth_list, req_list)
    temp.FSUB_AUTH_CHANNELS = new_auth
    temp.FSUB_REQ_CHANNELS = new_req
    temp.FSUB_INVITE_LINKS.pop((str(chat_id), True), None)

    await message.reply(
        f"🗑 <b>Join-Request Channel Removed (Live)</b>\n"
        f"• <b>Removed:</b> {title} (<code>{chat_id}</code>)\n"
        f"• <b>Remaining Join-Req Channels:</b> <code>{len(new_req)}</code>",
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_message(filters.command("addfsub") & filters.user(ADMINS))
async def add_auth_channel_cmd(bot, message):
    chat_id, title, err = await _resolve_channel_from_message(bot, message)
    if err:
        return await message.reply(err, parse_mode=enums.ParseMode.HTML)

    auth_list, req_list = await get_active_fsub_channels()
    if chat_id in auth_list:
        return await message.reply(f"ℹ️ <b>{title}</b> (<code>{chat_id}</code>) pehle se Direct Force-Sub channels mein hai.")

    req_list = [c for c in req_list if c != chat_id]
    auth_list.append(chat_id)
    new_auth, new_req = await user_db.set_fsub_channels(auth_list, req_list)
    temp.FSUB_AUTH_CHANNELS = new_auth
    temp.FSUB_REQ_CHANNELS = new_req
    temp.FSUB_INVITE_LINKS.pop((str(chat_id), False), None)
    temp.FSUB_INVITE_LINKS.pop((str(chat_id), True), None)

    await message.reply(
        f"✅ <b>Direct Force-Sub Channel Added (Live)</b>\n"
        f"• <b>Channel:</b> {title}\n"
        f"• <b>ID:</b> <code>{chat_id}</code>\n"
        f"• <b>Total Direct FSub Channels:</b> <code>{len(new_auth)}</code> | <b>Join-Req:</b> <code>{len(new_req)}</code>",
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_message(filters.command("remfsub") & filters.user(ADMINS))
async def rem_auth_channel_cmd(bot, message):
    if len(message.command) > 1 and message.command[1].lstrip("-").isdigit():
        chat_id = _parse_target_chat(message.command[1])
        title = str(chat_id)
    else:
        chat_id, title, err = await _resolve_channel_from_message(bot, message)
        if err:
            return await message.reply(err, parse_mode=enums.ParseMode.HTML)

    auth_list, req_list = await get_active_fsub_channels()
    if chat_id not in auth_list:
        return await message.reply(f"⚠️ Channel <code>{chat_id}</code> active Direct Force-Sub channels mein nahi mila.")

    auth_list = [c for c in auth_list if c != chat_id]
    new_auth, new_req = await user_db.set_fsub_channels(auth_list, req_list)
    temp.FSUB_AUTH_CHANNELS = new_auth
    temp.FSUB_REQ_CHANNELS = new_req
    temp.FSUB_INVITE_LINKS.pop((str(chat_id), False), None)

    await message.reply(
        f"🗑 <b>Direct Force-Sub Channel Removed (Live)</b>\n"
        f"• <b>Removed:</b> {title} (<code>{chat_id}</code>)\n"
        f"• <b>Remaining Direct FSub Channels:</b> <code>{len(new_auth)}</code>",
        parse_mode=enums.ParseMode.HTML,
    )


@Client.on_message(filters.command("clearfsub") & filters.user(ADMINS))
async def clear_all_fsub_cmd(bot, message):
    new_auth, new_req = await user_db.set_fsub_channels([], [])
    temp.FSUB_AUTH_CHANNELS = new_auth
    temp.FSUB_REQ_CHANNELS = new_req
    temp.FSUB_INVITE_LINKS.clear()
    await message.reply("🧹 Sabhi Force-Sub aur Join-Request channels clear/disable kar diye gaye hain (Live).")


@Client.on_message(filters.command("totalrequests") & filters.private & filters.user(ADMINS))
async def total_requests(client, message):
    _, req_list = await get_active_fsub_channels()
    if not req_list:
        return await message.reply_text("No active Join-Request channels configured.")
    lines = ["<b>📊 Total Join Requests:</b>\n"]
    grand_total = 0
    for ch_id in req_list:
        cnt = await JoinReqs(ch_id).get_all_users_count()
        grand_total += cnt
        lines.append(f"• <code>{ch_id}</code>: <b>{cnt}</b>")
    lines.append(f"\n<b>Grand Total:</b> <code>{grand_total}</code>")
    await message.reply_text("\n".join(lines), parse_mode=enums.ParseMode.HTML)


@Client.on_message(filters.command("purgerequests") & filters.private & filters.user(ADMINS))
async def purge_requests(client, message):
    _, req_list = await get_active_fsub_channels()
    for ch_id in req_list:
        await JoinReqs(ch_id).delete_all_users()
    await message.reply_text("Purged All Requests across all active Join-Request channels.")
