import os
import re
import json
import html
import asyncio
import tempfile
import aiohttp
from pyrogram import Client, filters, enums
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from database.ia_filterdb import get_file_details

LANG_NORMALIZE = {
    "eng": "English", "en": "English", "english": "English",
    "hin": "Hindi", "hi": "Hindi", "hindi": "Hindi",
    "jpn": "Japanese", "ja": "Japanese", "jap": "Japanese", "japanese": "Japanese",
    "kor": "Korean", "ko": "Korean", "korean": "Korean",
    "tam": "Tamil", "ta": "Tamil", "tamil": "Tamil",
    "tel": "Telugu", "te": "Telugu", "telugu": "Telugu",
    "mal": "Malayalam", "ml": "Malayalam", "malayalam": "Malayalam",
    "kan": "Kannada", "kn": "Kannada", "kannada": "Kannada",
    "ben": "Bengali", "bn": "Bengali", "bengali": "Bengali",
    "mar": "Marathi", "mr": "Marathi", "marathi": "Marathi",
    "guj": "Gujarati", "gu": "Gujarati", "gujarati": "Gujarati",
    "pan": "Punjabi", "pun": "Punjabi", "pa": "Punjabi", "punjabi": "Punjabi",
    "spa": "Spanish", "es": "Spanish", "spanish": "Spanish",
    "fre": "French", "fra": "French", "fr": "French", "french": "French",
    "ger": "German", "deu": "German", "de": "German", "german": "German",
    "chi": "Chinese", "zho": "Chinese", "zh": "Chinese", "chinese": "Chinese",
    "rus": "Russian", "ru": "Russian", "russian": "Russian",
    "ara": "Arabic", "ar": "Arabic", "arabic": "Arabic",
    "und": "Unknown", "": "Unknown",
}

AUDIO_NAME_PATTERNS = [
    (r"(?:^|[^a-z0-9])(?:hindi|hin|hi)(?:$|[^a-z0-9])", "Hindi"),
    (r"(?:^|[^a-z0-9])(?:english|eng|en)(?:$|[^a-z0-9])", "English"),
    (r"(?:^|[^a-z0-9])(?:japanese|jap|jpn|ja)(?:$|[^a-z0-9])", "Japanese"),
    (r"(?:^|[^a-z0-9])(?:korean|kor|ko)(?:$|[^a-z0-9])", "Korean"),
    (r"(?:^|[^a-z0-9])(?:tamil|tam|ta)(?:$|[^a-z0-9])", "Tamil"),
    (r"(?:^|[^a-z0-9])(?:telugu|tel|te)(?:$|[^a-z0-9])", "Telugu"),
    (r"(?:^|[^a-z0-9])(?:malayalam|mal|ml)(?:$|[^a-z0-9])", "Malayalam"),
    (r"(?:^|[^a-z0-9])(?:kannada|kan|kn)(?:$|[^a-z0-9])", "Kannada"),
    (r"(?:^|[^a-z0-9])(?:punjabi|pun|pa)(?:$|[^a-z0-9])", "Punjabi"),
    (r"(?:^|[^a-z0-9])(?:bengali|ben|bn)(?:$|[^a-z0-9])", "Bengali"),
    (r"(?:^|[^a-z0-9])(?:marathi|mar|mr)(?:$|[^a-z0-9])", "Marathi"),
    (r"(?:^|[^a-z0-9])(?:gujarati|guj|gu)(?:$|[^a-z0-9])", "Gujarati"),
    (r"(?:^|[^a-z0-9])(?:spanish|spa|es)(?:$|[^a-z0-9])", "Spanish"),
    (r"(?:^|[^a-z0-9])(?:french|fre|fra|fr)(?:$|[^a-z0-9])", "French"),
    (r"(?:^|[^a-z0-9])(?:german|ger|deu|de)(?:$|[^a-z0-9])", "German"),
    (r"(?:^|[^a-z0-9])(?:chinese|chi|zho|mandarin|zh)(?:$|[^a-z0-9])", "Chinese"),
    (r"(?:^|[^a-z0-9])(?:russian|rus|ru)(?:$|[^a-z0-9])", "Russian"),
    (r"(?:^|[^a-z0-9])(?:arabic|ara|ar)(?:$|[^a-z0-9])", "Arabic"),
]

