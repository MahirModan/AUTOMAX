import os
import logging
import random
import asyncio
from Script import script
from pyrogram import Client, filters, enums
from pyrogram.errors import FloodWait
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from database.ia_filterdb import Media, get_file_details, unpack_new_file_id, count_files_by_keyword, delete_files_by_keyword
from database.users_chats_db import db
from info import CHANNELS, ADMINS, AUTH_CHANNEL, LOG_CHANNEL, PICS, BATCH_FILE_CAPTION, CUSTOM_FILE_CAPTION, PROTECT_CONTENT, PROTECT_DM_FILES, SELF_DELETE, SELF_DELETE_SECONDS, SELF_DELETE_NOTICE
from utils import get_settings, get_size, is_subscribed, save_group_settings, temp
from database.connections_mdb import active_connection
from plugins.fsub import ForceSub
import re
import json
import base64

logger = logging.getLogger(__name__)

BATCH_FILES = {}


@Client.on_message(filters.command("start") & filters.incoming)
async def start(client, message):
    if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        buttons = [
            [
                InlineKeyboardButton('ᴜᴘᴅᴀᴛᴇs', url='https://t.me/CinemaRoom')
            ],
            [
                InlineKeyboardButton('ʜᴇʟᴘ', url=f"https://t.me/{temp.U_NAME}?start=help"),
            ]
        ]
        reply_markup = InlineKeyboardMarkup(buttons)
        await message.reply(
            script.START_TXT.format(message.from_user.mention if message.from_user else message.chat.title, temp.U_NAME, temp.B_NAME),
            reply_markup=reply_markup
        )
        await asyncio.sleep(2)
        if not await db.get_chat(message.chat.id):
            total = await client.get_chat_members_count(message.chat.id)
            if LOG_CHANNEL:
                await client.send_message(LOG_CHANNEL, script.LOG_TEXT_G.format(message.chat.title, message.chat.id, total, "Unknown"))
            await db.add_chat(message.chat.id, message.chat.title)
        return

    if not await db.is_user_exist(message.from_user.id):
        await db.add_user(message.from_user.id, message.from_user.first_name)
        if LOG_CHANNEL:
            await client.send_message(LOG_CHANNEL, script.LOG_TEXT_P.format(message.from_user.id, message.from_user.mention))

    if len(message.command) != 2:
        buttons = [[
            InlineKeyboardButton("𑁍 ᴍᴏᴠɪᴇꜱ ᴀɴᴅ ꜱᴇʀɪᴇꜱ ꜱᴇᴀʀᴄʜ ɢʀᴏᴜᴘ 𑁍", url='https://t.me/CinemaChatRoom')
        ], [
            InlineKeyboardButton('ᴄɪɴᴇᴍᴀʀᴏᴏᴍ', url='https://t.me/CinemaRoom'),
            InlineKeyboardButton('ᴀɴɪᴍᴇᴛᴏᴏɴ', url='https://t.me/AnimeToon_Hindi')
        ], [
            InlineKeyboardButton('× ᴀᴅᴜʟᴛ ᴢᴏɴᴇ ꜱᴛᴏʀᴇʜᴏᴜꜱᴇ ×', url='https://t.me/xStoreHouse')
        ], [
            InlineKeyboardButton('ᴅᴏɴᴀᴛᴇ', callback_data='help'),
            InlineKeyboardButton('ᴀʙᴏᴜᴛ', callback_data='about')
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        await message.reply_photo(
            photo=random.choice(PICS),
            caption=script.START_TXT.format(message.from_user.mention, temp.U_NAME, temp.B_NAME),
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )
        return

    if len(message.command) == 2 and message.command[1] in ["subscribe", "error", "okay", "help", "start", "hehe"]:
        if message.command[1] == "subscribe":
            await ForceSub(client, message)
            return

        buttons = [[
            InlineKeyboardButton("𑁍 ᴍᴏᴠɪᴇꜱ ᴀɴᴅ ꜱᴇʀɪᴇꜱ ꜱᴇᴀʀᴄʜ ɢʀᴏᴜᴘ 𑁍", url='https://t.me/CinemaChatRoom')
        ], [
            InlineKeyboardButton('ᴄɪɴᴇᴍᴀʀᴏᴏᴍ', url='https://t.me/CinemaRoom'),
            InlineKeyboardButton('ᴀɴɪᴍᴇᴛᴏᴏɴ', url='https://t.me/AnimeToon_Hindi')
        ], [
            InlineKeyboardButton('× ᴀᴅᴜʟᴛ ᴢᴏɴᴇ ꜱᴛᴏʀᴇʜᴏᴜꜱᴇ ×', url='https://t.me/xStoreHouse')
        ], [
            InlineKeyboardButton('ᴅᴏɴᴀᴛᴇ', callback_data='help'),
            InlineKeyboardButton('ᴀʙᴏᴜᴛ', callback_data='about')
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        await message.reply_photo(
            photo=random.choice(PICS),
            caption=script.START_TXT.format(message.from_user.mention, temp.U_NAME, temp.B_NAME),
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )
        return

    kk, file_id = message.command[1].split("_", 1) if "_" in message.command[1] else (False, False)
    pre = ('checksubp' if kk == 'filep' else 'checksub') if kk else False

    status = await ForceSub(client, message, file_id=file_id, mode=pre)
    if not status:
        return

    data = message.command[1]
    if not file_id:
        file_id = data

    if data.split("-", 1)[0] == "BATCH":
        sts = await message.reply("Please wait")
        file_id = data.split("-", 1)[1]
        msgs = BATCH_FILES.get(file_id)
        if not msgs:
            file = await client.download_media(file_id)
            try:
                with open(file) as file_data:
                    msgs = json.loads(file_data.read())
            except Exception:
                await sts.edit("FAILED")
                if LOG_CHANNEL:
                    await client.send_message(LOG_CHANNEL, "UNABLE TO OPEN FILE.")
                return
            finally:
                if file and os.path.exists(file):
                    os.remove(file)
            BATCH_FILES[file_id] = msgs
        for msg in msgs:
            title = msg.get("title")
            size = get_size(int(msg.get("size", 0)))
            f_caption = msg.get("caption", "")
            if BATCH_FILE_CAPTION:
                try:
                    f_caption = BATCH_FILE_CAPTION.format(
                        file_name='' if title is None else title,
                        file_size='' if size is None else size,
                        file_caption='' if f_caption is None else f_caption
                    )
                except Exception as e:
                    logger.exception(e)
            if f_caption is None:
                f_caption = f"{title}"
            try:
                await client.send_cached_media(
                    chat_id=message.from_user.id,
                    file_id=msg.get("file_id"),
                    caption=f_caption,
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("⚡ Jᴏɪɴ Oᴜʀ Gʀᴏᴜᴘ ⚡", url="https://t.me/CinemaChatRoom")],
                        [InlineKeyboardButton("MEDIA INFO", callback_data=f"mediainfo#{msg.get('file_id', 'none')}")]
                    ]),
                    protect_content=msg.get('protect', False) or PROTECT_DM_FILES,
                )
            except FloodWait as e:
                await asyncio.sleep(getattr(e, "value", getattr(e, "x", 1)))
                await client.send_cached_media(
                    chat_id=message.from_user.id,
                    file_id=msg.get("file_id"),
                    caption=f_caption,
                    protect_content=msg.get('protect', False) or PROTECT_DM_FILES,
                )
            except Exception as e:
                logger.warning(e, exc_info=True)
                continue
            await asyncio.sleep(1)
        await sts.delete()
        return

    elif data.split("-", 1)[0] == "DSTORE":
        sts = await message.reply("Please wait")
        b_string = data.split("-", 1)[1]
        decoded = (base64.urlsafe_b64decode(b_string + "=" * (-len(b_string) % 4))).decode("ascii")
        try:
            f_msg_id, l_msg_id, f_chat_id, protect = decoded.split("_", 3)
        except ValueError:
            f_msg_id, l_msg_id, f_chat_id = decoded.split("_", 2)
            protect = "/pbatch" if PROTECT_CONTENT else "batch"
            if PROTECT_DM_FILES:
                protect = "/pbatch"
        async for msg in client.iter_messages(int(f_chat_id), int(l_msg_id), int(f_msg_id)):
            if msg.media:
                media = getattr(msg, msg.media.value, None)
                raw_caption = msg.caption.html if msg.caption else ''
                if BATCH_FILE_CAPTION:
                    try:
                        f_caption = BATCH_FILE_CAPTION.format(
                            file_name=getattr(media, 'file_name', ''),
                            file_size=get_size(getattr(media, 'file_size', 0)),
                            file_caption=raw_caption
                        )
                    except Exception as e:
                        logger.exception(e)
                        f_caption = raw_caption
                else:
                    file_name = getattr(media, 'file_name', '')
                    f_caption = raw_caption or file_name
                try:
                    await msg.copy(message.chat.id, caption=f_caption, protect_content=(protect == "/pbatch"))
                except FloodWait as e:
                    await asyncio.sleep(getattr(e, "value", getattr(e, "x", 1)))
                    await msg.copy(message.chat.id, caption=f_caption, protect_content=(protect == "/pbatch"))
                except Exception as e:
                    logger.exception(e)
                    continue
            elif msg.empty:
                continue
            else:
                try:
                    await msg.copy(message.chat.id, protect_content=(protect == "/pbatch"))
                except FloodWait as e:
                    await asyncio.sleep(getattr(e, "value", getattr(e, "x", 1)))
                    await msg.copy(message.chat.id, protect_content=(protect == "/pbatch"))
                except Exception as e:
                    logger.exception(e)
                    continue
            await asyncio.sleep(1)
        return await sts.delete()

    elif kk == "spack":
        sts = await message.reply("Fetching all season episodes, please wait...")
        try:
            padded = file_id + "=" * (-len(file_id) % 4)
            decoded = base64.urlsafe_b64decode(padded).decode("utf-8")
            series_title, season_str, target_quality = decoded.split("|", 2)
            season_num = int(season_str)
        except Exception:
            return await sts.edit("❌ Invalid season pack link.")

        title_parts = [re.escape(p) for p in series_title.split()]
        title_regex = r'.*[\s\.\+\-_]'.join(title_parts)
        season_regex = rf'\b(?:S0?{season_num}|Season[\s\.\-_]*0?{season_num})\b'
        qual_regex = rf'\b{re.escape(target_quality)}\b'

        db_query = {
            '$and': [
                {'$or': [{'file_name': re.compile(title_regex, re.I)}, {'caption': re.compile(title_regex, re.I)}]},
                {'$or': [{'file_name': re.compile(season_regex, re.I)}, {'caption': re.compile(season_regex, re.I)}]},
                {'$or': [{'file_name': re.compile(qual_regex, re.I)}, {'caption': re.compile(qual_regex, re.I)}]},
            ]
        }
        cursor = Media.collection.find(db_query)
        matched_docs = await cursor.to_list(length=200)
        if not matched_docs:
            return await sts.edit(f"❌ No episodes found for <b>{series_title} S{season_num:02d} {target_quality}</b>.")

        def _ep_sort_key(doc):
            text = f"{doc.get('file_name', '')} {doc.get('caption', '')}"
            m = re.search(r'\bS\d{1,2}[\s\.\-_]*E(\d{1,3})\b|\b(?:E|Ep|Episode)[\s\.\-_]*(\d{1,3})\b', text, re.I)
            if m:
                return int(m.group(1) or m.group(2))
            return 9999

        matched_docs.sort(key=_ep_sort_key)
        seen_eps = set()
        for doc in matched_docs:
            ep_num = _ep_sort_key(doc)
            if ep_num != 9999:
                if ep_num in seen_eps:
                    continue
                seen_eps.add(ep_num)

            title = doc.get('file_name', '')
            size = get_size(int(doc.get('file_size', 0)))
            f_caption = doc.get('caption') or f"{title}"
            if CUSTOM_FILE_CAPTION:
                try:
                    f_caption = CUSTOM_FILE_CAPTION.format(
                        file_name='' if title is None else title,
                        file_size='' if size is None else size,
                        file_caption='' if f_caption is None else f_caption
                    )
                except Exception:
                    pass
            try:
                await client.send_cached_media(
                    chat_id=message.from_user.id,
                    file_id=doc['_id'],
                    caption=f_caption,
                    protect_content=True,
                )
                await asyncio.sleep(1)
            except FloodWait as e:
                await asyncio.sleep(getattr(e, "value", getattr(e, "x", 2)))
            except Exception as e:
                logger.warning(f"Failed sending episode {doc.get('_id')}: {e}")

        await sts.delete()
        return

    files_ = await get_file_details(file_id)
    if not files_:
        try:
            pre, file_id = ((base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))).decode("ascii")).split("_", 1)
            msg = await client.send_cached_media(
                chat_id=message.from_user.id,
                file_id=file_id,
                protect_content=(pre in ('filep', 'checksubp')) or PROTECT_DM_FILES,
            )
            file = getattr(msg, msg.media.value, None) if msg.media else None
            title = getattr(file, 'file_name', 'File')
            size = get_size(getattr(file, 'file_size', 0))
            f_caption = f"<code>{title}</code>"
            if CUSTOM_FILE_CAPTION:
                try:
                    f_caption = CUSTOM_FILE_CAPTION.format(
                        file_name='' if title is None else title,
                        file_size='' if size is None else size,
                        file_caption=''
                    )
                except Exception:
                    pass
            await msg.edit_caption(f_caption)
            return
        except Exception:
            pass
        return await message.reply('No such file exist.')

    files = files_[0]
    title = files.file_name
    size = get_size(files.file_size)
    f_caption = files.caption
    if CUSTOM_FILE_CAPTION:
        try:
            f_caption = CUSTOM_FILE_CAPTION.format(
                file_name='' if title is None else title,
                file_size='' if size is None else size,
                file_caption='' if f_caption is None else f_caption
            )
        except Exception as e:
            logger.exception(e)
    if f_caption is None:
        f_caption = f"{files.file_name}"
    await client.send_cached_media(
        chat_id=message.from_user.id,
        file_id=file_id,
        caption=f_caption,
        reply_markup=InlineKeyboardMarkup([
            [
                InlineKeyboardButton("ᴊᴏɪɴ ɢʀᴏᴜᴘ", url="https://t.me/CinemaChatRoom"),
                InlineKeyboardButton("ꜱʜᴀʀᴇ", url="https://t.me/share/url?url=https://t.me/CinemaChatRoom")
            ],
            [InlineKeyboardButton("MEDIA INFO", callback_data=f"mediainfo#{file_id}")],
            [InlineKeyboardButton("ꜱᴜᴘᴘᴏʀᴛ", url="https://t.me/CinemaRoom")]
        ]),
        protect_content=(pre in ('filep', 'checksubp')) or PROTECT_DM_FILES,
    )


