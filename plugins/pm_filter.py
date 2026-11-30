import asyncio
import re
import ast
import math
from pyrogram.errors.exceptions.bad_request_400 import MediaEmpty, PhotoInvalidDimensions, WebpageMediaEmpty
from Script import script
from database.connections_mdb import active_connection, all_connections, delete_connection, if_active, make_active, make_inactive
from info import *
from plugins.fsub import ForceSub
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from pyrogram import Client, filters, enums
from pyrogram.errors import UserIsBlocked, MessageNotModified, PeerIdInvalid
from utils import get_size, is_subscribed, get_poster, temp, get_settings, save_group_settings, search_gagala, get_shortlink, get_active_fsub_channels
from plugins.fsub import build_fsub_status_payload
from database.users_chats_db import db
from database.ia_filterdb import Media, get_file_details, get_search_results
from database.filters_mdb import (
    del_all,
    find_filter,
    get_filters,
)
import logging

logger = logging.getLogger(__name__)
logger.setLevel(logging.ERROR)

BUTTONS = {}
SPELL_CHECK = {}
FILTER_MODE = {}


@Client.on_message(filters.command('autofilter'))
async def fil_mod(client, message):
    if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP] and message.from_user:
        st = await client.get_chat_member(message.chat.id, message.from_user.id)
        if st.status not in (enums.ChatMemberStatus.ADMINISTRATOR, enums.ChatMemberStatus.OWNER) and message.from_user.id not in ADMINS:
            return
    mode_on = ["yes", "on", "true"]
    mode_of = ["no", "off", "false"]

    try:
        args = message.text.split(None, 1)[1].lower().strip()
    except Exception:
        return await message.reply("**𝙸𝙽𝙲𝙾𝙼𝙿𝙻𝙴𝚃𝙴 𝙲𝙾𝙼𝙼𝙰𝙽𝙳...**\nUSE :- `/autofilter on` 𝙾𝚁 `/autofilter off`")

    m = await message.reply("**𝚂𝙴𝚃𝚃𝙸𝙽𝙶.../**")

    if args in mode_on:
        FILTER_MODE[str(message.chat.id)] = "True"
        await m.edit("**𝙰𝚄𝚃𝙾𝙵𝙸𝙻𝚃𝙴𝚁 𝙴𝙽𝙰𝙱𝙻𝙴𝙳**")
    elif args in mode_of:
        FILTER_MODE[str(message.chat.id)] = "False"
        await m.edit("**𝙰𝚄𝚃𝙾𝙵𝙸𝙻𝚃𝙴𝚁 𝙳𝙸𝚂𝙰𝙱𝙻𝙴𝙳**")
    else:
        await m.edit("USE :- `/autofilter on` 𝙾𝚁 `/autofilter off`")


@Client.on_message((filters.group | filters.private) & filters.text & filters.incoming)
async def give_filter(client, message):
    k = await manual_filters(client, message)
    if k == False:
        if FILTER_MODE.get(str(message.chat.id), "True") != "False":
            await auto_filter(client, message)



FILTER_POOL = {}

_SMART_QUAL_RE = re.compile(r'\b(2160p|4k|1080p|720p|480p|360p)\b', re.IGNORECASE)
_SMART_SEASON_RE = re.compile(r'\b(?:S(\d{1,2})|Season[\s\.\-_]*(\d{1,2}))\b', re.IGNORECASE)
_SMART_LANG_MAP = [
    (r'\bhindi\b|\bhin\b', 'Hindi'),
    (r'\benglish\b|\beng\b', 'English'),
    (r'\bkorean\b|\bkor\b', 'Korean'),
    (r'\btamil\b|\btam\b', 'Tamil'),
    (r'\btelugu\b|\btel\b', 'Telugu'),
    (r'\bmalayalam\b|\bmal\b', 'Malayalam'),
    (r'\bkannada\b|\bkan\b', 'Kannada'),
]
_PACK_FILE_RE = re.compile(
    r'(?:\b(?:complete|full[\s\._\-]*season|season[\s\._\-]*pack|batch|zip|pack|all[\s\._\-]*ep(?:isode)?s?)\b(?!.*\bS\d{1,2}E\d{1,3}\b))|(?:\bS\d{1,2}[\s\._\-]*E\d{1,3}[\s\._\-]*(?:to|-)[\s\._\-]*E?\d{1,3}\b)',
    re.IGNORECASE,
)


def _extract_file_tags(file_obj) -> set:
    text = f"{getattr(file_obj, 'file_name', '') or ''} {getattr(file_obj, 'caption', '') or ''}"
    tags = set()
    for m in _SMART_QUAL_RE.finditer(text):
        q = m.group(1).upper()
        tags.add('4K' if q in ('2160P', '4K') else q)
    for m in _SMART_SEASON_RE.finditer(text):
        s_num = int(m.group(1) or m.group(2))
        tags.add(f"S{s_num:02d}")
    for pat, label in _SMART_LANG_MAP:
        if re.search(pat, text, flags=re.IGNORECASE):
            tags.add(label)
    return tags


def _filter_files_by_tag(files, tag: str):
    if not tag or tag.upper() == 'ALL':
        return list(files)
    t_norm = tag.strip().lower()
    matched = []
    for f in files:
        tags = {t.lower() for t in _extract_file_tags(f)}
        if t_norm in tags:
            matched.append(f)
    return matched or list(files)