_NOISE_TAG_RE = re.compile(
    r"(?:https?://\S+|t\.me/\S+|@\S+|\b[a-z0-9\-]+\.(?:fi|com|net|org|in|io|me|tv|cc|to|xyz|site|info|co)\b)",
    re.IGNORECASE,
)


def _clean_track_label_text(val: str) -> str:
    txt = str(val or "")
    txt = _NOISE_TAG_RE.sub(" ", txt)
    txt = re.sub(r"[_\-.]+", " ", txt)
    return txt


def _normalize_lang(code_or_name: str) -> str:
    val = (code_or_name or "").strip()
    low = val.lower()
    if low in LANG_NORMALIZE:
        return LANG_NORMALIZE[low]
    cleaned = _clean_track_label_text(low)
    for pat, label in AUDIO_NAME_PATTERNS:
        if re.search(pat, cleaned, re.I):
            return label
    return val.upper() if val else "Unknown"


def _fmt_size(num_bytes: int) -> str:
    if not num_bytes or num_bytes <= 0:
        return "Unknown"
    size = float(num_bytes)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} PB"


def _fmt_duration(sec: float) -> str:
    if not sec or sec <= 0:
        return "Unknown"
    total = int(round(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m {s}s" if h else f"{m}m {s}s"


def _quality_from_dims(w: int, h: int) -> str:
    if h >= 2100 or w >= 3800:
        return "2160p"
    if h >= 1400 or w >= 2500:
        return "1440p"
    if h >= 1000 or w >= 1900:
        return "1080p"
    if h >= 700 or w >= 1200:
        return "720p"
    if h >= 480:
        return "480p"
    return f"{h}p" if h else ""


def _clean_title_from_filename(name: str) -> str:
    base = os.path.splitext(name or "Media")[0]
    cleaned = re.sub(r"[._]+", " ", base)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or name or "Media"


def _infer_tracks_from_filename(file_name: str) -> tuple[list, list]:
    name = _clean_track_label_text(file_name or "")
    audios = []
    for pat, label in AUDIO_NAME_PATTERNS:
        if re.search(pat, name, re.I) and label not in audios:
            audios.append(label)
    subs = []
    if re.search(r"\bmsubs?\b|\bmulti[\s\-]*subs?\b", name, re.I):
        subs.append("MultiSub")
    elif re.search(r"\besubs?\b|\beng[\s\-]*subs?\b|\benglish[\s\-]*subs?\b", name, re.I):
        subs.append("English Sub")
    return audios, subs


async def probe_media_file(file_path: str) -> dict:
    cmd = [
        "ffprobe",
        "-v", "quiet",
        "-analyzeduration", "100M",
        "-probesize", "100M",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        file_path,
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, _ = await proc.communicate()
        if proc.returncode != 0 or not out:
            return {}
        return json.loads(out.decode("utf-8", errors="ignore"))
    except Exception:
        return {}


def parse_mediainfo(probe: dict, file_name: str = "Media", file_size: int = 0, original_file_size: int = 0) -> dict:
    fmt = probe.get("format", {}) if isinstance(probe, dict) else {}
    streams = probe.get("streams", []) if isinstance(probe, dict) else []
    tags = fmt.get("tags", {}) or {}

    raw_title = tags.get("title") or tags.get("TITLE")
    clean_file_title = _clean_title_from_filename(file_name)
    title = (raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else clean_file_title)

    container = fmt.get("format_long_name") or fmt.get("format_name") or os.path.splitext(file_name or "")[1].lstrip(".").upper() or "Unknown"
    duration = float(fmt.get("duration") or 0.0)

    true_size = int(original_file_size or file_size or 0)
    if true_size <= 0 and str(fmt.get("size", "")).isdigit():
        true_size = int(fmt.get("size"))

    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    s_streams = [s for s in streams if s.get("codec_type") == "subtitle"]

    v0 = v_streams[0] if v_streams else {}
    w = int(v0.get("width") or 0)
    h = int(v0.get("height") or 0)
    vcodec = (v0.get("codec_name") or "").upper()
    if not vcodec:
        if re.search(r"\b(?:hevc|x265|h\.?265|10bit)\b", file_name or "", re.I):
            vcodec = "HEVC"
        elif re.search(r"\b(?:x264|h\.?264|avc)\b", file_name or "", re.I):
            vcodec = "H264"
        else:
            vcodec = "Unknown"

    vprofile = v0.get("profile")
    vcodec_full = f"{vcodec} ({vprofile})" if vprofile and str(vprofile).lower() != "unknown" else vcodec

    quality_label = _quality_from_dims(w, h)
    if not quality_label:
        qm = re.search(r"\b(2160p|1440p|1080p|720p|480p|360p|4k|uhd|fhd|hd)\b", file_name or "", re.I)
        quality_label = qm.group(1).upper() if qm else "HD"

    audios = []
    for a in a_streams:
        acodec = (a.get("codec_name") or "Audio").upper()
        atags = a.get("tags") or {}
        raw_lang = atags.get("language") or atags.get("LANGUAGE") or ""
        track_title = atags.get("title") or atags.get("TITLE") or atags.get("name") or ""
        lang_label = _normalize_lang(raw_lang)
        if lang_label == "Unknown" and track_title:
            lang_label = _normalize_lang(track_title)
        ch = a.get("channels")
        ch_str = f" {ch}ch" if ch else ""
        title_str = f" - {track_title}" if track_title and lang_label.lower() not in track_title.lower() else ""
        audios.append(f"{lang_label} [{acodec}{ch_str}]{title_str}")

    subs = []
    for s in s_streams:
        scodec = (s.get("codec_name") or "Sub").upper()
        stags = s.get("tags") or {}
        raw_lang = stags.get("language") or stags.get("LANGUAGE") or ""
        stitle = stags.get("title") or stags.get("TITLE") or stags.get("name") or ""
        lang_label = _normalize_lang(raw_lang)
        if lang_label == "Unknown" and stitle:
            lang_label = _normalize_lang(stitle)
        extra = f" - {stitle}" if stitle and lang_label.lower() not in stitle.lower() else ""
        subs.append(f"{lang_label} [{scodec}]{extra}")

    fn_audios, fn_subs = _infer_tracks_from_filename(file_name)
    # Merge filename-detected languages when FFprobe streams are missing or tagged Unknown
    if not audios and fn_audios:
        audios = fn_audios
    elif fn_audios:
        known_langs = {
            _normalize_lang(x.split(" [", 1)[0].split(" - ", 1)[0]).lower()
            for x in audios
        }
        unknown_indices = [
            idx for idx, x in enumerate(audios)
            if x.lower().startswith("unknown")
        ]
        missing_fn_langs = [lang for lang in fn_audios if lang.lower() not in known_langs]
        for lang in missing_fn_langs:
            if unknown_indices:
                u_idx = unknown_indices.pop(0)
                audios[u_idx] = re.sub(r"^Unknown", lang, audios[u_idx], count=1, flags=re.IGNORECASE)
            elif len(audios) < len(fn_audios):
                audios.append(lang)

    if not subs and fn_subs:
        subs = fn_subs

    return {
        "title": title,
        "file_name": file_name or "Media",
        "container": container,
        "quality": quality_label,
        "resolution": f"{w}x{h}" if w and h else "Unknown",
        "video_codec": vcodec_full,
        "duration": _fmt_duration(duration),
        "size": _fmt_size(true_size),
        "audio_list": audios,
        "audio_summary": ", ".join(audios) if audios else "None",
        "sub_list": subs,
        "sub_summary": ", ".join(subs) if subs else "None",
    }


def format_mediainfo_message(info: dict) -> str:
    a_lines = "\n".join(f"• {html.escape(str(x))}" for x in info["audio_list"]) if info["audio_list"] else "• None"
    s_lines = "\n".join(f"• {html.escape(str(x))}" for x in info["sub_list"]) if info["sub_list"] else "• None"
    return (
        "🎬 <b>MediaInfo Details</b>\n\n"
        f"📌 <b>Title:</b> <code>{html.escape(str(info['title']))}</code>\n"
        f"📄 <b>File Name:</b> <code>{html.escape(str(info['file_name']))}</code>\n"
        f"📦 <b>Container:</b> <code>{html.escape(str(info['container']))}</code>\n"
        f"🎞 <b>Quality:</b> <code>{html.escape(str(info['quality']))}</code> (<code>{html.escape(str(info['resolution']))}</code>)\n"
        f"🎥 <b>Video Codec:</b> <code>{html.escape(str(info['video_codec']))}</code>\n"
        f"⏱ <b>Duration:</b> <code>{html.escape(str(info['duration']))}</code>\n"
        f"💾 <b>Size:</b> <code>{html.escape(str(info['size']))}</code>\n\n"
        f"🔊 <b>Audio Tracks:</b>\n{a_lines}\n\n"
        f"💬 <b>Subtitles:</b>\n{s_lines}"
    )


async def _upload_paste(content: str) -> str | None:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://nekobin.com/api/documents",
                data={"content": content},
                timeout=aiohttp.ClientTimeout(total=8),
            ) as resp:
                if resp.status in (200, 201):
                    data = await resp.json()
                    key = (data.get("result") or {}).get("key")
                    if key:
                        return f"https://nekobin.com/{key}"
    except Exception:
        pass
    return None


async def _extract_probe_file(client: Client, message, out_file: str, fsize: int) -> dict:
    max_bytes = 64 * 1024 * 1024
    try:
        if fsize and fsize <= max_bytes:
            await client.download_media(message, file_name=out_file)
        else:
            written = 0
            with open(out_file, "wb") as fp:
                async for chunk in client.stream_media(message, limit=64):
                    fp.write(chunk)
                    written += len(chunk)
                    if written >= max_bytes:
                        break
        if os.path.exists(out_file) and os.path.getsize(out_file) > 0:
            return await probe_media_file(out_file)
    except Exception:
        pass
    return {}


async def get_message_mediainfo(client: Client, message) -> dict:
    media = (
        getattr(message, "video", None)
        or getattr(message, "document", None)
        or getattr(message, "audio", None)
        or getattr(message, "animation", None)
    )
    fname = getattr(media, "file_name", None) or "media"
    orig_size = int(getattr(media, "file_size", 0) or 0)
    probe = {}

    if media is not None:
        with tempfile.TemporaryDirectory() as tmp:
            out_file = os.path.join(tmp, os.path.basename(fname) or "media.bin")
            probe = await _extract_probe_file(client, message, out_file, orig_size)

    info = parse_mediainfo(probe, file_name=fname, file_size=orig_size, original_file_size=orig_size)
    if media is not None:
        if info["resolution"] == "Unknown" and getattr(media, "width", 0) and getattr(media, "height", 0):
            w, h = media.width, media.height
            info["resolution"] = f"{w}x{h}"
            q = _quality_from_dims(w, h)
            if q:
                info["quality"] = q
        if info["duration"] == "Unknown" and getattr(media, "duration", 0):
            info["duration"] = _fmt_duration(media.duration)
    return info


@Client.on_callback_query(filters.regex(r"^mediainfo#"))
async def on_mediainfo_btn(client: Client, query):
    try:
        await query.answer("Reading MediaInfo...", show_alert=False)
    except Exception:
        pass

    _, fid = query.data.split("#", 1)
    msg = query.message
    target = msg.reply_to_message if msg and msg.reply_to_message else msg
    status = await msg.reply_text("🔍 <i>Analyzing media streams...</i>", quote=True, parse_mode=enums.ParseMode.HTML)

    try:
        if target and (
            getattr(target, "video", None)
            or getattr(target, "document", None)
            or getattr(target, "audio", None)
            or getattr(target, "animation", None)
        ):
            info = await get_message_mediainfo(client, target)
        else:
            details = await get_file_details(fid)
            if not details:
                return await status.edit_text("❌ File metadata not found.", parse_mode=enums.ParseMode.HTML)
            d = details[0]
            info = parse_mediainfo(
                {},
                file_name=getattr(d, "file_name", "Media") or "Media",
                file_size=int(getattr(d, "file_size", 0) or 0),
                original_file_size=int(getattr(d, "file_size", 0) or 0),
            )

        text = format_mediainfo_message(info)
        plain_dump = (
            f"Title: {info['title']}\n"
            f"File Name: {info['file_name']}\n"
            f"Container: {info['container']}\n"
            f"Quality: {info['quality']} ({info['resolution']})\n"
            f"Video Codec: {info['video_codec']}\n"
            f"Duration: {info['duration']}\n"
            f"Size: {info['size']}\n"
            f"Audio: {info['audio_summary']}\n"
            f"Subtitles: {info['sub_summary']}\n"
        )
        paste_url = await _upload_paste(plain_dump)
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("🌐 Web URL", url=paste_url)]]) if paste_url else None
        await status.edit_text(text, reply_markup=markup, parse_mode=enums.ParseMode.HTML)
    except Exception as e:
        await status.edit_text(f"❌ MediaInfo error: <code>{html.escape(str(e))}</code>", parse_mode=enums.ParseMode.HTML)