@Client.on_message(filters.command('channel') & filters.user(ADMINS))
async def channel_info(bot, message):
    """Send basic information of channel"""
    if isinstance(CHANNELS, (int, str)):
        channels = [CHANNELS]
    elif isinstance(CHANNELS, list):
        channels = CHANNELS
    else:
        raise ValueError("Unexpected type of CHANNELS")

    text = '📑 **Indexed channels/groups**\n'
    for channel in channels:
        chat = await bot.get_chat(channel)
        if chat.username:
            text += '\n@' + chat.username
        else:
            text += '\n' + (chat.title or chat.first_name)

    text += f'\n\n**Total:** {len(channels)}'

    if len(text) < 4096:
        await message.reply(text)
    else:
        file = 'Indexed channels.txt'
        with open(file, 'w') as f:
            f.write(text)
        await message.reply_document(file)
        os.remove(file)


@Client.on_message(filters.command('logs') & filters.user(ADMINS))
async def log_file(bot, message):
    """Send log file"""
    try:
        await message.reply_document('TelegramBot.log')
    except Exception as e:
        await message.reply(str(e))


@Client.on_message(filters.command('delete') & filters.user(ADMINS))
async def delete(bot, message):
    """Delete file from database"""
    reply = message.reply_to_message
    if reply and reply.media:
        msg = await message.reply("Processing...⏳", quote=True)
    else:
        await message.reply('Reply to file with /delete which you want to delete', quote=True)
        return

    for file_type in ("document", "video", "audio"):
        media = getattr(reply, file_type, None)
        if media is not None:
            break
    else:
        await msg.edit('This is not supported file format')
        return

    file_id, file_ref = unpack_new_file_id(media.file_id)

    result = await Media.collection.delete_one({'_id': file_id})
    if result.deleted_count:
        await msg.edit('File is successfully deleted from database')
    else:
        file_name = re.sub(r"(_|\-|\.|\+)", " ", str(media.file_name))
        result = await Media.collection.delete_many({
            'file_name': file_name,
            'file_size': media.file_size,
            'mime_type': media.mime_type
        })
        if result.deleted_count:
            await msg.edit('File is successfully deleted from database')
        else:
            result = await Media.collection.delete_many({
                'file_name': media.file_name,
                'file_size': media.file_size,
                'mime_type': media.mime_type
            })
            if result.deleted_count:
                await msg.edit('File is successfully deleted from database')
            else:
                await msg.edit('File not found in database')