def _build_smart_filter_rows(files, req: int, key: str, offset: int, active_tag: str = 'ALL') -> list:
    tag_counts = {}
    for f in files:
        for t in _extract_file_tags(f):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    if len(tag_counts) < 2:
        return []

    ordered_tags = sorted(tag_counts.keys())[:6]
    row = []
    for t in ordered_tags:
        label = f"• {t}" if t.lower() == active_tag.lower() else t
        row.append(InlineKeyboardButton(label, callback_data=f"sflt#{req}#{key}#{offset}#{t}"))
        if len(row) == 3:
            break
    if active_tag.upper() != 'ALL':
        row.append(InlineKeyboardButton("All", callback_data=f"sflt#{req}#{key}#{offset}#ALL"))
    return [row] if row else []


def _find_season_pack_file(files):
    if not files:
        return None
    for f in files:
        text = f"{getattr(f, 'file_name', '') or ''} {getattr(f, 'caption', '') or ''}"
        if _PACK_FILE_RE.search(text):
            return f
    # Fallback: if multiple episodes of the same season exist (e.g., S01E01..S01E12) without a dedicated zip/batch file,
    # generate a season pack button using the first matching season file so the toggle always works when enabled.
    season_files = []
    for f in files:
        text = f"{getattr(f, 'file_name', '') or ''} {getattr(f, 'caption', '') or ''}"
        if _SMART_SEASON_RE.search(text):
            season_files.append(f)
    if len(season_files) >= 2:
        return season_files[0]
    return None


def _make_search_file_button(text: str, file_id: str, pre: str = "files") -> InlineKeyboardButton:
    if BUTTON_LINKS_VISIBLE:
        return InlineKeyboardButton(
            text=text,
            url=f"https://telegram.dog/{temp.U_NAME}?start={pre}_{file_id}"
        )
    return InlineKeyboardButton(
        text=text,
        callback_data=f"cbfile#{pre}#{file_id}"
    )


def build_file_buttons(files, single_button: bool, pre: str = "files"):
    if single_button:
        return [
            [
                _make_search_file_button(
                    f"[{get_size(file.file_size)}] {file.file_name}",
                    file.file_id,
                    pre=pre,
                )
            ]
            for file in files
        ]
    btn = []
    for i in range(0, len(files), 2):
        row = [
            _make_search_file_button(
                f"[{get_size(files[i].file_size)}] {files[i].file_name}",
                files[i].file_id,
                pre=pre,
            )
        ]
        if i + 1 < len(files):
            row.append(
                _make_search_file_button(
                    f"[{get_size(files[i + 1].file_size)}] {files[i + 1].file_name}",
                    files[i + 1].file_id,
                    pre=pre,
                )
            )
        btn.append(row)
    return btn


@Client.on_callback_query(filters.regex(r"^next"))
async def next_page(bot, query):
    ident, req, key, offset = query.data.split("_")
    if int(req) not in [query.from_user.id, 0]:
        return await query.answer("UNKNOWN ERROR", show_alert=True)
    try:
        offset = int(offset)
    except Exception:
        offset = 0
    search = BUTTONS.get(key)
    if not search:
        await query.answer("You are using one of my old messages, please send the request again.", show_alert=True)
        return

    files, n_offset, total = await get_search_results(search, offset=offset, filter=True)
    try:
        n_offset = int(n_offset)
    except Exception:
        n_offset = 0

    if not files:
        return
    settings = await get_settings(query.message.chat.id)
    pre = 'filep' if settings.get('file_secure') else 'files'
    btn = build_file_buttons(files, settings['button'], pre=pre)

    btn.insert(0, [
        InlineKeyboardButton(text="ʜᴏᴡ ᴛᴏ ᴅᴏᴡɴʟᴏᴀᴅ", url='https://t.me/Learn_How_To_Use_Bot/5')
    ])

    if 0 < offset <= 10:
        off_set = 0
    elif offset == 0:
        off_set = None
    else:
        off_set = offset - 10
    if n_offset == 0:
        btn.append([
            InlineKeyboardButton("𝙱𝙰𝙲𝙺", callback_data=f"next_{req}_{key}_{off_set}"),
            InlineKeyboardButton(f"⎙ 𝙿𝙰𝙶𝙴𝚂 {math.ceil(int(offset) / 10) + 1} / {math.ceil(total / 10)}", callback_data="pages")
        ])
    elif off_set is None:
        btn.append([
            InlineKeyboardButton(f"⎙ {math.ceil(int(offset) / 10) + 1} / {math.ceil(total / 10)}", callback_data="pages"),
            InlineKeyboardButton("𝙽𝙴𝚇𝚃", callback_data=f"next_{req}_{key}_{n_offset}")
        ])
    else:
        btn.append([
            InlineKeyboardButton("𝙱𝙰𝙲𝙺", callback_data=f"next_{req}_{key}_{off_set}"),
            InlineKeyboardButton(f"⎙ {math.ceil(int(offset) / 10) + 1} / {math.ceil(total / 10)}", callback_data="pages"),
            InlineKeyboardButton("𝙽𝙴𝚇𝚃", callback_data=f"next_{req}_{key}_{n_offset}")
        ])
    try:
        await query.edit_message_reply_markup(
            reply_markup=InlineKeyboardMarkup(btn)
        )
    except MessageNotModified:
        pass
    await query.answer()



