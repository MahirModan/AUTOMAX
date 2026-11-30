import aiohttp
import logging
from pyrogram.errors import InputUserDeactivated, UserNotParticipant, FloodWait, UserIsBlocked, PeerIdInvalid
from info import AUTH_CHANNEL, AUTH_CHANNELS, LONG_IMDB_DESCRIPTION, MAX_LIST_ELM, ADMINS, REQ_CHANNEL, REQ_CHANNELS, SHORTLINK_URL, SHORTLINK_API
from database.join_reqs import JoinReqs as db2
from database.users_chats_db import db
from imdb import Cinemagoer
import asyncio
from pyrogram.types import Message, InlineKeyboardButton
from pyrogram import enums
from typing import Union, List
import re
import os
from bs4 import BeautifulSoup
import requests

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

BTN_URL_REGEX = re.compile(
    r"(\[([^\[]+?)\]\((buttonurl|buttonalert):(?:/{0,2})(.+?)(:same)?\))"
)

imdb = Cinemagoer()

BANNED = {}
SMART_OPEN = '“'
SMART_CLOSE = '”'
START_CHAR = ('\'', '"', SMART_OPEN)


class temp(object):
    BANNED_USERS = []
    BANNED_CHATS = []
    ME = None
    CURRENT = int(os.environ.get("SKIP", 2))
    CANCEL = False
    MELCOW = {}
    U_NAME = None
    B_NAME = None
    SETTINGS = {}
    DB_CHANNELS = None
    AUTO_INDEX = True
    AUTOPOST_CHANNEL = None
    AUTO_POST = True
    AUTO_POST_PROTECT = False
    FSUB_AUTH_CHANNELS = None
    FSUB_REQ_CHANNELS = None
    FSUB_INVITE_LINKS = {}
    SELF_DELETE_SECONDS = None
    SELF_DELETE_NOTICE = None


async def get_active_fsub_channels():
    if temp.FSUB_AUTH_CHANNELS is None or temp.FSUB_REQ_CHANNELS is None:
        auth_list, req_list = await db.get_fsub_channels(AUTH_CHANNELS, REQ_CHANNELS)
        temp.FSUB_AUTH_CHANNELS = auth_list
        temp.FSUB_REQ_CHANNELS = req_list
    return temp.FSUB_AUTH_CHANNELS, temp.FSUB_REQ_CHANNELS


async def check_single_fsub_channel(bot, user_id: int, channel_id, is_req: bool) -> bool:
    if is_req:
        jr = db2(channel_id)
        if jr.isActive():
            req_user = await jr.get_user(user_id)
            if req_user:
                return True
    try:
        member = await bot.get_chat_member(channel_id, user_id)
        return member.status not in (enums.ChatMemberStatus.BANNED, enums.ChatMemberStatus.LEFT)
    except UserNotParticipant:
        return False
    except Exception as e:
        logger.warning(f"FSUB check error for {channel_id} (user={user_id}): {e}")
        return False


async def is_subscribed(bot, query):
    auth_list, req_list = await get_active_fsub_channels()
    if not auth_list and not req_list:
        return True
    user_id = query.from_user.id if getattr(query, "from_user", None) else None
    if not user_id:
        return True
    if user_id in ADMINS:
        return True

    for ch_id in auth_list:
        if not await check_single_fsub_channel(bot, user_id, ch_id, is_req=False):
            return False

    for ch_id in req_list:
        if not await check_single_fsub_channel(bot, user_id, ch_id, is_req=True):
            return False

    return True


_IMDB_CACHE = {}
_IMDB_CACHE_TTL = 3600  # 1 hour cache for IMDb/poster metadata


def _clean_imdb_cover_url(url: str) -> str:
    if not url or not isinstance(url, str):
        return None
    # Convert tiny IMDb thumbnail URLs into crisp high-res poster URLs
    if "media-amazon.com" in url or "ssl-images-amazon.com" in url:
        url = re.sub(r'\._V1_.*\.(jpg|jpeg|png)$', r'._V1_SX1000.\1', url, flags=re.IGNORECASE)
    return url