@Client.on_message(filters.command('deleteall') & filters.user(ADMINS))
async def delete_all_index(bot, message):
    await message.reply_text(
        'This will delete all indexed files.\nDo you want to continue??',
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(text="YES", callback_data="autofilter_delete")],
                [InlineKeyboardButton(text="CANCEL", callback_data="close_data")],
            ]
        ),
        quote=True,
    )


@Client.on_callback_query(filters.regex(r'^autofilter_delete'))
async def delete_all_index_confirm(bot, message):
    if message.from_user.id not in ADMINS:
        return await message.answer("Only Bot Admins can perform this action!", show_alert=True)
    await Media.collection.drop()
    await message.answer('Piracy Is Crime')
    await message.message.edit('Successfully Deleted All The Indexed Files.')


DELETE_KEYWORDS = {}


@Client.on_message(filters.command('deletefiles') & filters.user(ADMINS))
async def delete_multiple_files(bot, message):
    """Delete multiple files from database matching a keyword"""
    if len(message.command) < 2:
        return await message.reply(
            '<b>Usage:</b> <code>/deletefiles &lt;keyword&gt;</code>\n'
            '<b>Example:</b> <code>/deletefiles Money heist</code>',
            quote=True
        )

    keyword = message.text.split(" ", 1)[1].strip()
    if len(keyword) < 2:
        return await message.reply('Please provide at least 2 characters to avoid accidental mass deletion.', quote=True)
    sts = await message.reply(f"Searching database for files matching <code>{keyword}</code>...⏳", quote=True)
    matched_count = await count_files_by_keyword(keyword)
    if matched_count == 0:
        return await sts.edit(f"No files found in database matching <code>{keyword}</code>.")
    token = f"{message.from_user.id}_{message.id}"
    DELETE_KEYWORDS[token] = keyword
    await sts.edit(
        f"Found <b>{matched_count}</b> file(s) matching <code>{keyword}</code>.\n\n"
        f"Are you sure you want to permanently delete all of them?",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton(text=f"YES, DELETE ({matched_count})", callback_data=f"delmulti#{token}")],
                [InlineKeyboardButton(text="CANCEL", callback_data=f"delmulticancel#{token}")],
            ]
        )
    )


