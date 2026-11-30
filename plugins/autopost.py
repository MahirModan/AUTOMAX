import asyncio
import html
import logging
import re
import uuid
from pyrogram import Client, filters, enums
from pyrogram.errors import FloodWait, MessageNotModified, UserIsBlocked, PeerIdInvalid
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from info import (
    ADMINS,
    AUTOPOST_CHANNEL,
    BACKUP_CHANNEL,
    AUTOPOST_POSTER,
    AUTOPOST_PROTECT,
    IS_SHORTNER,
    BUTTON_LINKS_VISIBLE,
    SEASON_PACK_BTN,
    CUSTOM_FILE_CAPTION,
    PROTECT_DM_FILES,
)
from database.users_chats_db import db
from database.ia_filterdb import Media, get_file_details, _build_regex_filter
from utils import temp, fetch_media_poster, get_shortlink, get_size, is_subscribed, get_active_fsub_channels
from plugins.mediainfo import get_message_mediainfo, format_mediainfo_message
from plugins.fsub import build_fsub_status_payload

logger = logging.getLogger(__name__)

_PENDING_POSTS = {}
_PENDING_TASKS = {}
_DEBOUNCE_SECONDS = 120.0
_MANUAL_POST_DRAFTS = {}
_AWAITING_CHANNEL_INPUT = {}
_MEDIAINFO_SEMAPHORE = asyncio.Semaphore(5)
AUTOPOST_STICKER_ID = ""  # Yahan apna fixed sticker file_id dalein ya /setpoststicker use karein

AUDIO_LANGUAGE_MAP = [
    (r'(?:^|[^a-z0-9])(?:hindi|hin|hi)(?:$|[^a-z0-9])', 'Hindi'),
    (r'(?:^|[^a-z0-9])(?:english|eng|en)(?:$|[^a-z0-9])', 'English'),
    (r'(?:^|[^a-z0-9])(?:japanese|jap|jpn|ja)(?:$|[^a-z0-9])', 'Japanese'),
    (r'(?:^|[^a-z0-9])(?:korean|kor|ko)(?:$|[^a-z0-9])', 'Korean'),
    (r'(?:^|[^a-z0-9])(?:tamil|tam|ta)(?:$|[^a-z0-9])', 'Tamil'),
    (r'(?:^|[^a-z0-9])(?:telugu|tel|te)(?:$|[^a-z0-9])', 'Telugu'),
    (r'(?:^|[^a-z0-9])(?:malayalam|mal|ml)(?:$|[^a-z0-9])', 'Malayalam'),
    (r'(?:^|[^a-z0-9])(?:kannada|kan|kn)(?:$|[^a-z0-9])', 'Kannada'),
    (r'(?:^|[^a-z0-9])(?:punjabi|pun|pa)(?:$|[^a-z0-9])', 'Punjabi'),
    (r'(?:^|[^a-z0-9])(?:bengali|ben|bn)(?:$|[^a-z0-9])', 'Bengali'),
    (r'(?:^|[^a-z0-9])(?:marathi|mar|mr)(?:$|[^a-z0-9])', 'Marathi'),
    (r'(?:^|[^a-z0-9])(?:gujarati|guj|gu)(?:$|[^a-z0-9])', 'Gujarati'),
    (r'(?:^|[^a-z0-9])(?:spanish|spa|es)(?:$|[^a-z0-9])', 'Spanish'),
    (r'(?:^|[^a-z0-9])(?:french|fre|fra|fr)(?:$|[^a-z0-9])', 'French'),
    (r'(?:^|[^a-z0-9])(?:german|ger|deu|de)(?:$|[^a-z0-9])', 'German'),
    (r'(?:^|[^a-z0-9])(?:chinese|chi|zho|mandarin|zh)(?:$|[^a-z0-9])', 'Chinese'),
    (r'(?:^|[^a-z0-9])(?:russian|rus|ru)(?:$|[^a-z0-9])', 'Russian'),
    (r'(?:^|[^a-z0-9])(?:arabic|ara|ar)(?:$|[^a-z0-9])', 'Arabic'),
]

_NOISE_PREFIX_SUFFIX_RE = re.compile(
    r'(?:https?://\S+|t\.me/\S+|@\S+|\b[a-z0-9\-]+\.(?:fi|com|net|org|in|io|me|tv|cc|to|xyz|site|info|co)\b)',
    re.IGNORECASE,
)


def _normalize_track_text(value: str) -> str:
    txt = str(value or "")
    txt = _NOISE_PREFIX_SUFFIX_RE.sub(" ", txt)
    txt = re.sub(r"[_\-.]+", " ", txt)
    return txt

_LANG_TOKEN_PATTERN = (
    r'(?:english|eng|hindi|hin|japanese|jap|jpn|korean|kor|spanish|spa|'
    r'french|fre|fra|arabic|ara|german|ger|tamil|tam|telugu|tel|malayalam|mal|'
    r'kannada|kan|punjabi|pun|bengali|ben|marathi|mar|gujarati|guj|chinese|chi|russian|rus)'
)

_SUB_LINE_RE = re.compile(
    r'(?:^|[\n\r|•·\-]+)\s*(?:💬|🔤|sub(?:title)?s?\s*[:\-]?)\s*([^\n\r]+)',
    re.IGNORECASE,
)
_MULTI_SUB_RE = re.compile(
    r'\b(?:multi[\s\-_\.]*(?:e?subs?|sub(?:title)?s?)|m[\s\-_\.]*subs?|all[\s\-_\.]*(?:e?subs?|sub(?:title)?s?)|soft[\s\-_\.]*(?:e?subs?|sub(?:title)?s?)|hard[\s\-_\.]*(?:e?subs?|sub(?:title)?s?))\b',
    re.IGNORECASE,
)
_ENG_SUB_RE = re.compile(
    r'\b(?:e[\s\-_\.]*subs?|eng[\s\-_\.]*(?:e?subs?|sub(?:title)?s?)|english[\s\-_\.]*(?:e?subs?|sub(?:title)?s?))\b',
    re.IGNORECASE,
)

QUALITY_PATTERNS = [
    r'\b(?:2160p|4k|1440p|1080p|720p|540p|480p|360p|240p)\b',
    r'\b10[\s\-]?bit\b',
    r'\b8[\s\-]?bit\b',
    r'\b(?:amzn|nf|netflix|dsnp|hotstar|jhs|jiocinema|zee5|sonyliv|appletv|atvp|hmax|max|hulu|paramount|pmtp|voot|aha|sunnxt)\b',
    r'\b(?:web[\s\-]?dl|webrip|hdrip|bluray|blu[\s\-]?ray|brrip|bdrip|dvdrip|hdtv|camrip|hdcam|predvd|tc|ts)\b',
    r'\b(?:hevc|x265|h\.?265|x264|h\.?264|av1|avc|10bit)\b',
    r'\b(?:hdr10\+?|hdr|dv|dolby[\s\-]?vision|imax)\b',
    r'\bhd\b',
]

RES_ORDER = {
    '240P': 1,
    '360P': 2,
    '480P': 3,
    '540P': 4,
    '720P': 5,
    '1080P': 6,
    '1440P': 7,
    '2160P': 8,
    '4K': 8,
}

SEASON_EP_RE = re.compile(
    r'\bS(\d{1,2})[\s\.\-_]*E(\d{1,3})(?:[\s\.\-_]*(?:to|-)[\s\.\-_]*(?:S\d{1,2}[\s\.\-_]*)?E?(\d{1,3}))?\b',
    re.IGNORECASE,
)
SEASONLESS_RANGE_RE = re.compile(r'\b(?:E|Ep|Episode)[\s\.\-_]*(\d{1,3})(?:[\s\.\-_]*(?:to|-)[\s\.\-_]*(?:E|Ep|Episode)?[\s\.\-_]*(\d{1,3}))?\b', re.IGNORECASE)

SEASON_ONLY_RE = re.compile(r'\b(?:S(\d{1,2})|Season[\s\.\-_]*(\d{1,2}))\b', re.IGNORECASE)
EPISODE_ONLY_RE = re.compile(r'\b(?:E|Ep|Episode)[\s\.\-_]*(\d{1,3})\b', re.IGNORECASE)
YEAR_RE = re.compile(r'\b((?:19|20)\d{2})\b')
RES_RE = re.compile(r'\b(2160p|4k|1440p|1080p|720p|540p|480p|360p|240p)\b', re.IGNORECASE)