def _sync_fetch_poster(query, bulk=False, id=False, file=None):
    try:
        if not id:
            query_clean = (query.strip()).lower()
            title = query_clean
            year = re.findall(r'[1-2]\d{3}$', query_clean, re.IGNORECASE)
            if year:
                year = list_to_str(year[:1])
                title = (query_clean.replace(year, "")).strip()
            elif file is not None:
                year = re.findall(r'[1-2]\d{3}', str(file), re.IGNORECASE)
                if year:
                    year = list_to_str(year[:1])
            else:
                year = None
            movieid = imdb.search_movie(title.lower(), results=10)
            if not movieid:
                return None
            if year:
                filtered = list(filter(lambda k: str(k.get('year')) == str(year), movieid))
                if not filtered:
                    filtered = movieid
            else:
                filtered = movieid
            movieid = list(filter(lambda k: k.get('kind') in ['movie', 'tv series', 'tv mini series'], filtered))
            if not movieid:
                movieid = filtered
            if bulk:
                return movieid
            movieid = movieid[0].movieID
        else:
            movieid = str(query).replace('tt', '')

        movie = imdb.get_movie(movieid)
        if not movie:
            return None
        if movie.get("original air date"):
            date = movie["original air date"]
        elif movie.get("year"):
            date = movie.get("year")
        else:
            date = "N/A"
        plot = ""
        if not LONG_IMDB_DESCRIPTION:
            plot = movie.get('plot')
            if plot and len(plot) > 0:
                plot = plot[0]
        else:
            plot = movie.get('plot outline')
        if plot and len(plot) > 800:
            plot = plot[0:800] + "..."

        poster_url = _clean_imdb_cover_url(movie.get('full-size cover url') or movie.get('cover url'))

        return {
            'title': movie.get('title'),
            'votes': movie.get('votes'),
            "aka": list_to_str(movie.get("akas")),
            "seasons": movie.get("number of seasons"),
            "box_office": movie.get('box office'),
            'localized_title': movie.get('localized title'),
            'kind': movie.get("kind"),
            "imdb_id": f"tt{movie.get('imdbID') or movieid}",
            "cast": list_to_str(movie.get("cast")),
            "runtime": list_to_str(movie.get("runtimes")),
            "countries": list_to_str(movie.get("countries")),
            "certificates": list_to_str(movie.get("certificates")),
            "languages": list_to_str(movie.get("languages")),
            "director": list_to_str(movie.get("director")),
            "writer": list_to_str(movie.get("writer")),
            "producer": list_to_str(movie.get("producer")),
            "composer": list_to_str(movie.get("composer")),
            "cinematographer": list_to_str(movie.get("cinematographer")),
            "music_team": list_to_str(movie.get("music department")),
            "distributors": list_to_str(movie.get("distributors")),
            'release_date': date,
            'year': movie.get('year'),
            'genres': list_to_str(movie.get("genres")),
            'poster': poster_url,
            'plot': plot,
            'rating': str(movie.get("rating") or "N/A"),
            'url': f'https://www.imdb.com/title/tt{movieid}'
        }
    except Exception as e:
        logger.warning(f"Cinemagoer sync error for {query}: {e}")
        return None