@Client.on_callback_query(filters.regex(r'^delmulti#'))
async def delete_multiple_files_confirm(bot, query):
    if query.from_user.id not in ADMINS:
        return await query.answer("Only Bot Admins can perform this action!", show_alert=True)
    token = query.data.split("#", 1)[1]
    keyword = DELETE_KEYWORDS.pop(token, None)
    if not keyword:
        return await query.message.edit("This deletion request has expired. Please run <code>/deletefiles</code> again.")
    await query.message.edit(f"Deleting files matching <code>{keyword}</code>...⏳")
    deleted_count = await delete_files_by_keyword(keyword)
    await query.answer("Deleted!")
    await query.message.edit(f"Successfully deleted <b>{deleted_count}</b> file(s) matching <code>{keyword}</code> from database.")


@Client.on_callback_query(filters.regex(r'^delmulticancel#'))
async def delete_multiple_files_cancel(bot, query):
    if query.from_user.id not in ADMINS:
        return await query.answer("Only Bot Admins can perform this action!", show_alert=True)
    token = query.data.split("#", 1)[1]
    DELETE_KEYWORDS.pop(token, None)
    await query.answer("Cancelled")
    await query.message.edit("Bulk file deletion cancelled.")


@Client.on_message(filters.command('setdelete') & filters.user(ADMINS))
async def set_delete_timer_cmd(client, message):
    """Set or toggle auto-delete seconds live without restarting the bot."""
    cur_sec = temp.SELF_DELETE_SECONDS if temp.SELF_DELETE_SECONDS is not None else SELF_DELETE_SECONDS
    if len(message.command) < 2:
        return await message.reply(
            f"<b>Current Auto-Delete Timer:</b> <code>{cur_sec}s</code> ({cur_sec // 60}m {cur_sec % 60}s)\n"
            f"<b>Usage:</b>\n"
            f"• <code>/setdelete 300</code> — Set timer in seconds (e.g. 60, 180, 300)\n"
            f"• <code>/setdelete off</code> — Disable auto-delete (0s)"
        )
    arg = message.command[1].strip().lower()
    if arg in ("off", "disable", "0", "none"):
        new_sec = 0
    elif arg.isdigit():
        new_sec = max(10, int(arg))
    else:
        return await message.reply("❌ Please provide valid seconds (e.g. <code>/setdelete 300</code>) or <code>off</code>.")

    temp.SELF_DELETE_SECONDS = new_sec
    await db.set_bot_setting("self_delete_seconds", new_sec)
    if new_sec == 0:
        await message.reply("✅ Auto-delete timer set to <b>OFF (0s)</b>.")
    else:
        await message.reply(
            f"✅ Auto-delete timer updated to <b>{new_sec} seconds</b> ({new_sec // 60}m {new_sec % 60}s)."
        )