def _clean_raw_text(raw_text: str) -> str:
    text = str(raw_text or '').strip()
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\.(?:mkv|mp4|avi|mov|webm|flv|m4v|ts|zip|rar)\b', '', text, flags=re.IGNORECASE)
    text = re.sub(r'[\._]+', ' ', text)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n+', '\n', text).strip()
    return text


def _strip_subtitle_sections(text: str) -> str:
    cleaned = text or ''
    cleaned = _SUB_LINE_RE.sub(' ', cleaned)
    cleaned = re.sub(
        r'[\[\(][^\]\)]*(?:\b(?:e?subs?|sub(?:title)?s?|softsubs?|hardsubs?)\b)[^\]\)]*[\]\)]',
        ' ',
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        rf'(?:\b(?:multi|all|soft|hard|{_LANG_TOKEN_PATTERN})[\s\-_\./+,&]*)?\b(?:e[\s\-_\.]*subs?|sub(?:title)?s?|softsubs?|hardsubs?)\b',
        ' ',
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


def _extract_audio_tracks(text: str) -> list:
    raw = text or ''
    audio_lines = []
    for m in re.finditer(r'(?:^|[\n\r])\s*(?:🔊|🔈|🔉|audio\s*[:\-]?)\s*([^\n\r]+)', raw, flags=re.IGNORECASE):
        audio_lines.append(m.group(1))

    candidate = ' '.join(audio_lines) if audio_lines else raw
    audio_text = _normalize_track_text(_strip_subtitle_sections(candidate))

    found = []
    for pattern, label in AUDIO_LANGUAGE_MAP:
        if re.search(pattern, audio_text, flags=re.IGNORECASE) and label not in found:
            found.append(label)
    return found


def _extract_subtitle_tag(text: str) -> str | None:
    raw = text or ''
    if _MULTI_SUB_RE.search(raw):
        return 'MultiSub'

    sub_langs = set()
    generic_sub_count = 0

    for m in _SUB_LINE_RE.finditer(raw):
        seg = m.group(1)
        parts = re.split(r'[,/|+&]|\band\b', seg, flags=re.IGNORECASE)
        for part in parts:
            tok_m = re.search(rf'\b({_LANG_TOKEN_PATTERN})\b', part, flags=re.IGNORECASE)
            if tok_m:
                sub_langs.add(tok_m.group(1).lower())
            elif re.search(r'[A-Za-z]{2,}', part):
                generic_sub_count += 1

    for m in re.finditer(
        rf'(?:\b({_LANG_TOKEN_PATTERN})\b[\s\-_\./+,&]*)?\b(?:e[\s\-_\.]*subs?|sub(?:title)?s?|softsubs?|hardsubs?)\b',
        raw,
        flags=re.IGNORECASE,
    ):
        lang_tok = (m.group(1) or '').lower()
        if lang_tok:
            sub_langs.add(lang_tok)
        elif _ENG_SUB_RE.search(m.group(0)):
            sub_langs.add('english')
        else:
            generic_sub_count += 1

    for grp in re.findall(r'[\[\(][^\]\)]*(?:e?subs?|sub(?:title)?s?)[^\]\)]*[\]\)]', raw, flags=re.IGNORECASE):
        tokens = re.findall(rf'\b({_LANG_TOKEN_PATTERN})\b', grp, flags=re.IGNORECASE)
        for tok in tokens:
            sub_langs.add(tok.lower())

    total_distinct = len(sub_langs) + (1 if generic_sub_count > 0 and not sub_langs else 0)
    if total_distinct > 1:
        return 'MultiSub'
    if sub_langs <= {'english', 'eng'} and ('english' in sub_langs or 'eng' in sub_langs):
        return 'ESub'
    if generic_sub_count > 0:
        return 'MultiSub'
    return None


def _extract_languages(text: str) -> list:
    tracks = _extract_audio_tracks(text)
    sub_tag = _extract_subtitle_tag(text)
    if sub_tag and sub_tag not in tracks:
        tracks.append(sub_tag)
    return tracks


def _extract_quality(text: str) -> str:
    tokens = []
    seen = set()
    combined = re.compile('|'.join(f'({p})' for p in QUALITY_PATTERNS), flags=re.IGNORECASE)
    for m in combined.finditer(text):
        tok = re.sub(r'\s+', ' ', m.group(0)).strip()
        key = tok.lower().replace('-', '').replace(' ', '')
        if key not in seen:
            seen.add(key)
            tokens.append(tok)
    return ' '.join(tokens) if tokens else 'HD'


def _extract_btn_quality(text: str) -> str:
    m = RES_RE.search(text)
    if m:
        return m.group(1).upper()
    return _extract_quality(text).upper()


def _quality_sort_key(q_label: str):
    q_up = str(q_label or '').upper()
    m = RES_RE.search(q_up)
    res_rank = RES_ORDER.get(m.group(1).upper(), 50) if m else RES_ORDER.get(q_up, 50)
    return (res_rank, q_up)


def parse_media_filename(raw_name: str, raw_caption: str = '', file_id: str = '', metadata_text: str = '', file_size: int = 0) -> dict:
    clean_name = _clean_raw_text(raw_name)
    clean_cap = _clean_raw_text(raw_caption)
    clean_meta = _clean_raw_text(metadata_text)

    cap_first_line = ''
    if raw_caption:
        for line in str(raw_caption).splitlines():
            cleaned_line = _clean_raw_text(line)
            if cleaned_line:
                cap_first_line = cleaned_line
                break

    primary = clean_name
    if cap_first_line:
        if not primary or re.match(r'^(?:video|document|audio|file|movie|episode)[\s\-_]*\d*$', primary, re.I):
            primary = cap_first_line
        elif len(cap_first_line) > len(primary) and (
            SEASON_EP_RE.search(cap_first_line) or YEAR_RE.search(cap_first_line) or '[' in cap_first_line
        ):
            primary = cap_first_line

    combined_meta = f"{clean_name} {clean_cap} {clean_meta}".strip()
    audio_tracks = _extract_audio_tracks(combined_meta)
    subtitle_tag = _extract_subtitle_tag(combined_meta)
    languages = _extract_languages(combined_meta)
    quality = _extract_quality(combined_meta)
    btn_quality = _extract_btn_quality(combined_meta)

    leading_se_match = re.match(
        r'^\s*S(\d{1,2})[\s\.\-_]*E(\d{1,3})(?:[\s\.\-_]*(?:to|-)[\s\.\-_]*(?:S\d{1,2}[\s\.\-_]*)?E?(\d{1,3}))?(?=[\s\.\-_:|]+|[A-Za-z])',
        primary,
        flags=re.IGNORECASE,
    )
    if leading_se_match:
        primary = re.sub(
            r'^\s*S\d{1,2}[\s\.\-_]*E\d{1,3}(?:[\s\.\-_]*(?:to|-)[\s\.\-_]*(?:S\d{1,2}[\s\.\-_]*)?E?\d{1,3})?[\s\.\-_:|]*',
            '',
            primary,
            count=1,
            flags=re.IGNORECASE,
        ).strip()

    se_match = leading_se_match or SEASON_EP_RE.search(primary) or SEASON_EP_RE.search(combined_meta)
    s_only = SEASON_ONLY_RE.search(primary) or SEASON_ONLY_RE.search(combined_meta)
    e_only = EPISODE_ONLY_RE.search(primary) or EPISODE_ONLY_RE.search(combined_meta)
    seasonless_match = (SEASONLESS_RANGE_RE.search(primary) or SEASONLESS_RANGE_RE.search(combined_meta)) if not se_match and not s_only else None

    is_series = bool(se_match or (s_only and e_only) or seasonless_match)
    season_num = None
    ep_start = None
    ep_end = None
    cut_index = len(primary)

    if leading_se_match:
        season_num = int(leading_se_match.group(1))
        ep_start = int(leading_se_match.group(2))
        ep_end = int(leading_se_match.group(3)) if leading_se_match.group(3) else ep_start
        cut_index = len(primary)
    elif se_match:
        season_num = int(se_match.group(1))
        ep_start = int(se_match.group(2))
        ep_end = int(se_match.group(3)) if se_match.group(3) else ep_start
        m_in_primary = SEASON_EP_RE.search(primary)
        if m_in_primary:
            cut_index = m_in_primary.start()
    elif s_only and e_only:
        season_num = int(s_only.group(1) or s_only.group(2))
        ep_start = int(e_only.group(1))
        ep_end = ep_start
        m_s = SEASON_ONLY_RE.search(primary)
        m_e = EPISODE_ONLY_RE.search(primary)
        if m_s and m_e:
            cut_index = min(m_s.start(), m_e.start())
    elif seasonless_match:
        ep_start = int(seasonless_match.group(1))
        ep_end = int(seasonless_match.group(2) or ep_start)
        cut_index = seasonless_match.start() if seasonless_match.start() < len(primary) else len(primary)
    elif s_only:
        is_series = True
        season_num = int(s_only.group(1) or s_only.group(2))
        m_s = SEASON_ONLY_RE.search(primary)
        if m_s:
            cut_index = m_s.start()

    if is_series:
        title_part = primary[:cut_index]
        yr_m = re.search(r'[\(\[\{]\s*((?:19|20)\d{2})\s*[\)\]\}]', title_part)
        series_year = yr_m.group(1) if yr_m else None
        title_part = re.sub(r'[\(\[\{]\s*(?:19|20)\d{2}\s*[\)\]\}]', '', title_part)
        if leading_se_match:
            title_part = re.sub(
                r'\b(?:2160p|4k|1440p|1080p|720p|540p|480p|360p|240p|10[\s\-]?bit|8[\s\-]?bit|hevc|x265|h\.?265|x264|h\.?264|av1|web[\s\-]?dl|webrip|hdrip|bluray|blu[\s\-]?ray|brrip|bdrip|dvdrip|hdtv|multi[\s\-]?audio|dual[\s\-]?audio|hindi|english|japanese|korean|tamil|telugu|malayalam|e[\s\-]?subs?|sub(?:title)?s?|@\S+).*$',
                '',
                title_part,
                flags=re.IGNORECASE,
            )
        title_part = re.sub(r'[\-\|\[\]\(\)\{\}~]+', ' ', title_part)
        title = re.sub(r'\s+', ' ', title_part).strip() or primary
        return {
            'type': 'series',
            'key': f"series::{title.lower()}::{series_year or ''}::{('s'+format(season_num, '02d')) if season_num is not None else 'noseason'}",
            'title': title,
            'search_title': title,
            'year': series_year,
            'season': season_num,
            'ep_start': ep_start,
            'ep_end': ep_end,
            'quality': quality,
            'btn_quality': btn_quality,
            'audio_tracks': audio_tracks,
            'subtitle_tag': subtitle_tag,
            'languages': languages,
            'file_id': file_id,
            'file_size': int(file_size or 0),
        }

    year_matches = [m for m in YEAR_RE.finditer(primary) if m.start() > 0]
    year_match = year_matches[-1] if year_matches else None

    if year_match:
        year = year_match.group(1)
        title_part = primary[:year_match.start()]
    else:
        year = ''
        q_first = re.search(
            r'\b(?:2160p|4k|1080p|720p|540p|480p|360p|web[\s\-]?dl|webrip|hdrip|bluray|hevc|x265|x264)\b|[\[\(\{\{]',
            primary,
            flags=re.IGNORECASE,
        )
        title_part = primary[:q_first.start()] if q_first and q_first.start() > 0 else primary

    title_part = re.sub(r'[\-\|\[\]\(\)\{\}~]+', ' ', title_part)
    title = re.sub(r'\s+', ' ', title_part).strip() or primary
    display_title = f"{title} {year}".strip()
    norm_title = re.sub(r'[^a-z0-9]+', ' ', title.lower()).strip() or title.lower()
    norm_year = str(year or '').strip()

    return {
        'type': 'movie',
        'key': f"movie::{norm_title}::{norm_year}",
        'title': display_title,
        'search_title': title,
        'year': year or None,
        'season': None,
        'ep_start': None,
        'ep_end': None,
        'quality': quality,
        'btn_quality': btn_quality,
        'audio_tracks': audio_tracks,
        'subtitle_tag': subtitle_tag,
        'languages': languages,
        'file_id': file_id,
        'file_size': int(file_size or 0),
    }


def _language_from_track(track: str) -> str | None:
    """Extract recognized language name anywhere in track string, ignoring surrounding tags/credits."""
    value = _normalize_track_text(str(track or ""))
    for pattern, label in AUDIO_LANGUAGE_MAP:
        if re.search(pattern, value, flags=re.IGNORECASE):
            return label
    return None


def _collect_audio_languages(items: list) -> list:
    languages = []
    for item in items:
        info = item.get("mediainfo_info") or {}
        for track in info.get("audio_list", []) or []:
            language = _language_from_track(track)
            if language and language not in languages:
                languages.append(language)
    return languages


def _collect_subtitle_label(items: list) -> str:
    """Compact subtitle summary: ESub for English, MultiSub for >3 tracks."""
    languages = []
    max_tracks = 0
    has_subtitles = False

    for item in items:
        info = item.get("mediainfo_info") or {}
        tracks = info.get("sub_list", []) or []
        if tracks:
            has_subtitles = True
            max_tracks = max(max_tracks, len(tracks))
        for track in tracks:
            language = _language_from_track(track)
            if language and language not in languages:
                languages.append(language)

    if not has_subtitles:
        return "None"
    if max_tracks > 3:
        return "MultiSub"
    if "English" in languages:
        return "ESub"
    if languages:
        return " + ".join(languages) + " Sub"
    return "Subtitles"


def _unicode_bold_label(value: str) -> str:
    """Convert ASCII letters/digits in button labels to the requested bold Unicode style."""
    normal = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    bold = (
        "𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙"
        "𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳"
        "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"
    )
    table = str.maketrans(normal, bold)
    return str(value).translate(table)


def _format_compact_size(size_val) -> str:
    try:
        num = int(size_val or 0)
        if num <= 0:
            return ""
        return str(get_size(num)).strip().upper()
    except Exception:
        return ""


def _variant_label(item: dict) -> str:
    """Readable variant label with resolution, codec, bit-depth, and HDR when available."""
    info = item.get("mediainfo_info") or {}
    raw_q = str(info.get("quality") or item.get("btn_quality") or item.get("quality") or "HD").upper()
    res_m = RES_RE.search(raw_q)
    q = res_m.group(1).upper() if res_m else raw_q

    codec = str(info.get("video_codec") or item.get("mi_codec") or "").strip()
    if not codec or codec.lower() in {"unknown", "none", "n/a"}:
        q_all = str(item.get("quality") or "")
        if re.search(r"\b(?:hevc|x265|h\.?265)\b", q_all, re.I):
            codec = "HEVC"
        elif re.search(r"\b(?:avc|x264|h\.?264)\b", q_all, re.I):
            codec = "H264"
        elif re.search(r"\bav1\b", q_all, re.I):
            codec = "AV1"

    bits = str(info.get("bit_depth") or info.get("pixel_format") or "").strip()
    hdr_raw = str(info.get("hdr_format") or info.get("dynamic_range") or info.get("video_summary") or item.get("quality") or "")

    details = []
    if codec and codec.lower() not in {"unknown", "none", "n/a"}:
        codec_short = codec.upper()
        if "265" in codec_short or "HEVC" in codec_short:
            codec_short = "HEVC"
        elif "264" in codec_short or "AVC" in codec_short:
            codec_short = "H264"
        elif "AV1" in codec_short:
            codec_short = "AV1"
        details.append(codec_short)

    if bits and bits.lower() not in {"unknown", "none", "n/a"} and "10" in bits:
        details.append("10BIT")
    elif re.search(r"\b10[\s-]?bit\b", str(item.get("quality") or ""), re.I):
        details.append("10BIT")

    if re.search(r"\b(?:dolby[\s\-]?vision|dv)\b", hdr_raw, re.I):
        details.append("DV")
    elif re.search(r"\bhdr10\+\b", hdr_raw, re.I):
        details.append("HDR10+")
    elif re.search(r"\bhdr\b", hdr_raw, re.I):
        details.append("HDR")

    return " ".join([q] + details).strip()


def _assign_unique_variant_labels(items: list) -> list[tuple[str, dict]]:
    """
    Build a unique button/variant label per distinct file item.
    If two files share the same base variant label (e.g. two '1080P HEVC' files
    with different file sizes or audio), disambiguate them using file size
    (and index if sizes are identical) so no file is dropped or overwritten.
    """
    valid_items = [it for it in items if it.get("file_id")]
    base_labels = [_variant_label(it) for it in valid_items]

    counts = {}
    for lbl in base_labels:
        counts[lbl] = counts.get(lbl, 0) + 1

    seen_final = {}
    result = []
    for it, base in zip(valid_items, base_labels):
        if counts[base] == 1:
            final_lbl = base
        else:
            info = it.get("mediainfo_info") or {}
            size_val = it.get("file_size") or info.get("file_size") or 0
            size_str = _format_compact_size(size_val)
            candidate = f"{base} ({size_str})" if size_str else base
            if candidate in seen_final:
                seen_final[candidate] += 1
                final_lbl = f"{candidate} #{seen_final[candidate]}"
            else:
                seen_final[candidate] = 1
                final_lbl = candidate
        result.append((final_lbl, it))
    return result


def _has_verified_audio_metadata(item: dict) -> bool:
    info = item.get("mediainfo_info") or {}
    audio_list = info.get("audio_list") or []
    return bool(audio_list)


def _audio_track_set(item: dict) -> set:
    info = item.get("mediainfo_info") or {}
    tracks = info.get("audio_list") or item.get("audio_tracks") or []
    return {lang for lang in (_language_from_track(str(t)) for t in tracks) if lang}


def _detailed_missing_item_tag(item: dict) -> str:
    """Format detailed quality + codec + file_size label for missing audio notes."""
    info = item.get("mediainfo_info") or {}
    base_q = _variant_label(item) or "HD"
    size_val = item.get("file_size") or info.get("file_size") or 0
    size_str = _format_compact_size(size_val)
    if item.get("type") == "series" and item.get("ep_start") is not None:
        start_ep = int(item["ep_start"])
        end_ep = int(item["ep_end"] or start_ep)
        season = item.get("season")
        ep_tags = [
            f"{'S'+format(season, '02d') if season is not None else ''}E{format(ep, '02d' if season is not None else '03d')}".strip()
            for ep in range(start_ep, end_ep + 1)
        ]
        prefix = ", ".join(ep_tags)
        return f"{prefix} {base_q} ({size_str})".strip() if size_str else f"{prefix} {base_q}".strip()
    return f"{base_q} ({size_str})".strip() if size_str else base_q


def _audio_summary(items: list) -> tuple[list, list]:
    non_empty_sets = [st for st in (_audio_track_set(it) for it in items) if st]
    if not non_empty_sets:
        return [], []
    all_tracks = set.union(*non_empty_sets)
    order = [label for _, label in AUDIO_LANGUAGE_MAP]

    total_with_audio = len(non_empty_sets)
    majority_tracks = [
        lang for lang in order
        if lang in all_tracks and sum(1 for st in non_empty_sets if lang in st) * 2 >= total_with_audio
    ]
    if not majority_tracks:
        majority_tracks = [lang for lang in order if lang in all_tracks]

    # Avoid false-positive "MISSING Audio Track" notes when container audio
    # streams are untagged or labeled differently in MediaInfo/FFprobe.
    return majority_tracks, []


def _item_quality(item: dict) -> str | None:
    return _variant_label(item)


def _format_autopost_message(items: list) -> str:
    first = items[0]
    labeled_items = _assign_unique_variant_labels(items)
    qualities = []
    if first.get("type") == "series":
        for it in items:
            if not it.get("file_id"):
                continue
            base_q = _variant_label(it)
            if base_q and base_q not in qualities:
                qualities.append(base_q)
    else:
        for q_label, _ in labeled_items:
            if q_label and q_label not in qualities:
                qualities.append(q_label)
    qualities.sort(key=_quality_sort_key)
    quality_str = " ".join(f"{{{q}}}" for q in qualities) if qualities else "Not Specified"

    audio_languages, audio_missing = _audio_summary(items)
    audio_str = " + ".join(audio_languages) if audio_languages else "Not Specified"
    subtitle_str = _collect_subtitle_label(items)

    title = first.get("title") or (
        (first.get("mediainfo_info") or {}).get("title") or "Media"
    )
    lines = [
        "<blockquote>𑁍 <b>NEW FILE ADDED.</b></blockquote>",
        f"» <b>TITLE:</b> <code>{html.escape(str(title))}</code>",
    ]

    if first.get("type") == "series":
        season = first.get("season")
        eps = set()
        has_season_pack = False
        for item in items:
            if item.get("ep_start") is not None:
                start_ep = int(item["ep_start"])
                end_ep = int(item.get("ep_end") or start_ep)
                eps.update(range(start_ep, end_ep + 1))
            else:
                has_season_pack = True

        if has_season_pack and not eps:
            season_text = f"S{season:02d} Season Pack" if season is not None else "Season Pack"
        elif eps:
            ordered_eps = sorted(eps)
            if season is not None:
                if len(ordered_eps) == 1:
                    season_text = f"S{season:02d}E{ordered_eps[0]:02d}"
                else:
                    season_text = f"S{season:02d}E{ordered_eps[0]:02d} TO S{season:02d}E{ordered_eps[-1]:02d}"
            else:
                if len(ordered_eps) == 1:
                    season_text = f"E{ordered_eps[0]:03d}"
                else:
                    season_text = f"E{ordered_eps[0]:03d} TO E{ordered_eps[-1]:03d}"
        else:
            season_text = f"S{season:02d}" if season is not None else "Episodes"
        lines.append(f"» <b>SEASON:</b> <code>{html.escape(season_text)}</code>")

    lines.extend([
        f"» <b>QUALITY:</b> <code>{html.escape(quality_str)}</code>",
        f"» <b>AUDIO:</b> <code>{html.escape(audio_str)}</code>",
        f"» <b>SUBTITLES:</b> <code>{html.escape(subtitle_str)}</code>",
    ])
    for note in audio_missing:
        lines.append(f"» <b>NOTE:</b> <code>{html.escape(note)}</code>")
    lines.append(
        "<blockquote>⚡︎ <b>POWERED BY:</b> <a href='https://t.me/CinemaRoom'><b>CINEMAROOM</b></a></blockquote>"
    )
    return "\n\n".join(lines)


async def _resolve_button_url(bot_username: str, fid: str, target_channel=None) -> str:
    direct_url = f"https://telegram.dog/{bot_username}?start=files_{fid}"
    if not IS_SHORTNER:
        return direct_url
    try:
        chat_ref = target_channel if target_channel is not None else (temp.ME or 0)
        short_url = await get_shortlink(chat_ref, direct_url)
        return short_url or direct_url
    except Exception as e:
        logger.warning(f"[AUTO-POST] Shortener failed for {fid}, falling back to direct link: {e}")
        return direct_url


async def _make_post_file_button(label: str, bot_username: str, fid: str, target_channel=None) -> InlineKeyboardButton:
    if not BUTTON_LINKS_VISIBLE:
        return InlineKeyboardButton(label, callback_data=f"cbpost#{fid}")
    url = await _resolve_button_url(bot_username, fid, target_channel=target_channel)
    return InlineKeyboardButton(label, url=url)


async def _build_autopost_buttons(items: list, target_channel=None) -> InlineKeyboardMarkup:
    bot_username = temp.U_NAME or "ProFilesDumpBot"
    backup_url = (
        BACKUP_CHANNEL
        if str(BACKUP_CHANNEL).startswith("http")
        else f"https://t.me/{str(BACKUP_CHANNEL).lstrip('@')}"
    )

    first = items[0]
    rows = []

    if first['type'] == 'series':
        ep_buckets = {}
        pack_items = []
        for it in items:
            fid = it.get('file_id')
            if not fid:
                continue
            season = it.get('season')
            ep = it.get('ep_start')
            if ep is not None:
                end_ep = int(it.get('ep_end') or ep)
                for ep_num in range(int(ep), end_ep + 1):
                    ep_buckets.setdefault((season, ep_num), []).append(it)
            else:
                pack_items.append(it)

        ep_map = {}
        for season_ep, bucket in ep_buckets.items():
            labeled = _assign_unique_variant_labels(bucket)
            ep_map[season_ep] = {q_lbl: item['file_id'] for q_lbl, item in labeled}

        quality_columns = sorted(
            {quality for variants in ep_map.values() for quality in variants},
            key=_quality_sort_key,
        )
        for season_ep in sorted(ep_map.keys()):
            season, ep = season_ep
            q_dict = ep_map[season_ep]
            ep_row = []
            for q in quality_columns:
                fid = q_dict.get(q)
                if not fid:
                    continue
                btn = await _make_post_file_button(
                    _unicode_bold_label(f"{('S'+format(season, '02d')) if season is not None else ''}E{format(ep, '02d' if season is not None else '03d')} {q}".strip()),
                    bot_username,
                    fid,
                    target_channel=target_channel,
                )
                ep_row.append(btn)
            if ep_row:
                rows.append(ep_row)

        if SEASON_PACK_BTN and pack_items:
            for q_lbl, it in _assign_unique_variant_labels(pack_items):
                season = it.get('season')
                fid = it['file_id']
                btn = await _make_post_file_button(
                    _unicode_bold_label(f"Full Season Pack ({('S'+format(season, '02d')) if season is not None else 'Episodes'} {q_lbl})"),
                    bot_username,
                    fid,
                    target_channel=target_channel,
                )
                rows.append([btn])

    else:
        labeled_movies = _assign_unique_variant_labels(items)
        labeled_movies.sort(key=lambda pair: _quality_sort_key(pair[0]))

        if len(labeled_movies) > 2:
            # Group by resolution tier (e.g. 480P, 720P, 1080P, 4K/2160P) so each
            # resolution gets its own clean row(s) with resolution + codec info.
            res_groups = {}
            res_order_keys = []
            for q_lbl, it in labeled_movies:
                m_res = RES_RE.search(q_lbl)
                res_key = m_res.group(1).upper() if m_res else q_lbl.upper()
                if res_key not in res_groups:
                    res_groups[res_key] = []
                    res_order_keys.append(res_key)
                res_groups[res_key].append((q_lbl, it))

            res_order_keys.sort(key=_quality_sort_key)
            for res_key in res_order_keys:
                group_pairs = res_groups[res_key]
                tier_row = []
                for q_lbl, it in group_pairs:
                    fid = it['file_id']
                    # Keep resolution + codec/bit/HDR info clean without bulky file-size clutter
                    clean_btn_lbl = re.sub(r'\s*\([^)]*\)|\s*#\d+$', '', q_lbl).strip() or q_lbl
                    btn = await _make_post_file_button(
                        _unicode_bold_label(clean_btn_lbl),
                        bot_username,
                        fid,
                        target_channel=target_channel,
                    )
                    tier_row.append(btn)
                    if len(tier_row) == 2:
                        rows.append(tier_row)
                        tier_row = []
                if tier_row:
                    rows.append(tier_row)
        else:
            q_row = []
            for q_lbl, it in labeled_movies:
                fid = it['file_id']
                btn = await _make_post_file_button(
                    _unicode_bold_label(q_lbl), bot_username, fid, target_channel=target_channel
                )
                q_row.append(btn)
                if len(q_row) == 2:
                    rows.append(q_row)
                    q_row = []
            if q_row:
                rows.append(q_row)

    rows.append([InlineKeyboardButton("ʙᴀᴄᴋ-ᴜᴘ ᴄʜᴀɴɴᴇʟ", url=backup_url)])
    return InlineKeyboardMarkup(rows)


async def get_active_autopost_channel():
    if temp.AUTOPOST_CHANNEL is None:
        temp.AUTOPOST_CHANNEL = await db.get_autopost_channel(AUTOPOST_CHANNEL)
    return temp.AUTOPOST_CHANNEL


async def _send_autopost_sticker(bot: Client, target_channel, protect_flag: bool = False):
    sticker_id = (getattr(temp, "AUTOPOST_STICKER_ID", None) or AUTOPOST_STICKER_ID or "").strip()
    if not sticker_id:
        return
    try:
        await bot.send_sticker(
            chat_id=target_channel,
            sticker=sticker_id,
            protect_content=protect_flag,
        )
    except FloodWait as e:
        await asyncio.sleep(getattr(e, "value", getattr(e, "x", 2)))
        try:
            await bot.send_sticker(
                chat_id=target_channel,
                sticker=sticker_id,
                protect_content=protect_flag,
            )
        except Exception as st_err:
            logger.warning("[AUTO-POST] Sticker retry failed: %s", st_err)
    except Exception as st_err:
        logger.warning("[AUTO-POST] Failed to send fixed sticker: %s", st_err)


async def _send_autopost_payload(bot: Client, target_channel, text: str, buttons: InlineKeyboardMarkup, poster_url=None):
    """
    Send each AutoPost as ONE Telegram message, followed immediately by a fixed sticker if configured.
    """
    protect_flag = bool(getattr(temp, "AUTO_POST_PROTECT", AUTOPOST_PROTECT))
    can_caption_photo = bool(poster_url) and len(text or "") <= 1024

    if can_caption_photo:
        try:
            if hasattr(poster_url, "seek"):
                poster_url.seek(0)
            await bot.send_photo(
                chat_id=target_channel,
                photo=poster_url,
                caption=text,
                reply_markup=buttons,
                parse_mode=enums.ParseMode.HTML,
                protect_content=protect_flag,
            )
            await _send_autopost_sticker(bot, target_channel, protect_flag=protect_flag)
            return
        except FloodWait as e:
            await asyncio.sleep(getattr(e, "value", getattr(e, "x", 2)))
            try:
                if hasattr(poster_url, "seek"):
                    poster_url.seek(0)
                await bot.send_photo(
                    chat_id=target_channel,
                    photo=poster_url,
                    caption=text,
                    reply_markup=buttons,
                    parse_mode=enums.ParseMode.HTML,
                    protect_content=protect_flag,
                )
                await _send_autopost_sticker(bot, target_channel, protect_flag=protect_flag)
                return
            except Exception as photo_err:
                logger.warning("[AUTO-POST] Poster retry failed; sending one text post: %s", photo_err)
        except Exception as photo_err:
            logger.warning("[AUTO-POST] Poster send failed; sending one text post: %s", photo_err)
    elif poster_url:
        logger.info("[AUTO-POST] Full MediaInfo exceeds Telegram photo-caption limit; sending one complete text post.")

    try:
        await bot.send_message(
            chat_id=target_channel,
            text=text,
            reply_markup=buttons,
            parse_mode=enums.ParseMode.HTML,
            disable_web_page_preview=True,
            protect_content=protect_flag,
        )
        await _send_autopost_sticker(bot, target_channel, protect_flag=protect_flag)
    except FloodWait as e:
        await asyncio.sleep(getattr(e, "value", getattr(e, "x", 2)))
        await bot.send_message(
            chat_id=target_channel,
            text=text,
            reply_markup=buttons,
            parse_mode=enums.ParseMode.HTML,
            disable_web_page_preview=True,
            protect_content=protect_flag,
        )
        await _send_autopost_sticker(bot, target_channel, protect_flag=protect_flag)


async def _send_pending_autopost_group(bot: Client, group_key: str):
    items = _PENDING_POSTS.pop(group_key, [])
    _PENDING_TASKS.pop(group_key, None)
    if not items or not temp.AUTO_POST:
        return

    target_channel = await get_active_autopost_channel()
    if not target_channel:
        return

    first = items[0]
    text = _format_autopost_message(items)
    buttons = await _build_autopost_buttons(items, target_channel=target_channel)

    poster_url = None
    if AUTOPOST_POSTER:
        try:
            poster_url = await fetch_media_poster(
                title=first.get('search_title') or first['title'],
                year=first.get('year'),
                media_type=first.get('type'),
            )
        except Exception as e:
            logger.warning("[AUTO-POST] Poster lookup error for %s: %s", first.get('title'), e)

    try:
        await _send_autopost_payload(bot, target_channel, text, buttons, poster_url=poster_url)
        logger.info("[AUTO-POST] Sent grouped update for %s (%s files)", first.get('title'), len(items))
    except Exception as e:
        logger.error("[AUTO-POST] Failed to send message to %s: %s", target_channel, e)


async def _flush_autopost(bot: Client, group_key: str):
    try:
        await asyncio.sleep(_DEBOUNCE_SECONDS)
        await _send_pending_autopost_group(bot, group_key)
    except asyncio.CancelledError:
        pass


async def flush_pending_autopost(bot: Client):
    """Flush all queued groups immediately after a channel-indexing run completes."""
    keys = list(_PENDING_POSTS.keys())
    for key in keys:
        task = _PENDING_TASKS.get(key)
        if task and not task.done():
            task.cancel()
        await _send_pending_autopost_group(bot, key)


async def queue_autopost_file(bot: Client, raw_filename: str, raw_caption: str = '', file_id: str = '', metadata_text: str = '', source_message=None, defer: bool = False):
    """Queue a newly indexed file; all technical details come from FFprobe, never its caption."""
    if not temp.AUTO_POST or not raw_filename:
        return
    target_channel = await get_active_autopost_channel()
    if not target_channel:
        return

    msg_file_size = 0
    if source_message is not None:
        media_obj = (
            getattr(source_message, "document", None)
            or getattr(source_message, "video", None)
            or getattr(source_message, "audio", None)
        )
        msg_file_size = int(getattr(media_obj, "file_size", 0) or 0)

    parsed = parse_media_filename(raw_filename, '', file_id=file_id, metadata_text='', file_size=msg_file_size)

    mi_data = None
    if source_message is not None:
        try:
            async with _MEDIAINFO_SEMAPHORE:
                mi_data = await get_message_mediainfo(bot, source_message)
        except Exception as e:
            logger.warning("[AUTO-POST] FFprobe metadata extraction failed for %s: %s", raw_filename, e)

    if mi_data:
        parsed["mediainfo_info"] = mi_data
        parsed["quality"] = mi_data.get("quality") or parsed.get("quality") or "HD"
        parsed["btn_quality"] = (mi_data.get("quality") or parsed["quality"]).upper()
        if not parsed.get("file_size") and mi_data.get("file_size"):
            parsed["file_size"] = int(mi_data.get("file_size") or 0)
        parsed["audio_tracks"] = [
            str(x).split(" [", 1)[0].strip()
            for x in mi_data.get("audio_list", [])
            if str(x).split(" [", 1)[0].strip().lower() != "unknown"
        ]
        sub_items = [
            str(x).split(" [", 1)[0].strip()
            for x in mi_data.get("sub_list", [])
            if str(x).split(" [", 1)[0].strip().lower() != "unknown"
        ]
        parsed["subtitle_tag"] = (
            "MultiSub" if len(set(sub_items)) > 1
            else (sub_items[0] if sub_items else None)
        )
        parsed["mi_codec"] = mi_data.get("video_codec")
        parsed["mi_subs"] = mi_data.get("sub_summary") or "None"
    else:
        parsed["audio_tracks"] = []
        parsed["subtitle_tag"] = None
        parsed["mi_codec"] = None
        parsed["mi_subs"] = "None"

    key = parsed['key']
    bucket = _PENDING_POSTS.setdefault(key, [])
    fid = parsed.get('file_id')
    if not fid or not any(existing.get('file_id') == fid for existing in bucket):
        bucket.append(parsed)

    old_task = _PENDING_TASKS.get(key)
    if old_task and not old_task.done():
        old_task.cancel()

    if not defer:
        _PENDING_TASKS[key] = asyncio.create_task(_flush_autopost(bot, key))


def _parse_channel_id(raw_val: str):
    val = raw_val.strip()
    if val.lstrip("-").isdigit():
        num = int(val)
        if num > 0:
            num = int(f"-100{num}")
        return num
    return val


@Client.on_callback_query(filters.regex(r"^cbpost#"))
async def cbpost_deliver_file(client: Client, query: CallbackQuery):
    """Redirect user straight to Bot PM via start deep-link without pop-up alert."""
    _, file_id = query.data.split("#", 1)
    return await query.answer(
        url=f"https://t.me/{temp.U_NAME}?start=files_{file_id}"
    )


# ==============================================================================
# /creatpost — Interactive Post Builder from Existing Database Files
# ==============================================================================

def _build_draft_slots(parsed_items: list) -> list:
    """
    Build sorted button slots from parsed items matching AutoPost button labels
    while preserving every distinct file variant.
    Each slot: {'id': int, 'label': str, 'quality': str, 'item': dict, 'enabled': bool}
    """
    first = parsed_items[0]
    slots = []

    if first['type'] == 'series':
        season = first.get('season')
        ep_buckets = {}
        pack_items = []
        for it in parsed_items:
            fid = it.get('file_id')
            if not fid:
                continue
            ep = it.get('ep_start')
            if ep is not None:
                end_ep = int(it.get('ep_end') or ep)
                for ep_num in range(int(ep), end_ep + 1):
                    ep_buckets.setdefault(ep_num, []).append(it)
            else:
                pack_items.append(it)

        idx = 0
        for ep in sorted(ep_buckets.keys()):
            labeled = _assign_unique_variant_labels(ep_buckets[ep])
            labeled.sort(key=lambda pair: _quality_sort_key(pair[0]))
            for q_lbl, it in labeled:
                clean_q = re.sub(r'\s*\([^)]*\)|\s*#\d+$', '', q_lbl).strip() or q_lbl
                slots.append({
                    'id': idx,
                    'label': _unicode_bold_label(f"{('S'+format(season, '02d')) if season is not None else ''}E{format(ep, '02d' if season is not None else '03d')} {clean_q}".strip()),
                    'quality': q_lbl,
                    'item': it,
                    'enabled': True,
                })
                idx += 1

        if pack_items:
            labeled_packs = _assign_unique_variant_labels(pack_items)
            labeled_packs.sort(key=lambda pair: _quality_sort_key(pair[0]))
            for q_lbl, it in labeled_packs:
                clean_q = re.sub(r'\s*\([^)]*\)|\s*#\d+$', '', q_lbl).strip() or q_lbl
                slots.append({
                    'id': idx,
                    'label': _unicode_bold_label(f"Full Season Pack ({('S'+format(season, '02d')) if season is not None else 'Episodes'} {clean_q})"),
                    'quality': q_lbl,
                    'item': it,
                    'enabled': True,
                })
                idx += 1
    else:
        labeled_movies = _assign_unique_variant_labels(parsed_items)
        labeled_movies.sort(key=lambda pair: _quality_sort_key(pair[0]))
        use_clean_tier = len(labeled_movies) > 2

        for idx, (q_lbl, it) in enumerate(labeled_movies):
            btn_txt = re.sub(r'\s*\([^)]*\)|\s*#\d+$', '', q_lbl).strip() or q_lbl if use_clean_tier else q_lbl
            slots.append({
                'id': idx,
                'label': _unicode_bold_label(btn_txt),
                'quality': q_lbl,
                'item': it,
                'enabled': True,
            })

    return slots


def _render_creatpost_control_ui(draft_id: str) -> tuple[str, InlineKeyboardMarkup]:
    draft = _MANUAL_POST_DRAFTS[draft_id]
    slots = draft['slots']
    enabled_items = [s['item'] for s in slots if s['enabled']]
    preview_text = _format_autopost_message(enabled_items) if enabled_items else "<i>(Koi button selected nahi hai)</i>"

    ch_display = draft.get('target_title') or str(draft.get('target_channel') or 'Not Set')
    poster_status = "✅ Yes" if draft.get('use_poster') and draft.get('poster_url') else "❌ No"

    control_text = (
        f"🛠 <b>POST CREATOR PREVIEW</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"{preview_text}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Target Channel:</b> <code>{ch_display}</code>\n"
        f"<b>Poster Image:</b> {poster_status}\n"
        f"<b>Buttons ({len(enabled_items)}/{len(slots)} active):</b> Neeche click karke Add/Remove karein:"
    )

    rows = []
    toggle_row = []
    for s in slots:
        mark = "✅" if s['enabled'] else "❌"
        toggle_row.append(
            InlineKeyboardButton(f"{mark} {s['label']}", callback_data=f"cp_tog#{draft_id}#{s['id']}")
        )
        if len(toggle_row) == 2:
            rows.append(toggle_row)
            toggle_row = []
    if toggle_row:
        rows.append(toggle_row)

    distinct_quals = sorted({s['quality'] for s in slots}, key=_quality_sort_key)
    if len(distinct_quals) > 1:
        q_bulk_row = []
        for q in distinct_quals:
            any_on = any(s['enabled'] and s['quality'] == q for s in slots)
            q_mark = "✅" if any_on else "➕"
            q_bulk_row.append(
                InlineKeyboardButton(f"{q_mark} All {q}", callback_data=f"cp_qall#{draft_id}#{q}")
            )
            if len(q_bulk_row) == 3:
                rows.append(q_bulk_row)
                q_bulk_row = []
        if q_bulk_row:
            rows.append(q_bulk_row)

    rows.append([
        InlineKeyboardButton("Select Channel", callback_data=f"cp_chmenu#{draft_id}"),
        InlineKeyboardButton(
            "Poster: ON" if draft.get('use_poster') else "Poster: OFF",
            callback_data=f"cp_poster#{draft_id}",
        ),
    ])

    rows.append([
        InlineKeyboardButton("SEND POST", callback_data=f"cp_send#{draft_id}"),
        InlineKeyboardButton("CANCEL", callback_data=f"cp_cancel#{draft_id}"),
    ])

    return control_text, InlineKeyboardMarkup(rows)


@Client.on_message(filters.command(["creatpost", "createpost"]) & filters.user(ADMINS))
async def create_manual_post_cmd(bot: Client, message):
    """Build an interactive post (poster + quality/episode buttons) from existing DB files."""
    if len(message.command) < 2:
        return await message.reply(
            "<b>Usage:</b>\n"
            "• <code>/creatpost Mobland S02</code>\n"
            "• <code>/creatpost Colony 2026</code>\n\n"
            "Isse database ki available qualities/episodes ke buttons + poster ke saath preview banega."
        )

    raw_query = message.text.split(None, 1)[1].strip()
    sts = await message.reply(f"🔍 Searching database for <code>{raw_query}</code>...")

    season_match = SEASON_ONLY_RE.search(raw_query)
    target_season = int(season_match.group(1) or season_match.group(2)) if season_match else None
    title_query = SEASON_ONLY_RE.sub("", raw_query).strip() if season_match else raw_query
    title_query = re.sub(r'\s+', ' ', title_query).strip() or raw_query

    db_filter = _build_regex_filter(title_query)
    if not db_filter:
        return await sts.edit("❌ Invalid search query.")

    cursor = Media.collection.find(db_filter).limit(300)
    docs = await cursor.to_list(length=300)
    if not docs:
        return await sts.edit(f"❌ Database mein <code>{raw_query}</code> ke liye koi file nahi mili.")

    parsed_items = []
    for d in docs:
        p = parse_media_filename(
            d.get('file_name', ''),
            d.get('caption', ''),
            file_id=str(d['_id']),
            file_size=d.get('file_size', 0),
        )
        if target_season is not None:
            if p['type'] != 'series' or p.get('season') != target_season:
                continue
        parsed_items.append(p)

    if not parsed_items:
        return await sts.edit(
            f"❌ <code>{title_query}</code> ke Season {target_season:02d} ki koi file database mein nahi mili."
        )

    if target_season is None:
        series_items = [x for x in parsed_items if x['type'] == 'series']
        movie_items = [x for x in parsed_items if x['type'] == 'movie']
        if len(series_items) > len(movie_items):
            parsed_items = series_items
        elif movie_items:
            parsed_items = movie_items

    slots = _build_draft_slots(parsed_items)
    if not slots:
        return await sts.edit("❌ Valid quality/episode buttons generate nahi ho paaye.")

    first = parsed_items[0]
    default_ch = await get_active_autopost_channel()
    default_title = str(default_ch) if default_ch else "Not Set"
    if default_ch:
        try:
            chat_obj = await bot.get_chat(default_ch)
            default_title = f"{chat_obj.title} ({chat_obj.id})"
        except Exception:
            pass

    poster_url = None
    try:
        poster_url = await fetch_media_poster(
            title=first.get('search_title') or first['title'],
            year=first.get('year'),
            media_type=first.get('type'),
        )
    except Exception as e:
        logger.warning(f"[CREATPOST] Poster lookup failed: {e}")

    draft_id = uuid.uuid4().hex[:8]
    _MANUAL_POST_DRAFTS[draft_id] = {
        'owner_id': message.from_user.id,
        'slots': slots,
        'target_channel': default_ch,
        'target_title': default_title,
        'poster_url': poster_url,
        'use_poster': bool(poster_url),
    }

    text, markup = _render_creatpost_control_ui(draft_id)
    await sts.delete()
    if poster_url:
        try:
            if hasattr(poster_url, "seek"):
                poster_url.seek(0)
            await message.reply_photo(
                photo=poster_url,
                caption=text[:1024],
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
            )
            return
        except Exception as e:
            logger.warning(f"[CREATPOST] Preview photo failed, sending text preview: {e}")

    await message.reply_text(
        text=text,
        reply_markup=markup,
        parse_mode=enums.ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def _update_creatpost_preview_msg(message, draft_id: str):
    text, markup = _render_creatpost_control_ui(draft_id)
    try:
        if message.photo:
            await message.edit_caption(
                caption=text[:1024],
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
            )
        else:
            await message.edit_text(
                text=text,
                reply_markup=markup,
                parse_mode=enums.ParseMode.HTML,
                disable_web_page_preview=True,
            )
    except MessageNotModified:
        pass


@Client.on_callback_query(filters.regex(r"^cp_"))
async def creatpost_callbacks(bot: Client, query: CallbackQuery):
    parts = query.data.split("#")
    action = parts[0]
    draft_id = parts[1] if len(parts) > 1 else ""
    draft = _MANUAL_POST_DRAFTS.get(draft_id)

    if not draft:
        return await query.answer("⚠️ Ye post draft expire ho chuka hai. Dobara /creatpost chalayein.", show_alert=True)
    if query.from_user.id != draft['owner_id'] and query.from_user.id not in ADMINS:
        return await query.answer("⚠️ Sirf post creator hi isse edit kar sakta hai.", show_alert=True)

    if action == "cp_tog":
        slot_id = int(parts[2])
        for s in draft['slots']:
            if s['id'] == slot_id:
                s['enabled'] = not s['enabled']
                break
        await query.answer("Updated!")
        await _update_creatpost_preview_msg(query.message, draft_id)

    elif action == "cp_qall":
        target_q = parts[2]
        any_on = any(s['enabled'] and s['quality'] == target_q for s in draft['slots'])
        new_val = not any_on
        for s in draft['slots']:
            if s['quality'] == target_q:
                s['enabled'] = new_val
        await query.answer(f"{target_q}: {'Added' if new_val else 'Removed'}")
        await _update_creatpost_preview_msg(query.message, draft_id)

    elif action == "cp_poster":
        if not draft.get('poster_url'):
            return await query.answer("❌ Is title ka poster available nahi hai.", show_alert=True)
        draft['use_poster'] = not draft.get('use_poster', False)
        await query.answer(f"Poster {'ON' if draft['use_poster'] else 'OFF'}")
        await _update_creatpost_preview_msg(query.message, draft_id)

    elif action == "cp_chmenu":
        ch_rows = []
        active_ap = await get_active_autopost_channel()
        candidates = []
        if active_ap:
            candidates.append(active_ap)
        if AUTOPOST_CHANNEL and AUTOPOST_CHANNEL not in candidates:
            candidates.append(AUTOPOST_CHANNEL)
        for ch in candidates:
            try:
                c_obj = await bot.get_chat(ch)
                c_label = f"📢 {c_obj.title}"
            except Exception:
                c_label = f"📢 {ch}"
            ch_rows.append([InlineKeyboardButton(c_label, callback_data=f"cp_setch#{draft_id}#{ch}")])

        ch_rows.append([InlineKeyboardButton("✍️ Enter Custom Channel ID / @username", callback_data=f"cp_askch#{draft_id}")])
        ch_rows.append([InlineKeyboardButton("🔙 Back to Preview", callback_data=f"cp_back#{draft_id}")])

        menu_txt = (
            "📢 <b>Select Destination Channel:</b>\n"
            "Neeche list se channel chunein ya custom Channel ID / @username enter karein:"
        )
        if query.message.photo:
            await query.message.edit_caption(menu_txt, reply_markup=InlineKeyboardMarkup(ch_rows), parse_mode=enums.ParseMode.HTML)
        else:
            await query.message.edit_text(menu_txt, reply_markup=InlineKeyboardMarkup(ch_rows), parse_mode=enums.ParseMode.HTML)
        await query.answer()

    elif action == "cp_setch":
        raw_ch = parts[2]
        ch_val = _parse_channel_id(raw_ch)
        try:
            c_obj = await bot.get_chat(ch_val)
            draft['target_channel'] = c_obj.id
            draft['target_title'] = f"{c_obj.title} ({c_obj.id})"
        except Exception as e:
            return await query.answer(f"❌ Channel access error: {e}", show_alert=True)
        await query.answer("✅ Channel selected!")
        await _update_creatpost_preview_msg(query.message, draft_id)

    elif action == "cp_askch":
        _AWAITING_CHANNEL_INPUT[query.from_user.id] = (draft_id, query.message)
        await query.answer("Channel ID ya @username chat mein bhejein.", show_alert=False)
        await query.message.reply(
            "✍️ Apna target <b>Channel ID</b> (e.g. <code>-1001234567890</code>) ya <code>@username</code> bhejein (ya channel se koi message forward karein):"
        )

    elif action == "cp_back":
        await query.answer()
        await _update_creatpost_preview_msg(query.message, draft_id)

    elif action == "cp_cancel":
        _MANUAL_POST_DRAFTS.pop(draft_id, None)
        _AWAITING_CHANNEL_INPUT.pop(query.from_user.id, None)
        await query.answer("Cancelled.")
        try:
            await query.message.delete()
        except Exception:
            pass

    elif action == "cp_send":
        target_ch = draft.get('target_channel')
        if not target_ch:
            return await query.answer("⚠️ Pehle 'Select Channel' se destination channel chunein!", show_alert=True)

        enabled_items = [s['item'] for s in draft['slots'] if s['enabled']]
        if not enabled_items:
            return await query.answer("⚠️ Kam se kam ek button select karein!", show_alert=True)

        await query.answer("🚀 Sending post to channel...")
        post_text = _format_autopost_message(enabled_items)
        post_buttons = await _build_autopost_buttons(enabled_items, target_channel=target_ch)
        poster_to_send = draft.get('poster_url') if draft.get('use_poster') else None

        try:
            await _send_autopost_payload(bot, target_ch, post_text, post_buttons, poster_url=poster_to_send)
        except Exception as e:
            return await query.message.reply(f"❌ Post send karne mein error aaya:\n<code>{e}</code>")

        _MANUAL_POST_DRAFTS.pop(draft_id, None)
        _AWAITING_CHANNEL_INPUT.pop(query.from_user.id, None)
        done_txt = f"✅ <b>Post successfully sent to:</b> <code>{draft.get('target_title')}</code>"
        try:
            if query.message.photo:
                await query.message.edit_caption(done_txt, parse_mode=enums.ParseMode.HTML)
            else:
                await query.message.edit_text(done_txt, parse_mode=enums.ParseMode.HTML)
        except Exception:
            await query.message.reply(done_txt)


@Client.on_message(filters.private & filters.user(ADMINS) & ~filters.command(["start", "creatpost", "createpost", "autopost", "setautopost", "autopostprotect", "setpoststicker"]), group=-1)
async def capture_custom_channel_for_creatpost(bot: Client, message):
    pending = _AWAITING_CHANNEL_INPUT.get(message.from_user.id)
    if not pending:
        return
    draft_id, preview_msg = pending
    draft = _MANUAL_POST_DRAFTS.get(draft_id)
    if not draft:
        _AWAITING_CHANNEL_INPUT.pop(message.from_user.id, None)
        return

    target = None
    if getattr(message, "forward_from_chat", None):
        target = message.forward_from_chat.id
    elif message.text:
        target = _parse_channel_id(message.text.strip())

    if not target:
        return

    try:
        chat_obj = await bot.get_chat(target)
        draft['target_channel'] = chat_obj.id
        draft['target_title'] = f"{chat_obj.title} ({chat_obj.id})"
    except Exception as e:
        await message.reply(f"❌ Channel access nahi ho paaya: <code>{e}</code>\nBot ko channel mein Admin banakar dobara bhejein.")
        message.stop_propagation()
        return

    _AWAITING_CHANNEL_INPUT.pop(message.from_user.id, None)
    await message.reply(f"✅ Channel set: <b>{chat_obj.title}</b>")
    await _update_creatpost_preview_msg(preview_msg, draft_id)
    message.stop_propagation()


@Client.on_message(filters.command("setautopost") & filters.user(ADMINS))
async def set_autopost_channel_cmd(bot, message):
    """Set AUTOPOST_CHANNEL live without restarting the bot."""
    target = None
    if len(message.command) > 1:
        target = _parse_channel_id(message.command[1])
    elif message.reply_to_message:
        fwd_chat = getattr(message.reply_to_message, "forward_from_chat", None)
        if fwd_chat:
            target = fwd_chat.id

    if not target:
        return await message.reply(
            "<b>Usage:</b>\n"
            "• <code>/setautopost -1001234567890</code>\n"
            "• <code>/setautopost @channelusername</code>\n"
            "• Ya channel ke kisi forwarded message par reply karke <code>/setautopost</code> bhejein."
        )

    try:
        chat = await bot.get_chat(target)
        title = chat.title or str(chat.id)
        target_id = chat.id
    except Exception as e:
        return await message.reply(
            f"❌ Channel access nahi ho pa raha (<code>{target}</code>).\n"
            f"Ensure karein ki bot us channel mein <b>Admin</b> hai.\n<code>{e}</code>"
        )

    await db.set_autopost_channel(target_id)
    temp.AUTOPOST_CHANNEL = target_id
    await message.reply(
        f"✅ <b>Auto-Post Channel Updated (Live)</b>\n"
        f"• <b>Channel:</b> {title}\n"
        f"• <b>ID:</b> <code>{target_id}</code>"
    )


@Client.on_message(filters.command("autopost") & filters.user(ADMINS))
async def toggle_autopost_cmd(bot, message):
    """Toggle or check auto-post feature live."""
    if len(message.command) > 1:
        arg = message.command[1].strip().lower()
        if arg in ("on", "enable", "true", "1"):
            new_state = True
        elif arg in ("off", "disable", "false", "0"):
            new_state = False
        elif arg == "status":
            ch = await get_active_autopost_channel()
            state_str = "✅ ON" if temp.AUTO_POST else "❌ OFF"
            prot_str = "🔒 ON (Forward Restricted)" if getattr(temp, "AUTO_POST_PROTECT", AUTOPOST_PROTECT) else "🔓 OFF (Forward Allowed)"
            return await message.reply(
                f"<b>Auto-Post Status:</b> {state_str}\n"
                f"<b>Auto-Post Channel:</b> <code>{ch or 'Not Set'}</code>\n"
                f"<b>Poster Mode:</b> {'✅ Enabled' if AUTOPOST_POSTER else '❌ Disabled'}\n"
                f"<b>Forward Protection:</b> {prot_str}"
            )
        else:
            return await message.reply(
                "<b>Usage:</b>\n"
                "• <code>/autopost</code> — Toggle ON/OFF\n"
                "• <code>/autopost on</code> / <code>off</code> / <code>status</code>\n"
                "• <code>/setautopost &lt;channel_id&gt;</code>"
            )
    else:
        new_state = not temp.AUTO_POST

    temp.AUTO_POST = new_state
    await db.set_bot_setting("auto_post", new_state)
    state_str = "✅ <b>ENABLED (ON)</b>" if new_state else "❌ <b>DISABLED (OFF)</b>"
    await message.reply(f"Auto-Post ab {state_str} hai.")


@Client.on_message(filters.command("autopostprotect") & filters.user(ADMINS))
async def toggle_autopost_protect_cmd(bot, message):
    """Toggle or set forward/save restriction for Auto-Post channel messages live."""
    current = bool(getattr(temp, "AUTO_POST_PROTECT", AUTOPOST_PROTECT))
    if len(message.command) > 1:
        arg = message.command[1].strip().lower()
        if arg in ("on", "enable", "true", "1"):
            new_state = True
        elif arg in ("off", "disable", "false", "0"):
            new_state = False
        elif arg == "status":
            state_str = "🔒 ON (Forward Restricted)" if current else "🔓 OFF (Forward Allowed)"
            return await message.reply(f"<b>Auto-Post Forward Protection:</b> {state_str}")
        else:
            return await message.reply(
                "<b>Usage:</b>\n"
                "• <code>/autopostprotect</code> — Toggle ON/OFF\n"
                "• <code>/autopostprotect on</code> — Enable forward restriction\n"
                "• <code>/autopostprotect off</code> — Allow forwarding/saving\n"
                "• <code>/autopostprotect status</code> — Check current status"
            )
    else:
        new_state = not current

    temp.AUTO_POST_PROTECT = new_state
    await db.set_bot_setting("auto_post_protect", new_state)
    state_str = "🔒 <b>ON (Forward Restricted)</b>" if new_state else "🔓 <b>OFF (Forward Allowed)</b>"
    await message.reply(f"Auto-Post Channel Forward Protection ab {state_str} hai.")

@Client.on_message(filters.command("setpoststicker") & filters.user(ADMINS))
async def set_autopost_sticker_cmd(bot, message):
    """Reply to a sticker with /setpoststicker (or pass file_id / off) to set the post-end sticker live."""
    sticker_id = None
    if message.reply_to_message and getattr(message.reply_to_message, "sticker", None):
        sticker_id = message.reply_to_message.sticker.file_id
    elif len(message.command) > 1:
        arg = message.command[1].strip()
        if arg.lower() in ("off", "none", "disable", "0"):
            temp.AUTOPOST_STICKER_ID = ""
            await db.set_bot_setting("autopost_sticker_id", "")
            return await message.reply("❌ Auto-Post fixed sticker <b>OFF</b> kar diya gaya hai.")
        sticker_id = arg

    if not sticker_id:
        cur = getattr(temp, "AUTOPOST_STICKER_ID", None) or AUTOPOST_STICKER_ID or "Not Set"
        return await message.reply(
            "<b>Usage:</b>\n"
            "• Apne sticker par reply karke <code>/setpoststicker</code> bhejein\n"
            "• Ya <code>/setpoststicker &lt;sticker_file_id&gt;</code>\n"
            "• Band karne ke liye: <code>/setpoststicker off</code>\n\n"
            f"<b>Current Sticker ID:</b> <code>{cur}</code>"
        )

    temp.AUTOPOST_STICKER_ID = sticker_id
    await db.set_bot_setting("autopost_sticker_id", sticker_id)
    await message.reply(f"✅ <b>Auto-Post Fixed Sticker Updated!</b>\n<code>{sticker_id}</code>")