async def _fetch_imdb_suggestion_fallback(query: str, year: str = None, media_type: str = None):
    """Fast, reliable official IMDb public autocomplete API fallback (never blocked like HTML scrapers)."""
    clean_q = re.sub(r'[^a-zA-Z0-9\s]', ' ', str(query or '')).strip()
    clean_q = re.sub(r'\s+', ' ', clean_q)
    if not clean_q:
        return None
    first_char = clean_q[0].lower()
    if not first_char.isalnum():
        first_char = 'a'
    url = f"https://v3.sg.media-imdb.com/suggestion/{first_char}/{requests.utils.quote(clean_q)}.json"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
    }
    try:
        timeout = aiohttp.ClientTimeout(total=6)
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.get(url, ssl=False) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
        items = [d for d in data.get("d", []) if str(d.get("id", "")).startswith("tt")]
        if not items:
            return None

        best = None
        for it in items:
            it_year = str(it.get("y") or "")
            qid = str(it.get("qid") or "").lower()
            if year and it_year == str(year):
                if media_type == "series" and "tv" in qid:
                    best = it
                    break
                elif media_type == "movie" and "movie" in qid:
                    best = it
                    break
                elif best is None:
                    best = it
        if best is None:
            for it in items:
                qid = str(it.get("qid") or "").lower()
                if media_type == "series" and "tv" in qid:
                    best = it
                    break
                elif media_type == "movie" and "movie" in qid:
                    best = it
                    break
        if best is None:
            best = items[0]

        img_obj = best.get("i") or {}
        poster_url = _clean_imdb_cover_url(img_obj.get("imageUrl"))
        imdb_id = best.get("id")
        return {
            'title': best.get('l') or clean_q,
            'votes': 'N/A',
            'aka': 'N/A',
            'seasons': 'N/A',
            'box_office': 'N/A',
            'localized_title': best.get('l') or clean_q,
            'kind': best.get('q') or 'movie',
            'imdb_id': imdb_id,
            'cast': best.get('s') or 'N/A',
            'runtime': 'N/A',
            'countries': 'N/A',
            'certificates': 'N/A',
            'languages': 'N/A',
            'director': 'N/A',
            'writer': 'N/A',
            'producer': 'N/A',
            'composer': 'N/A',
            'cinematographer': 'N/A',
            'music_team': 'N/A',
            'distributors': 'N/A',
            'release_date': best.get('y') or 'N/A',
            'year': best.get('y') or 'N/A',
            'genres': 'N/A',
            'poster': poster_url,
            'plot': 'N/A',
            'rating': 'N/A',
            'url': f'https://www.imdb.com/title/{imdb_id}'
        }
    except Exception as e:
        logger.warning(f"IMDb suggestion API error for {query}: {e}")
        return None


async def _fetch_tmdb_poster(query: str, year: str = None, media_type: str = None):
    """Fetch 16:9 landscape backdrop first from TMDB (including /images lookup), falling back to poster."""
    from info import TMDB_API_KEY
    if not TMDB_API_KEY:
        return None
    endpoint = "tv" if media_type == "series" else ("movie" if media_type == "movie" else "multi")
    url = f"https://api.themoviedb.org/3/search/{endpoint}"
    params = {"api_key": TMDB_API_KEY, "query": query}
    if year and endpoint in ("movie", "tv"):
        params["year" if endpoint == "movie" else "first_air_date_year"] = year
    try:
        timeout = aiohttp.ClientTimeout(total=8)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, params=params, ssl=False) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
            results = data.get("results") or []

            # 1. Direct backdrop_path from search results (16:9 landscape)
            for r in results:
                b_path = r.get("backdrop_path")
                if b_path:
                    return f"https://image.tmdb.org/t/p/w1280{b_path}"

            # 2. Check /images endpoint on top matched TMDB items for any available backdrop
            for r in results[:3]:
                item_id = r.get("id")
                m_type = r.get("media_type") or ("tv" if endpoint == "tv" else "movie")
                if item_id and m_type in ("movie", "tv"):
                    img_url = f"https://api.themoviedb.org/3/{m_type}/{item_id}/images"
                    async with session.get(img_url, params={"api_key": TMDB_API_KEY}, ssl=False) as img_resp:
                        if img_resp.status == 200:
                            img_data = await img_resp.json()
                            backdrops = img_data.get("backdrops") or []
                            if backdrops:
                                return f"https://image.tmdb.org/t/p/w1280{backdrops[0]['file_path']}"

            # 3. Fallback to poster_path (converted to 16:9 landscape automatically below)
            for r in results:
                p_path = r.get("poster_path")
                if p_path:
                    return f"https://image.tmdb.org/t/p/w780{p_path}"
    except Exception as e:
        logger.warning(f"TMDB fetch error for {query}: {e}")
    return None