@Client.on_callback_query(filters.regex(r"^sflt#"))
async def smart_filter_callback(bot, query):
    try:
        _, req, key, offset_s, tag = query.data.split("#", 4)
        offset = int(offset_s)
    except Exception:
        return await query.answer("Invalid filter.", show_alert=True)

    if int(req) not in [query.from_user.id, 0]:
        return await query.answer("UNKNOWN ERROR", show_alert=True)

    search = BUTTONS.get(key)
    if not search:
        return await query.answer("Search expired, please search again.", show_alert=True)

    pool = FILTER_POOL.get(key)
    if not pool:
        pool, _, _ = await get_search_results(search, max_results=50, offset=0, filter=True)
        FILTER_POOL[key] = pool

    filtered_files = _filter_files_by_tag(pool, tag)
    if not filtered_files:
        return await query.answer(f"No files for {tag}", show_alert=True)

    settings = await get_settings(query.message.chat.id)
    pre = 'filep' if settings.get('file_secure') else 'files'
    page_files = filtered_files[offset:offset + 10] or filtered_files[:10]
    btn = build_file_buttons(page_files, settings['button'], pre=pre)

    if settings.get('season_pack_btn', SEASON_PACK_BTN):
        pack_f = _find_season_pack_file(pool)
        if pack_f:
            btn.append([
                _make_search_file_button(
                    f"📦 Full Season Pack [{get_size(pack_f.file_size)}]",
                    pack_f.file_id,
                    pre=pre,
                )
            ])

    btn.insert(0, [
        InlineKeyboardButton(text="ʜᴏᴡ ᴛᴏ ᴅᴏᴡɴʟᴏᴀᴅ", url='https://t.me/Learn_How_To_Use_Bot/5')
    ])

    if settings.get('smart_filter_btns', SMART_FILTER_BTNS):
        for srow in _build_smart_filter_rows(pool, int(req), key, offset, active_tag=tag):
            btn.append(srow)

    total_f = len(filtered_files)
    total_pages = max(1, math.ceil(total_f / 10))
    cur_page = (offset // 10) + 1
    nav_row = []
    if offset > 0:
        nav_row.append(InlineKeyboardButton("𝙱𝙰𝙲𝙺", callback_data=f"next_{req}_{key}_{max(0, offset - 10)}"))
    nav_row.append(InlineKeyboardButton(f"⎙ {cur_page}/{total_pages}", callback_data="pages"))
    if offset + 10 < total_f:
        nav_row.append(InlineKeyboardButton("𝙽𝙴𝚇𝚃", callback_data=f"next_{req}_{key}_{offset + 10}"))
    btn.append(nav_row)

    try:
        await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(btn))
    except MessageNotModified:
        pass
    await query.answer(f"Filter: {tag}")


@Client.on_callback_query(filters.regex(r"^spolling"))
async def advantage_spoll_choker(bot, query):
    _, user, movie_ = query.data.split('#')
    if int(user) != 0 and query.from_user.id != int(user):
        return await query.answer("😁 𝗛𝗲𝘆,𝗣𝗹𝗲𝗮𝘀𝗲 𝗦𝗲𝗮𝗿𝗰𝗵 𝗬𝗼𝘂𝗿𝘀𝗲𝗹𝗳.", show_alert=True)
    if movie_ == "close_spellcheck":
        SPELL_CHECK.pop(query.message.id, None)
        return await query.message.delete()
    movies = SPELL_CHECK.get(query.message.id)
    if not movies and query.message.reply_to_message:
        movies = SPELL_CHECK.get(query.message.reply_to_message.id)
    if not movies:
        return await query.answer("𝐋𝐢𝐧𝐤 𝐄𝐱𝐩𝐢𝐫𝐞𝐝 𝐊𝐢𝐧𝐝𝐥𝐲 𝐏𝐥𝐞𝐚𝐬𝐞 𝐒𝐞𝐚𝐫𝐜𝐡 𝐀𝐠𝐚𝐢𝐧 🙂.", show_alert=True)
    try:
        idx = int(movie_)
        movie = movies[idx]
    except (ValueError, IndexError):
        return await query.answer("Invalid selection.", show_alert=True)

    await query.answer('𝙲𝙷𝙴𝙲𝙺𝙸𝙽𝙶 𝙵𝙸𝙻𝙴 𝙾𝙽 𝙼𝚈 𝙳𝙰𝚃𝙰𝙱𝙰𝚂𝙴...//')
    k = await manual_filters(bot, query.message, text=movie)
    if k == False:
        files, offset, total_results = await get_search_results(movie, offset=0, filter=True)
        if files:
            k_res = (movie, files, offset, total_results)
            await auto_filter(bot, query, k_res)
            try:
                await query.message.delete()
            except Exception:
                pass
        else:
            k_msg = await query.message.edit('𝚃𝙷𝙸𝚂 𝙼𝙾𝚅𝙸𝙴 𝙸𝚂 𝙽𝙾𝚃 𝚈𝙴𝚃 𝚁𝙴𝙻𝙴𝙰𝚂𝙴𝙳 𝙾𝚁 𝙰𝙳𝙳𝙴𝙳 𝚃𝙾 𝙳𝙰𝚃𝙰𝙱𝙰𝚂𝙴 💌')
            await asyncio.sleep(10)
            try:
                await k_msg.delete()
            except Exception:
                pass