@Client.on_message(filters.command('settings'))
async def settings(client, message):
    userid = message.from_user.id if message.from_user else None
    if not userid or userid not in ADMINS:
        return await message.reply("❌ Only bot admins can use <code>/settings</code>.", quote=True)
    chat_type = message.chat.type

    if chat_type == enums.ChatType.PRIVATE:
        grpid = await active_connection(str(userid))
        if grpid is not None:
            grp_id = grpid
            try:
                chat = await client.get_chat(grpid)
                title = chat.title
            except Exception:
                await message.reply_text("Make sure I'm present in your group!!", quote=True)
                return
        else:
            await message.reply_text("I'm not connected to any groups!", quote=True)
            return

    elif chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        grp_id = message.chat.id
        title = message.chat.title
    else:
        return

    settings = await get_settings(grp_id)

    if settings is not None:
        sp_val = settings.get("season_pack_btn", True)
        sf_val = settings.get("smart_filter_btns", True)
        buttons = [
            [
                InlineKeyboardButton('𝐅𝐈𝐋𝐓𝐄𝐑 𝐁𝐔𝐓𝐓𝐎𝐍', callback_data=f'setgs#button#{settings["button"]}#{grp_id}'),
                InlineKeyboardButton('𝐒𝐈𝐍𝐆𝐋𝐄' if settings["button"] else '𝐃𝐎𝐔𝐁𝐋𝐄', callback_data=f'setgs#button#{settings["button"]}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐁𝐎𝐓 𝐏𝐌', callback_data=f'setgs#botpm#{settings["botpm"]}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["botpm"] else '❌ 𝐍𝐎', callback_data=f'setgs#botpm#{settings["botpm"]}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐅𝐈𝐋𝐄 𝐒𝐄𝐂𝐔𝐑𝐄', callback_data=f'setgs#file_secure#{settings["file_secure"]}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["file_secure"] else '❌ 𝐍𝐎', callback_data=f'setgs#file_secure#{settings["file_secure"]}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐈𝐌𝐃𝐁', callback_data=f'setgs#imdb#{settings["imdb"]}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["imdb"] else '❌ 𝐍𝐎', callback_data=f'setgs#imdb#{settings["imdb"]}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐒𝐏𝐄𝐋𝐋 𝐂𝐇𝐄𝐂𝐊', callback_data=f'setgs#spell_check#{settings["spell_check"]}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["spell_check"] else '❌ 𝐍𝐎', callback_data=f'setgs#spell_check#{settings["spell_check"]}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐖𝐄𝐋𝐂𝐎𝐌𝐄', callback_data=f'setgs#welcome#{settings["welcome"]}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["welcome"] else '❌ 𝐍𝐎', callback_data=f'setgs#welcome#{settings["welcome"]}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐒𝐇𝐎𝐑𝐓𝐋𝐈𝐍𝐊', callback_data=f'setgs#is_shortlink#{settings.get("is_shortlink", False)}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings.get("is_shortlink", False) else '❌ 𝐍𝐎', callback_data=f'setgs#is_shortlink#{settings.get("is_shortlink", False)}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐒𝐄𝐀𝐒𝐎𝐍 𝐏𝐀𝐂𝐊 𝐁𝐓𝐍', callback_data=f'setgs#season_pack_btn#{sp_val}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if sp_val else '❌ 𝐍𝐎', callback_data=f'setgs#season_pack_btn#{sp_val}#{grp_id}'),
            ],
            [
                InlineKeyboardButton('𝐒𝐌𝐀𝐑𝐓 𝐅𝐈𝐋𝐓𝐄𝐑 𝐁𝐓𝐍', callback_data=f'setgs#smart_filter_btns#{sf_val}#{grp_id}'),
                InlineKeyboardButton('✅ 𝐘𝐄𝐒' if sf_val else '❌ 𝐍𝐎', callback_data=f'setgs#smart_filter_btns#{sf_val}#{grp_id}'),
            ],
        ]

        reply_markup = InlineKeyboardMarkup(buttons)

        await message.reply_text(
            text=f"<b>Change Your Settings for {title} As Your Wish ⚙</b>",
            reply_markup=reply_markup,
            disable_web_page_preview=True,
            parse_mode=enums.ParseMode.HTML,
            reply_to_message_id=message.id
        )


@Client.on_message(filters.command('set_template'))
async def save_template(client, message):
    sts = await message.reply("Checking template")
    userid = message.from_user.id if message.from_user else None
    if not userid:
        return await sts.edit(f"You are anonymous admin. Use /connect {message.chat.id} in PM")
    chat_type = message.chat.type

    if chat_type == enums.ChatType.PRIVATE:
        grpid = await active_connection(str(userid))
        if grpid is not None:
            grp_id = grpid
            try:
                chat = await client.get_chat(grpid)
                title = chat.title
            except Exception:
                await sts.edit("Make sure I'm present in your group!!")
                return
        else:
            await sts.edit("I'm not connected to any groups!")
            return

    elif chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        grp_id = message.chat.id
        title = message.chat.title
    else:
        return

    st = await client.get_chat_member(grp_id, userid)
    if (
        st.status != enums.ChatMemberStatus.ADMINISTRATOR
        and st.status != enums.ChatMemberStatus.OWNER
        and userid not in ADMINS
    ):
        return

    if len(message.command) < 2:
        return await sts.edit("No Input!!")
    template = message.text.split(" ", 1)[1]
    await save_group_settings(grp_id, 'template', template)
    await sts.edit(f"Successfully changed template for {title} to\n\n{template}")