async def _fetch_tvmaze_itunes_poster(query: str, media_type: str = None):
    """Keyless fallback (TVMaze for series, iTunes Search API for movies) when IMDb has no poster."""
    headers = {"User-Agent": "Mozilla/5.0"}
    timeout = aiohttp.ClientTimeout(total=6)
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            if media_type == "series":
                async with session.get("https://api.tvmaze.com/singlesearch/shows", params={"q": query}, ssl=False) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        img = (data.get("image") or {})
                        if img.get("original") or img.get("medium"):
                            return img.get("original") or img.get("medium")
            async with session.get(
                "https://itunes.apple.com/search",
                params={"term": query, "media": "movie", "limit": 5},
                ssl=False,
            ) as resp:
                if resp.status == 200:
                    data = await resp.json(content_type=None)
                    for item in data.get("results", []):
                        art = item.get("artworkUrl100")
                        if art:
                            return art.replace("100x100bb", "1000x1000bb")
    except Exception as e:
        logger.warning(f"TVMaze/iTunes poster fallback error for {query}: {e}")
    return None


def _convert_image_to_landscape(raw_bytes: bytes):
    """Guarantee a 16:9 (1280x720) landscape image from any portrait/square image using blurred backdrop framing."""
    import io
    from PIL import Image, ImageFilter
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img = img.convert("RGB")
        w, h = img.size
        # Already landscape (width >= 1.35 * height)
        if w >= int(h * 1.35):
            return None
        target_w, target_h = 1280, 720
        bg_scale = max(target_w / w, target_h / h)
        bg = img.resize((int(w * bg_scale), int(h * bg_scale)), Image.Resampling.LANCZOS)
        left = (bg.width - target_w) // 2
        top = (bg.height - target_h) // 2
        bg = bg.crop((left, top, left + target_w, top + target_h))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=28))
        dark_overlay = Image.new("RGB", (target_w, target_h), (12, 12, 16))
        bg = Image.blend(bg, dark_overlay, alpha=0.35)
        fg_scale = min((target_w - 80) / w, (target_h - 36) / h)
        fg_w, fg_h = int(w * fg_scale), int(h * fg_scale)
        fg = img.resize((fg_w, fg_h), Image.Resampling.LANCZOS)
        bg.paste(fg, ((target_w - fg_w) // 2, (target_h - fg_h) // 2))
        out = io.BytesIO()
        out.name = "landscape_poster.jpg"
        bg.save(out, format="JPEG", quality=92)
        out.seek(0)
        return out


async def _ensure_landscape_photo(photo_url: str):
    """Download poster URL and convert to 16:9 landscape if it is portrait/square."""
    if not photo_url or not isinstance(photo_url, str):
        return photo_url
    try:
        timeout = aiohttp.ClientTimeout(total=8)
        headers = {"User-Agent": "Mozilla/5.0"}
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            async with session.get(photo_url, ssl=False) as resp:
                if resp.status != 200:
                    return photo_url
                raw_bytes = await resp.read()
        landscape_buf = await asyncio.to_thread(_convert_image_to_landscape, raw_bytes)
        if landscape_buf is not None:
            return landscape_buf
    except Exception as e:
        logger.warning(f"Landscape conversion skipped for {photo_url}: {e}")
    return photo_url


async def fetch_media_poster(title: str, year: str = None, media_type: str = None):
    """Multi-source 16:9 landscape poster resolver: TMDB -> IMDb -> Cinemagoer -> TVMaze/iTunes."""
    raw_title = str(title or '').strip()
    clean_title = re.sub(r'\b(19|20)\d{2}\b', '', raw_title).strip()
    if not clean_title:
        clean_title = raw_title
    if not raw_title:
        return None

    # Build candidate titles (important for titles containing a year in their name like "Blade Runner 2099" or "2012")
    candidates = [raw_title]
    if clean_title and clean_title.lower() != raw_title.lower():
        candidates.append(clean_title)

    poster_url = None

    # 1. TMDB (prioritizes 16:9 backdrop_path)
    for cand in candidates:
        poster_url = await _fetch_tmdb_poster(cand, year=year, media_type=media_type)
        if poster_url:
            break

    # 2. Official IMDb v3 Suggestion API
    if not poster_url:
        for cand in candidates:
            imdb_sug = await _fetch_imdb_suggestion_fallback(cand, year=year, media_type=media_type)
            if imdb_sug and imdb_sug.get("poster"):
                poster_url = imdb_sug["poster"]
                break

    # 3. Cinemagoer (IMDb full scraper)
    if not poster_url:
        q_with_year = f"{clean_title} {year}".strip() if year else raw_title
        imdb_full = await get_poster(q_with_year)
        if imdb_full and imdb_full.get("poster"):
            poster_url = imdb_full["poster"]

    # 4. TVMaze / iTunes high-res artwork fallback
    if not poster_url:
        for cand in candidates:
            poster_url = await _fetch_tvmaze_itunes_poster(cand, media_type=media_type)
            if poster_url:
                break

    if not poster_url:
        return None

    # Guarantee 16:9 landscape orientation even if upstream only has a portrait poster
    return await _ensure_landscape_photo(poster_url)

async def get_poster(query, bulk=False, id=False, file=None):
    import time
    cache_key = (str(query).strip().lower(), bulk, id)
    now = time.monotonic()
    cached = _IMDB_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _IMDB_CACHE_TTL:
        return cached[1]

    res = None
    try:
        res = await asyncio.wait_for(
            asyncio.to_thread(_sync_fetch_poster, query, bulk, id, file),
            timeout=7.0
        )
    except Exception as e:
        logger.warning(f"IMDb Cinemagoer timeout/error for {query}: {e}")
        res = None

    # Fallback to IMDb v3 suggestion API if Cinemagoer failed or missed poster
    if not bulk and not id:
        if res is None:
            yr_m = re.search(r'\b((?:19|20)\d{2})\b', f"{query} {file or ''}")
            yr = yr_m.group(1) if yr_m else None
            clean_q = re.sub(r'\b((?:19|20)\d{2})\b', '', str(query)).strip()
            res = await _fetch_imdb_suggestion_fallback(clean_q, year=yr)
        elif not res.get("poster"):
            sug = await _fetch_imdb_suggestion_fallback(res.get("title") or query, year=str(res.get("year") or ""))
            if sug and sug.get("poster"):
                res["poster"] = sug["poster"]

    if len(_IMDB_CACHE) > 300:
        for k in list(_IMDB_CACHE.keys())[:50]:
            _IMDB_CACHE.pop(k, None)
    _IMDB_CACHE[cache_key] = (now, res)
    return res


async def broadcast_messages(user_id, message):
    try:
        await message.copy(chat_id=user_id)
        return True, "Success"
    except FloodWait as e:
        await asyncio.sleep(getattr(e, "value", getattr(e, "x", 1)))
        return await broadcast_messages(user_id, message)
    except InputUserDeactivated:
        await db.delete_user(int(user_id))
        logging.info(f"{user_id}-Removed from Database, since deleted account.")
        return False, "Deleted"
    except UserIsBlocked:
        logging.info(f"{user_id} -Blocked the bot.")
        return False, "Blocked"
    except PeerIdInvalid:
        await db.delete_user(int(user_id))
        logging.info(f"{user_id} - PeerIdInvalid")
        return False, "Error"
    except Exception:
        return False, "Error"


async def search_gagala(text):
    usr_agent = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
                      'Chrome/120.0.0.0 Safari/537.36'
    }
    query = text.replace(" ", '+')
    url = f'https://www.google.com/search?q={query}'
    try:
        timeout = aiohttp.ClientTimeout(total=4)
        async with aiohttp.ClientSession(timeout=timeout, headers=usr_agent) as session:
            async with session.get(url, ssl=False) as response:
                if response.status != 200:
                    return []
                html = await response.text()
        soup = BeautifulSoup(html, 'html.parser')
        titles = soup.find_all('h3')
        return [title.getText() for title in titles if title.getText()]
    except Exception as e:
        logger.warning(f"Spell check search failed: {e}")
        return []


async def get_settings(group_id):
    from info import SEASON_PACK_BTN, SMART_FILTER_BTNS
    settings = temp.SETTINGS.get(group_id)
    if not settings:
        settings = await db.get_settings(group_id)
    if isinstance(settings, dict):
        settings.setdefault('season_pack_btn', SEASON_PACK_BTN)
        settings.setdefault('smart_filter_btns', SMART_FILTER_BTNS)
    temp.SETTINGS[group_id] = settings
    return settings


async def save_group_settings(group_id, key, value):
    current = await get_settings(group_id)
    current[key] = value
    temp.SETTINGS[group_id] = current
    await db.update_settings(group_id, current)


def get_size(size):
    """Get size in readable format"""
    units = ["Bytes", "KB", "MB", "GB", "TB", "PB", "EB"]
    size = float(size)
    i = 0
    while size >= 1024.0 and i < len(units) - 1:
        i += 1
        size /= 1024.0
    return "%.2f %s" % (size, units[i])


def split_list(l, n):
    for i in range(0, len(l), n):
        yield l[i:i + n]


def get_file_id(msg: Message):
    if msg.media:
        for message_type in (
            "photo",
            "animation",
            "audio",
            "document",
            "video",
            "video_note",
            "voice",
            "sticker"
        ):
            obj = getattr(msg, message_type, None)
            if obj:
                setattr(obj, "message_type", message_type)
                return obj
    return None


def extract_user(message: Message) -> Union[int, str]:
    """extracts the user from a message"""
    user_id = None
    user_first_name = None
    if message.reply_to_message and message.reply_to_message.from_user:
        user_id = message.reply_to_message.from_user.id
        user_first_name = message.reply_to_message.from_user.first_name
    elif len(message.command) > 1:
        if (
            message.entities and len(message.entities) > 1 and
            message.entities[1].type == enums.MessageEntityType.TEXT_MENTION
        ):
            required_entity = message.entities[1]
            user_id = required_entity.user.id
            user_first_name = required_entity.user.first_name
        else:
            user_id = message.command[1]
            user_first_name = user_id
        try:
            user_id = int(user_id)
        except ValueError:
            pass
    elif message.from_user:
        user_id = message.from_user.id
        user_first_name = message.from_user.first_name
    return (user_id, user_first_name)


def list_to_str(k):
    if not k:
        return "N/A"
    elif len(k) == 1:
        return str(k[0])
    elif MAX_LIST_ELM:
        k = k[:int(MAX_LIST_ELM)]
        return ', '.join(str(elem) for elem in k)
    else:
        return ', '.join(str(elem) for elem in k)


def last_online(from_user):
    time = ""
    if from_user.is_bot:
        time += "🤖 Bot :("
    elif from_user.status == enums.UserStatus.RECENTLY:
        time += "Recently"
    elif from_user.status == enums.UserStatus.LAST_WEEK:
        time += "Within the last week"
    elif from_user.status == enums.UserStatus.LAST_MONTH:
        time += "Within the last month"
    elif from_user.status == enums.UserStatus.LONG_AGO:
        time += "A long time ago :("
    elif from_user.status == enums.UserStatus.ONLINE:
        time += "Currently Online"
    elif from_user.status == enums.UserStatus.OFFLINE:
        if from_user.last_online_date:
            time += from_user.last_online_date.strftime("%a, %d %b %Y, %H:%M:%S")
        else:
            time += "Offline"
    return time


def split_quotes(text: str) -> List:
    if not any(text.startswith(char) for char in START_CHAR):
        return text.split(None, 1)
    counter = 1
    while counter < len(text):
        if text[counter] == "\\":
            counter += 1
        elif text[counter] == text[0] or (text[0] == SMART_OPEN and text[counter] == SMART_CLOSE):
            break
        counter += 1
    else:
        return text.split(None, 1)

    key = remove_escapes(text[1:counter].strip())
    rest = text[counter + 1:].strip()
    if not key:
        key = text[0] + text[0]
    return list(filter(None, [key, rest]))


def parser(text, keyword):
    if "buttonalert" in text:
        text = (text.replace("\n", "\\n").replace("\t", "\\t"))
    buttons = []
    note_data = ""
    prev = 0
    i = 0
    alerts = []
    for match in BTN_URL_REGEX.finditer(text):
        n_escapes = 0
        to_check = match.start(1) - 1
        while to_check > 0 and text[to_check] == "\\":
            n_escapes += 1
            to_check -= 1

        if n_escapes % 2 == 0:
            note_data += text[prev:match.start(1)]
            prev = match.end(1)
            if match.group(3) == "buttonalert":
                if bool(match.group(5)) and buttons:
                    buttons[-1].append(InlineKeyboardButton(
                        text=match.group(2),
                        callback_data=f"alertmessage:{i}:{keyword}"
                    ))
                else:
                    buttons.append([InlineKeyboardButton(
                        text=match.group(2),
                        callback_data=f"alertmessage:{i}:{keyword}"
                    )])
                i += 1
                alerts.append(match.group(4))
            elif bool(match.group(5)) and buttons:
                buttons[-1].append(InlineKeyboardButton(
                    text=match.group(2),
                    url=match.group(4).replace(" ", "")
                ))
            else:
                buttons.append([InlineKeyboardButton(
                    text=match.group(2),
                    url=match.group(4).replace(" ", "")
                )])
        else:
            note_data += text[prev:to_check]
            prev = match.start(1) - 1
    else:
        note_data += text[prev:]

    try:
        return note_data, buttons, alerts
    except Exception:
        return note_data, buttons, None


def remove_escapes(text: str) -> str:
    res = ""
    is_escaped = False
    for counter in range(len(text)):
        if is_escaped:
            res += text[counter]
            is_escaped = False
        elif text[counter] == "\\":
            is_escaped = True
        else:
            res += text[counter]
    return res


def humanbytes(size):
    if not size:
        return ""
    power = 2**10
    n = 0
    Dic_powerN = {0: ' ', 1: 'Ki', 2: 'Mi', 3: 'Gi', 4: 'Ti'}
    while size > power:
        size /= power
        n += 1
    return str(round(size, 2)) + " " + Dic_powerN[n] + 'B'


async def get_shortlink(chat_id, link):
    settings = await get_settings(chat_id) #fetching settings for group
    if 'shortlink' in settings.keys():
        URL = settings['shortlink']
    else:
        URL = SHORTLINK_URL
    if 'shortlink_api' in settings.keys():
        API = settings['shortlink_api']
    else:
        API = SHORTLINK_API
    https = link.split(":")[0] #splitting https or http from link
    if "http" == https: #if https == "http":
        https = "https"
        link = link.replace("http", https) #replacing http to https
    if URL == "api.cuty.io":
        url = f'https://{URL}/shortLink'
        params = {
            "token": API,
            "format": "json",
            "link": link,
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, raise_for_status=True, ssl=False) as response:
                    data = await response.json(content_type="text/html")
                    if data["status"] == "success":
                        return data["shortlink"]
                    else:
                        logger.error(f"Error: {data['message']}")
                        return f'https://{URL}/quick?token={API}&format=json&url={link}'

        except Exception as e:
            logger.error(e)
            return f'https://{URL}/quick?token={API}&format=json&url={link}'
    else:
        url = f'https://{URL}/api'
        params = {
            "api": API,
            "url": link,
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, params=params, raise_for_status=True, ssl=False) as response:
                    data = await response.json()
                    if data["status"] == "success":
                        return data["shortenedUrl"]
                    else:
                        logger.error(f"Error: {data['message']}")
                        return f'https://{URL}/easy_api?key={API}&url={link}'
        except Exception as e:
            logger.error(e)
            return f'https://{URL}/easy_api?key={API}&url={link}'


async def get_active_db_channels():
    from info import CHANNELS
    if temp.DB_CHANNELS is None:
        temp.DB_CHANNELS = await db.get_db_channels(CHANNELS)
    return temp.DB_CHANNELS