@Client.on_callback_query()
async def cb_handler(client: Client, query: CallbackQuery):
    if query.data == "close_data":
        await query.message.delete()
        return
    elif query.data == "delallconfirm":
        userid = query.from_user.id
        chat_type = query.message.chat.type

        if chat_type == enums.ChatType.PRIVATE:
            grpid = await active_connection(str(userid))
            if grpid is not None:
                grp_id = grpid
                try:
                    chat = await client.get_chat(grpid)
                    title = chat.title
                except Exception:
                    await query.message.edit_text("Make sure I'm present in your group!!")
                    return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')
            else:
                await query.message.edit_text(
                    "I'm not connected to any groups!\nCheck /connections or connect to any groups"
                )
                return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')

        elif chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
            grp_id = query.message.chat.id
            title = query.message.chat.title
        else:
            return await query.answer('Piracy Is Crime')

        st = await client.get_chat_member(grp_id, userid)
        if (st.status == enums.ChatMemberStatus.OWNER) or (userid in ADMINS):
            await del_all(query.message, grp_id, title)
        else:
            await query.answer("You need to be Group Owner or an Auth User to do that!", show_alert=True)
            return

    elif query.data == "delallcancel":
        userid = query.from_user.id
        chat_type = query.message.chat.type

        if chat_type == enums.ChatType.PRIVATE:
            try:
                await query.message.reply_to_message.delete()
            except Exception:
                pass
            await query.message.delete()
            return
        elif chat_type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
            grp_id = query.message.chat.id
            st = await client.get_chat_member(grp_id, userid)
            if (st.status == enums.ChatMemberStatus.OWNER) or (userid in ADMINS):
                await query.message.delete()
                try:
                    await query.message.reply_to_message.delete()
                except Exception:
                    pass
                return
            else:
                return await query.answer("Don't Touch Others Property !!!", show_alert=True)

    elif "groupcb" in query.data:
        group_id = query.data.split(":")[1]
        act = query.data.split(":")[2]
        hr = await client.get_chat(int(group_id))
        title = hr.title

        if act == "":
            stat = "𝙲𝙾𝙽𝙽𝙴𝙲𝚃"
            cb = "connectcb"
        else:
            stat = "𝙳𝙸𝚂𝙲𝙾𝙽𝙽𝙴𝙲𝚃"
            cb = "disconnect"

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"{stat}", callback_data=f"{cb}:{group_id}"),
             InlineKeyboardButton("ᴅᴇʟᴇᴛᴇ", callback_data=f"deletecb:{group_id}")],
            [InlineKeyboardButton("ʙᴀᴄᴋ", callback_data="backcb")]
        ])

        await query.message.edit_text(
            f"𝙶𝚁𝙾𝚄𝙿 𝙽𝙰𝙼𝙴 :- **{title}**\n𝙶𝚁𝙾𝚄𝙿 𝙸𝙳 :- `{group_id}`",
            reply_markup=keyboard,
            parse_mode=enums.ParseMode.MARKDOWN
        )
        return await query.answer('Piracy Is Crime')

    elif "connectcb" in query.data:
        group_id = query.data.split(":")[1]
        hr = await client.get_chat(int(group_id))
        title = hr.title
        user_id = query.from_user.id
        mkact = await make_active(str(user_id), str(group_id))

        if mkact:
            await query.message.edit_text(
                f"𝙲𝙾𝙽𝙽𝙴𝙲𝚃𝙴𝙳 𝚃𝙾 **{title}**",
                parse_mode=enums.ParseMode.MARKDOWN
            )
        else:
            await query.message.edit_text('Some error occurred!!', parse_mode=enums.ParseMode.MARKDOWN)
        return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')

    elif "disconnect" in query.data:
        group_id = query.data.split(":")[1]
        hr = await client.get_chat(int(group_id))
        title = hr.title
        user_id = query.from_user.id
        mkinact = await make_inactive(str(user_id))

        if mkinact:
            await query.message.edit_text(
                f"𝙳𝙸𝚂𝙲𝙾𝙽𝙽𝙴𝙲𝚃 FROM **{title}**",
                parse_mode=enums.ParseMode.MARKDOWN
            )
        else:
            await query.message.edit_text("Some error occurred!!", parse_mode=enums.ParseMode.MARKDOWN)
        return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')

    elif "deletecb" in query.data:
        user_id = query.from_user.id
        group_id = query.data.split(":")[1]
        delcon = await delete_connection(str(user_id), str(group_id))

        if delcon:
            await query.message.edit_text("Successfully deleted connection")
        else:
            await query.message.edit_text("Some error occurred!!", parse_mode=enums.ParseMode.MARKDOWN)
        return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')

    elif query.data == "backcb":
        userid = query.from_user.id
        groupids = await all_connections(str(userid))
        if groupids is None:
            await query.message.edit_text(
                "There are no active connections!! Connect to some groups first.",
            )
            return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')
        buttons = []
        for groupid in groupids:
            try:
                ttl = await client.get_chat(int(groupid))
                title = ttl.title
                active = await if_active(str(userid), str(groupid))
                act = " - ACTIVE" if active else ""
                buttons.append([
                    InlineKeyboardButton(text=f"{title}{act}", callback_data=f"groupcb:{groupid}:{act}")
                ])
            except Exception:
                pass
        if buttons:
            await query.message.edit_text(
                "Your connected group details ;\n\n",
                reply_markup=InlineKeyboardMarkup(buttons)
            )
        return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')

    elif "alertmessage" in query.data:
        grp_id = query.message.chat.id
        i = query.data.split(":")[1]
        keyword = query.data.split(":")[2]
        reply_text, btn, alerts, fileid = await find_filter(grp_id, keyword)
        if alerts is not None:
            alerts = ast.literal_eval(alerts)
            alert = alerts[int(i)]
            alert = alert.replace("\\n", "\n").replace("\\t", "\t")
            return await query.answer(alert, show_alert=True)

    elif query.data.startswith("cbfile#"):
        _, pre, file_id = query.data.split("#", 2)
        return await query.answer(
            url=f"https://t.me/{temp.U_NAME}?start={pre}_{file_id}"
        )

    elif query.data.startswith("file"):
        ident, file_id = query.data.split("#")
        files_ = await get_file_details(file_id)
        if not files_:
            return await query.answer('No such file exist.')
        files = files_[0]
        title = files.file_name
        size = get_size(files.file_size)
        f_caption = files.caption
        settings = await get_settings(query.message.chat.id)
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

        try:
            _auth_l, _req_l = await get_active_fsub_channels()
            if (_auth_l or _req_l) and not await is_subscribed(client, query):
                return await query.answer(url=f"https://t.me/{temp.U_NAME}?start={ident}_{file_id}")
            elif settings['botpm']:
                return await query.answer(url=f"https://t.me/{temp.U_NAME}?start={ident}_{file_id}")
            else:
                await client.send_cached_media(
                    chat_id=query.from_user.id,
                    file_id=file_id,
                    caption=f_caption,
                    reply_markup=InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton("ᴊᴏɪɴ ɢʀᴏᴜᴘ", url="https://t.me/CinemaChatRoom"),
                            InlineKeyboardButton("ꜱʜᴀʀᴇ", url="https://t.me/share/url?url=https://t.me/CinemaChatRoom")
                        ],
                        [
                            InlineKeyboardButton("MEDIA INFO", callback_data=f"mediainfo#{file_id}"),
                            InlineKeyboardButton("30s SAMPLE", callback_data=f"sample30#{file_id}")
                        ],
                        [InlineKeyboardButton("ꜱᴜᴘᴘᴏʀᴛ", url="https://t.me/CinemaRoom")]
                    ]),
                    protect_content=(ident == "filep") or PROTECT_DM_FILES
                )
                return await query.answer('Check PM, I have sent files in pm', show_alert=True)
        except UserIsBlocked:
            return await query.answer('Unblock the bot mahn !', show_alert=True)
        except PeerIdInvalid:
            return await query.answer(url=f"https://t.me/{temp.U_NAME}?start={ident}_{file_id}")
        except Exception:
            return await query.answer(url=f"https://t.me/{temp.U_NAME}?start={ident}_{file_id}")

    elif query.data.startswith("checksub"):
        ident, file_id = query.data.split("#", 1)
        all_joined, status_text, status_markup = await build_fsub_status_payload(
            client, query.from_user.id, file_id=file_id, mode=ident
        )
        if not all_joined:
            await query.answer("⚠️ 𝙿𝙻𝙴𝙰𝚂𝙴 𝙹𝙾𝙸𝙽 𝙰𝙻𝙻 𝙻𝙸𝚂𝚃𝙴𝙳 𝙲𝙷𝙰𝙽𝙽𝙴𝙻𝚂!", show_alert=True)
            try:
                await query.message.edit_text(
                    text=status_text,
                    reply_markup=status_markup,
                    parse_mode=enums.ParseMode.HTML,
                    disable_web_page_preview=True,
                )
            except MessageNotModified:
                pass
            return

        files_ = await get_file_details(file_id)
        if not files_:
            return await query.answer('No such file exist.')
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
            f_caption = f"{title}"
        await query.answer("✅ 𝚅𝙴𝚁𝙸𝙵𝙸𝙴𝙳! 𝚂𝙴𝙽𝙳𝙸𝙽𝙶 𝙵𝙸𝙻𝙴...")
        try:
            await query.message.edit_text(
                "✅ <b>𝙰𝙻𝙻 𝙲𝙷𝙰𝙽𝙽𝙴𝙻𝚂 𝙹𝙾𝙸𝙽𝙴𝙳! 𝚂𝙴𝙽𝙳𝙸𝙽𝙶 𝚈𝙾𝚄𝚁 𝙵𝙸𝙻𝙴...</b>",
                parse_mode=enums.ParseMode.HTML,
            )
        except Exception:
            pass
        await client.send_cached_media(
            chat_id=query.from_user.id,
            file_id=file_id,
            caption=f_caption,
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("ᴊᴏɪɴ ɢʀᴏᴜᴘ", url="https://t.me/CinemaChatRoom"),
                    InlineKeyboardButton("ꜱʜᴀʀᴇ", url="https://t.me/share/url?url=https://t.me/CinemaChatRoom")
                ],
                [InlineKeyboardButton("ꜱᴜᴘᴘᴏʀᴛ", url="https://t.me/CinemaRoom")]
            ]),
            protect_content=(ident == 'checksubp') or PROTECT_DM_FILES
        )
        return

    elif query.data == "pages":
        return await query.answer()

    elif query.data == "start":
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
        await query.message.edit_text(
            text=script.START_TXT.format(query.from_user.mention, temp.U_NAME, temp.B_NAME),
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )
        return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')

    elif query.data == "help":
        buttons = [[
            InlineKeyboardButton('ᴀᴍᴀᴢᴏɴ ɢɪꜰᴛ ᴄᴀʀᴅ', callback_data='giftcard'),
            InlineKeyboardButton('ᴀɴʏ ᴜᴘɪ ᴀᴘᴘ', callback_data='upi')
        ], [
            InlineKeyboardButton('ʜᴏᴍᴇ', callback_data='start'),
            InlineKeyboardButton('ꜱᴛᴀᴛᴜꜱ', callback_data='stats')
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        await query.message.edit_text(
            text=script.DONATE_TXT.format(query.from_user.mention),
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )

    elif query.data == "about":
        buttons = [[
            InlineKeyboardButton('ʜᴏᴍᴇ', callback_data='start'),
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        await query.message.edit_text(
            text=script.ABOUT_TXT.format(temp.B_NAME),
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )

    elif query.data == "giftcard":
        buttons = [[
            InlineKeyboardButton('ʙᴀᴄᴋ', callback_data='help')
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        await query.message.edit_text(
            text=script.GIFTCARD_TXT,
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )

    elif query.data == "upi":
        buttons = [[
            InlineKeyboardButton('ʙᴀᴄᴋ', callback_data='help')
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        await query.message.edit_text(
            text=script.UPI_TXT,
            reply_markup=reply_markup,
            parse_mode=enums.ParseMode.HTML
        )

    elif query.data in ("stats", "rfrsh"):
        if query.data == "rfrsh":
            await query.answer("Fetching MongoDb DataBase")
        buttons = [[
            InlineKeyboardButton('ʙᴀᴄᴋ', callback_data='help'),
            InlineKeyboardButton('ʀᴇꜰʀᴇꜱʜ', callback_data='rfrsh')
        ]]
        reply_markup = InlineKeyboardMarkup(buttons)
        total = await Media.count_documents()
        users = await db.total_users_count()
        chats = await db.total_chat_count()
        monsize = await db.get_db_size()
        free = 536870912 - monsize
        monsize = get_size(monsize)
        free = get_size(free)
        try:
            await query.message.edit_text(
                text=script.STATUS_TXT.format(total, users, chats, monsize, free),
                reply_markup=reply_markup,
                parse_mode=enums.ParseMode.HTML
            )
        except MessageNotModified:
            pass
        if query.data == "rfrsh":
            return

    elif query.data.startswith("setgs"):
        ident, set_type, status, grp_id = query.data.split("#")
        grpid = await active_connection(str(query.from_user.id))

        if str(grp_id) != str(grpid):
            await query.message.edit("Your Active Connection Has Been Changed. Go To /settings.")
            return await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')

        if status == "True":
            await save_group_settings(grpid, set_type, False)
        else:
            await save_group_settings(grpid, set_type, True)

        settings = await get_settings(grpid)

        if settings is not None:
            buttons = [
                [
                    InlineKeyboardButton('𝐅𝐈𝐋𝐓𝐄𝐑 𝐁𝐔𝐓𝐓𝐎𝐍', callback_data=f'setgs#button#{settings["button"]}#{str(grp_id)}'),
                    InlineKeyboardButton('𝐒𝐈𝐍𝐆𝐋𝐄' if settings["button"] else '𝐃𝐎𝐔𝐁𝐋𝐄', callback_data=f'setgs#button#{settings["button"]}#{str(grp_id)}')
                ],
                [
                    InlineKeyboardButton('𝐁𝐎𝐓 𝐏𝐌', callback_data=f'setgs#botpm#{settings["botpm"]}#{str(grp_id)}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["botpm"] else '❌ 𝐍𝐎', callback_data=f'setgs#botpm#{settings["botpm"]}#{str(grp_id)}')
                ],
                [
                    InlineKeyboardButton('𝐅𝐈𝐋𝐄 𝐒𝐄𝐂𝐔𝐑𝐄', callback_data=f'setgs#file_secure#{settings["file_secure"]}#{str(grp_id)}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["file_secure"] else '❌ 𝐍𝐎', callback_data=f'setgs#file_secure#{settings["file_secure"]}#{str(grp_id)}')
                ],
                [
                    InlineKeyboardButton('𝐈𝐌𝐃𝐁', callback_data=f'setgs#imdb#{settings["imdb"]}#{str(grp_id)}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["imdb"] else '❌ 𝐍𝐎', callback_data=f'setgs#imdb#{settings["imdb"]}#{str(grp_id)}')
                ],
                [
                    InlineKeyboardButton('𝐒𝐏𝐄𝐋𝐋 𝐂𝐇𝐄𝐂𝐊', callback_data=f'setgs#spell_check#{settings["spell_check"]}#{str(grp_id)}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["spell_check"] else '❌ 𝐍𝐎', callback_data=f'setgs#spell_check#{settings["spell_check"]}#{str(grp_id)}')
                ],
                [
                    InlineKeyboardButton('𝐖𝐄𝐋𝐂𝐎𝐌𝐄', callback_data=f'setgs#welcome#{settings["welcome"]}#{str(grp_id)}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings["welcome"] else '❌ 𝐍𝐎', callback_data=f'setgs#welcome#{settings["welcome"]}#{str(grp_id)}')
                ],
                [
                    InlineKeyboardButton('𝐒𝐇𝐎𝐑𝐓𝐋𝐈𝐍𝐊', callback_data=f'setgs#is_shortlink#{settings.get("is_shortlink", False)}#{str(grp_id)}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if settings.get("is_shortlink", False) else '❌ 𝐍𝐎', callback_data=f'setgs#is_shortlink#{settings.get("is_shortlink", False)}#{str(grp_id)}')
                ],
                [
                    InlineKeyboardButton('𝐒𝐄𝐀𝐒𝐎𝐍 𝐏𝐀𝐂𝐊 𝐁𝐓𝐍', callback_data=f'setgs#season_pack_btn#{sp_val}#{grp_id}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if sp_val else '❌ 𝐍𝐎', callback_data=f'setgs#season_pack_btn#{sp_val}#{grp_id}'),
                ],
                [
                    InlineKeyboardButton('𝐒𝐌𝐀𝐑𝐓 𝐅𝐈𝐋𝐓𝐄𝐑 𝐁𝐓𝐍', callback_data=f'setgs#smart_filter_btns#{sf_val}#{grp_id}'),
                    InlineKeyboardButton('✅ 𝐘𝐄𝐒' if sf_val else '❌ 𝐍𝐎', callback_data=f'setgs#smart_filter_btns#{sf_val}#{grp_id}'),
                ]
            ]
            reply_markup = InlineKeyboardMarkup(buttons)
            await query.message.edit_reply_markup(reply_markup)

    try:
        await query.answer('𝚂𝙷𝙰𝚁𝙴 𝙰𝙽𝙳 𝚂𝚄𝙿𝙿𝙾𝚁𝚃')
    except Exception:
        pass


async def auto_filter(client, msg, spoll=False):
    if not spoll:
        message = msg
        settings = await get_settings(message.chat.id)
        if message.text.startswith("/"):
            return
        if re.findall(r"((^\/|^,|^!|^\.|^[\U0001F600-\U000E007F]).*)", message.text):
            return
        if 2 < len(message.text) < 100:
            search = message.text
            files, offset, total_results = await get_search_results(search.lower(), offset=0, filter=True)
            if not files:
                if settings["spell_check"]:
                    return await advantage_spell_chok(msg)
                else:
                    return
        else:
            return
    else:
        settings = await get_settings(msg.message.chat.id)
        message = msg.message.reply_to_message or msg.message
        search, files, offset, total_results = spoll

    pre = 'filep' if settings['file_secure'] else 'file'
    if 'is_shortlink' in settings.keys():
        ENABLE_SHORTLINK = settings['is_shortlink']
    else:
        await save_group_settings(message.chat.id, 'is_shortlink', False)
        ENABLE_SHORTLINK = False
    if ENABLE_SHORTLINK:
        short_urls = await asyncio.gather(*[
            get_shortlink(message.chat.id, f"https://telegram.me/{temp.U_NAME}?start={pre}_{file.file_id}")
            for file in files
        ])
        if settings["button"]:
            btn = [
                [
                    InlineKeyboardButton(
                        text=f"[{get_size(file.file_size)}] {file.file_name}",
                        url=s_url
                    ),
                ]
                for file, s_url in zip(files, short_urls)
            ]
        else:
            btn = [
                [
                    InlineKeyboardButton(
                        text=f"{file.file_name}",
                        url=s_url
                    ),
                    InlineKeyboardButton(
                        text=f"{get_size(file.file_size)}",
                        url=s_url
                    ),
                ]
                for file, s_url in zip(files, short_urls)
            ]
    else:
        btn = build_file_buttons(files, settings["button"], pre=pre)

    _btn_key = f"{message.chat.id}-{message.id}"
    BUTTONS[_btn_key] = search
    _req_uid = message.from_user.id if message.from_user else 0

    _pool_files = files
    if settings.get('smart_filter_btns', SMART_FILTER_BTNS) or settings.get('season_pack_btn', SEASON_PACK_BTN):
        _pool_files, _, _ = await get_search_results(search, max_results=50, offset=0, filter=True)
        if _pool_files:
            FILTER_POOL[_btn_key] = _pool_files

    if settings.get('season_pack_btn', SEASON_PACK_BTN) and _pool_files:
        _pack_f = _find_season_pack_file(_pool_files)
        if _pack_f:
            btn.append([
                _make_search_file_button(
                    f"📦 Full Season Pack [{get_size(_pack_f.file_size)}]",
                    _pack_f.file_id,
                    pre=pre,
                )
            ])

    btn.insert(0, [
        InlineKeyboardButton(text="ʜᴏᴡ ᴛᴏ ᴅᴏᴡɴʟᴏᴀᴅ", url='https://t.me/Learn_How_To_Use_Bot/5')
    ])

    if settings.get('smart_filter_btns', SMART_FILTER_BTNS) and _pool_files:
        for _srow in _build_smart_filter_rows(_pool_files, _req_uid, _btn_key, 0, active_tag='ALL'):
            btn.append(_srow)

    if offset != "":
        btn.append([
            InlineKeyboardButton(text=f"⎙ 1/{math.ceil(int(total_results) / 10)}", callback_data="pages"),
            InlineKeyboardButton(text="𝙽𝙴𝚇𝚃", callback_data=f"next_{_req_uid}_{_btn_key}_{offset}")
        ])
    else:
        btn.append([
            InlineKeyboardButton(text="⎙ 1/1", callback_data="pages")
        ])

    imdb = await get_poster(search, file=(files[0]).file_name) if settings["imdb"] else None
    TEMPLATE = settings['template']
    if imdb:
        cap = TEMPLATE.format(
            query=search,
            title=imdb['title'],
            votes=imdb['votes'],
            aka=imdb["aka"],
            seasons=imdb["seasons"],
            box_office=imdb['box_office'],
            localized_title=imdb['localized_title'],
            kind=imdb['kind'],
            imdb_id=imdb["imdb_id"],
            cast=imdb["cast"],
            runtime=imdb["runtime"],
            countries=imdb["countries"],
            certificates=imdb["certificates"],
            languages=imdb["languages"],
            director=imdb["director"],
            writer=imdb["writer"],
            producer=imdb["producer"],
            composer=imdb["composer"],
            cinematographer=imdb["cinematographer"],
            music_team=imdb["music_team"],
            distributors=imdb["distributors"],
            release_date=imdb['release_date'],
            year=imdb['year'],
            genres=imdb['genres'],
            poster=imdb['poster'],
            plot=imdb['plot'],
            rating=imdb['rating'],
            url=imdb['url'],
            **locals()
        )
    else:
        cap = f"𝚁𝙴𝚀𝚄𝙴𝚂𝚃𝙴𝙳 𝙽𝙰𝙼𝙴 : <code>{search}</code>"

    sent_msg = None
    if imdb and imdb.get('poster'):
        try:
            sent_msg = await message.reply_photo(
                photo=imdb.get('poster'),
                caption=cap[:1024],
                reply_markup=InlineKeyboardMarkup(btn)
            )
        except (MediaEmpty, PhotoInvalidDimensions, WebpageMediaEmpty):
            pic = imdb.get('poster')
            poster = pic.replace('.jpg', "._V1_UX360.jpg")
            sent_msg = await message.reply_photo(
                photo=poster,
                caption=cap[:1024],
                reply_markup=InlineKeyboardMarkup(btn)
            )
        except Exception as e:
            logger.exception(e)
            sent_msg = await message.reply_text(cap, reply_markup=InlineKeyboardMarkup(btn))
    else:
        sent_msg = await message.reply_text(cap, reply_markup=InlineKeyboardMarkup(btn))

    active_sd_secs = temp.SELF_DELETE_SECONDS if temp.SELF_DELETE_SECONDS is not None else SELF_DELETE_SECONDS
    show_sd_notice = temp.SELF_DELETE_NOTICE if temp.SELF_DELETE_NOTICE is not None else SELF_DELETE_NOTICE
    if SELF_DELETE and sent_msg and active_sd_secs and active_sd_secs > 0:
        notice_msg = None
        if show_sd_notice:
            mins = max(1, round(active_sd_secs / 60))
            try:
                notice_msg = await message.reply_text(
                    f"⚠️ <b>Note:</b> Ye file/message <b>{mins} min</b> mein delete ho jayegi, forward/save kar lein.",
                    parse_mode=enums.ParseMode.HTML,
                )
            except Exception:
                notice_msg = None
        await asyncio.sleep(active_sd_secs)
        try:
            await sent_msg.delete()
        except Exception:
            pass
        if notice_msg:
            try:
                await notice_msg.delete()
            except Exception:
                pass


async def advantage_spell_chok(msg):
    query = re.sub(
        r"\b(pl(i|e)*?(s|z+|ease|se|ese|(e+)s(e)?)|((send|snd|giv(e)?|gib)(\sme)?)|movie(s)?|new|latest|br((o|u)h?)*|^h(e|a)?(l)*(o)*|mal(ayalam)?|t(h)?amil|file|that|find|und(o)*|kit(t(i|y)?)?o(w)?|thar(u)?(o)*w?|kittum(o)*|aya(k)*(um(o)*)?|full\smovie|any(one)|with\ssubtitle(s)?)",
        "", msg.text, flags=re.IGNORECASE
    )
    query = query.strip() + " movie"
    res1, res2 = await asyncio.gather(search_gagala(query), search_gagala(msg.text))
    g_s = res1 + res2
    if not g_s:
        k = await msg.reply("I couldn't find any movie in that name.")
        await asyncio.sleep(8)
        try:
            await k.delete()
        except Exception:
            pass
        return

    regex = re.compile(r".*(imdb|wikipedia).*", re.IGNORECASE)
    gs = list(filter(regex.match, g_s))
    gs_parsed = [
        re.sub(
            r'\b(\-([a-zA-Z-\s])\-\simdb|(\-\s)?imdb|(\-\s)?wikipedia|\(|\)|\-|reviews|full|all|episode(s)?|film|movie|series)',
            '', i, flags=re.IGNORECASE
        ).strip()
        for i in gs
    ]
    if not gs_parsed:
        reg = re.compile(r"watch(\s[a-zA-Z0-9_\s\-\(\)]*)*\|.*", re.IGNORECASE)
        for mv in g_s:
            match = reg.match(mv)
            if match and match.group(1):
                gs_parsed.append(match.group(1).strip())

    user = msg.from_user.id if msg.from_user else 0
    movielist = []
    gs_parsed = [m for m in dict.fromkeys(gs_parsed) if m]
    if len(gs_parsed) > 3:
        gs_parsed = gs_parsed[:3]
    if gs_parsed:
        imdb_results = await asyncio.gather(*[get_poster(mov.strip(), bulk=True) for mov in gs_parsed])
        for imdb_s in imdb_results:
            if imdb_s:
                movielist += [movie.get('title') for movie in imdb_s if movie.get('title')]
    movielist += [(re.sub(r'(\-|\(|\)|_)', '', i, flags=re.IGNORECASE)).strip() for i in gs_parsed]
    movielist = [m for m in dict.fromkeys(movielist) if m][:6]

    if not movielist:
        k = await msg.reply("I couldn't find any movie in that name.")
        await asyncio.sleep(8)
        try:
            await k.delete()
        except Exception:
            pass
        return

    btn = [[
        InlineKeyboardButton(
            text=movie.strip(),
            callback_data=f"spolling#{user}#{k}",
        )
    ] for k, movie in enumerate(movielist)]
    btn.append([InlineKeyboardButton(text="Close", callback_data=f'spolling#{user}#close_spellcheck')])

    sent = await msg.reply(
        text="<b>I couldn't find anything related to that. Did you mean any one of these?</b>",
        reply_markup=InlineKeyboardMarkup(btn),
        quote=True
    )
    SPELL_CHECK[sent.id] = movielist
    SPELL_CHECK[msg.id] = movielist


async def manual_filters(client, message, text=False):
    group_id = message.chat.id
    name = text or message.text
    reply_id = message.reply_to_message.id if message.reply_to_message else message.id
    keywords = await get_filters(group_id)
    for keyword in reversed(sorted(keywords, key=len)):
        pattern = r"( |^|[^\w])" + re.escape(keyword) + r"( |$|[^\w])"
        if re.search(pattern, name, flags=re.IGNORECASE):
            reply_text, btn, alert, fileid = await find_filter(group_id, keyword)

            if reply_text:
                reply_text = reply_text.replace("\\n", "\n").replace("\\t", "\t")

            if btn is not None:
                try:
                    if fileid == "None":
                        if btn == "[]":
                            await client.send_message(
                                group_id,
                                reply_text,
                                disable_web_page_preview=True,
                                reply_to_message_id=reply_id
                            )
                        else:
                            button = ast.literal_eval(btn)
                            await client.send_message(
                                group_id,
                                reply_text,
                                disable_web_page_preview=True,
                                reply_markup=InlineKeyboardMarkup(button),
                                reply_to_message_id=reply_id
                            )
                    elif btn == "[]":
                        await client.send_cached_media(
                            group_id,
                            fileid,
                            caption=reply_text or "",
                            reply_to_message_id=reply_id
                        )
                    else:
                        button = ast.literal_eval(btn)
                        await message.reply_cached_media(
                            fileid,
                            caption=reply_text or "",
                            reply_markup=InlineKeyboardMarkup(button),
                            reply_to_message_id=reply_id
                        )
                except Exception as e:
                    logger.exception(e)
                break
    else:
        return False