@Client.on_callback_query(filters.regex(r"^sample30#"))
async def on_sample30_btn(client: Client, query):
    try:
        await query.answer("Generating 30s sample video...", show_alert=False)
    except Exception:
        pass

    _, fid = query.data.split("#", 1)
    msg = query.message
    target = msg.reply_to_message if msg and msg.reply_to_message else msg
    status = await msg.reply_text("🎬 <i>Preparing 30-second sample video...</i>", quote=True, parse_mode=enums.ParseMode.HTML)

    source_msg = None
    fname = "sample_video.mp4"
    fsize = 0

    if target and (getattr(target, "video", None) or getattr(target, "document", None)):
        source_msg = target
        media = getattr(target, "video", None) or getattr(target, "document", None)
        fname = getattr(media, "file_name", None) or fname
        fsize = int(getattr(media, "file_size", 0) or 0)
    else:
        details = await get_file_details(fid)
        if details:
            d = details[0]
            fname = getattr(d, "file_name", None) or fname
            fsize = int(getattr(d, "file_size", 0) or 0)

    if source_msg is None:
        try:
            cached = await client.send_cached_media(
                chat_id=msg.chat.id,
                file_id=fid,
                caption="🎬 <i>Source media for 30s sample...</i>",
                parse_mode=enums.ParseMode.HTML,
            )
            source_msg = cached
        except Exception:
            pass

    if source_msg is None:
        return await status.edit_text("⚠️ Source video file not found for sample generation.", parse_mode=enums.ParseMode.HTML)

    with tempfile.TemporaryDirectory() as tmp:
        src_path = os.path.join(tmp, "source_media")
        out_path = os.path.join(tmp, "sample_30s.mp4")

        try:
            cap_bytes = min(fsize or 120 * 1024 * 1024, 120 * 1024 * 1024)
            written = 0
            with open(src_path, "wb") as fp:
                async for chunk in client.stream_media(source_msg, limit=120):
                    fp.write(chunk)
                    written += len(chunk)
                    if written >= cap_bytes:
                        break

            if not os.path.exists(src_path) or os.path.getsize(src_path) == 0:
                await client.download_media(source_msg, file_name=src_path)

            if not os.path.exists(src_path) or os.path.getsize(src_path) == 0:
                return await status.edit_text("❌ Could not read source video to generate sample.", parse_mode=enums.ParseMode.HTML)

            ffmpeg_cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel", "error",
                "-ss", "00:01:00",
                "-i", src_path,
                "-t", "30",
                "-map", "0:v:0?",
                "-map", "0:a?",
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "26",
                "-c:a", "aac",
                "-b:a", "128k",
                out_path,
            ]
            proc = await asyncio.create_subprocess_exec(
                *ffmpeg_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, err = await proc.communicate()

            if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
                fallback_cmd = [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel", "error",
                    "-i", src_path,
                    "-t", "30",
                    "-map", "0:v:0?",
                    "-map", "0:a?",
                    "-c:v", "libx264",
                    "-preset", "ultrafast",
                    "-crf", "26",
                    "-c:a", "aac",
                    "-b:a", "128k",
                    out_path,
                ]
                proc2 = await asyncio.create_subprocess_exec(
                    *fallback_cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                _, err = await proc2.communicate()

            if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
                return await status.edit_text(
                    f"❌ Sample generation failed: <code>{html.escape(err.decode('utf-8', 'ignore')[:200])}</code>",
                    parse_mode=enums.ParseMode.HTML,
                )

            await status.edit_text("📤 <i>Uploading 30-second sample video...</i>", parse_mode=enums.ParseMode.HTML)
            await msg.reply_video(
                video=out_path,
                caption=f"🎬 <b>30s Sample Video</b>\n📄 <code>{html.escape(str(fname))}</code>",
                duration=30,
                supports_streaming=True,
                quote=True,
                parse_mode=enums.ParseMode.HTML,
            )
            await status.delete()
        except Exception as e:
            await status.edit_text(f"❌ Sample error: <code>{html.escape(str(e))}</code>", parse_mode=enums.ParseMode.HTML)
