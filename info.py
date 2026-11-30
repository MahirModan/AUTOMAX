import re
from os import environ
from dotenv import load_dotenv

import os
if os.path.exists("./config.env"):
    load_dotenv("./config.env")
id_pattern = re.compile(r'^.\d+$')

def is_enabled(value, default):
    if value is None:
        return default
    if str(value).lower() in ["true", "yes", "1", "enable", "y"]:
        return True
    elif str(value).lower() in ["false", "no", "0", "disable", "n"]:
        return False
    else:
        return default

# Bot information
SESSION = environ.get('SESSION', 'Media_search')
_api_id = environ.get('API_ID', '14769951').strip()
API_ID = int(_api_id) if _api_id.isdigit() else 0
API_HASH = environ.get('API_HASH', 'b1bdb71a659b1c98b37c8f557d908e1f')
BOT_TOKEN = environ.get('BOT_TOKEN', '9017157095:AAEyKJRHz0Pb00Jtri-Tarlec3UZvqKmWEk')

# Bot settings
CACHE_TIME = int(environ.get('CACHE_TIME', 300))
USE_CAPTION_FILTER = is_enabled(environ.get('USE_CAPTION_FILTER', "False"), False)

# Allowed file extensions for database indexing (only these extensions will be saved)
ALLOWED_EXTENSIONS = tuple(
    ext.strip().lower() if ext.strip().startswith('.') else f".{ext.strip().lower()}"
    for ext in environ.get('ALLOWED_EXTENSIONS', '.mkv .mp4 .avi .mov .srt').split()
    if ext.strip()
)
PICS = (environ.get('PICS', 'https://graph.org/file/7818aaa9776481cf65186-0926a8e293e917fee3.jpg')).split()

# Admins, Channels & Users
ADMINS = [int(admin) if id_pattern.search(admin) else admin for admin in environ.get('ADMINS', '7580470742 6180333887 962802323 1315219809 1355116689 6169362772').split()]
CHANNELS = [int(ch) if id_pattern.search(ch) else ch for ch in environ.get('CHANNELS', '-1001470216737').split()]
auth_users = [int(user) if id_pattern.search(user) else user for user in environ.get('AUTH_USERS', '').split()]
AUTH_USERS = (auth_users + ADMINS) if auth_users else []
auth_grp = environ.get('AUTH_GROUP', '')
AUTH_GROUPS = [int(ch) for ch in auth_grp.split()] if auth_grp else None

# MongoDB information
DATABASE_URI = environ.get('DATABASE_URI', "mongodb+srv://Maxi1000:TeraBaap1000@cluster0.gj8ysr3.mongodb.net/Maxi1000?retryWrites=true&w=majority")
DATABASE_NAME = environ.get('DATABASE_NAME', "MaxiD")
COLLECTION_NAME = environ.get('COLLECTION_NAME', 'Telegram_files')

def _parse_ch_env(var_name, default=None):
    raw = environ.get(var_name, default)
    if raw is None:
        return None
    val = str(raw).strip()
    if not val or val.lower() in ("false", "none", "0", "no"):
        return None
    if id_pattern.search(val):
        return int(val)
    if val.isdigit():
        return int(f"-100{val}")
    return val

# FSUB — Direct Force-Sub Channels (up to 4 optional slots + unlimited live via bot commands)
AUTH_CHANNEL = _parse_ch_env('AUTH_CHANNEL', None)
AUTH_CHANNEL2 = _parse_ch_env('AUTH_CHANNEL2', None)
AUTH_CHANNEL3 = _parse_ch_env('AUTH_CHANNEL3', None)
AUTH_CHANNEL4 = _parse_ch_env('AUTH_CHANNEL4', None)
AUTH_CHANNELS = [c for c in (AUTH_CHANNEL, AUTH_CHANNEL2, AUTH_CHANNEL3, AUTH_CHANNEL4) if c]

# FSUB — Join Request Channels (up to 4 optional slots + unlimited live via bot commands)
REQ_CHANNEL = _parse_ch_env("REQ_CHANNEL", "None")
REQ_CHANNEL2 = _parse_ch_env("REQ_CHANNEL2", None)
REQ_CHANNEL3 = _parse_ch_env("REQ_CHANNEL3", None)
REQ_CHANNEL4 = _parse_ch_env("REQ_CHANNEL4", None)
REQ_CHANNELS = [c for c in (REQ_CHANNEL, REQ_CHANNEL2, REQ_CHANNEL3, REQ_CHANNEL4) if c]

# Join Request Databases (optional per-slot URIs; falls back to JOIN_REQS_DB -> DATABASE_URI)
JOIN_REQS_DB = environ.get("JOIN_REQS_DB", DATABASE_URI)
JOIN_REQS_DB2 = environ.get("JOIN_REQS_DB2", JOIN_REQS_DB)
JOIN_REQS_DB3 = environ.get("JOIN_REQS_DB3", JOIN_REQS_DB)
JOIN_REQS_DB4 = environ.get("JOIN_REQS_DB4", JOIN_REQS_DB)
JOIN_REQS_DBS = [JOIN_REQS_DB, JOIN_REQS_DB2, JOIN_REQS_DB3, JOIN_REQS_DB4]

# Self-delete settings
SELF_DELETE = is_enabled(environ.get('SELF_DELETE', "False"), False)
SELF_DELETE_SECONDS = int(environ.get('SELF_DELETE_SECONDS', 300))
SELF_DELETE_NOTICE = is_enabled(environ.get('SELF_DELETE_NOTICE', 'False'), False)

# Others
_log_ch = environ.get('LOG_CHANNEL', '-1001616955451').strip()
LOG_CHANNEL = int(_log_ch) if _log_ch and id_pattern.search(_log_ch) else 0
SUPPORT_CHAT = environ.get('SUPPORT_CHAT', 'CinemaChatRoom')
P_TTI_SHOW_OFF = is_enabled((environ.get('P_TTI_SHOW_OFF', "False")), False)
IMDB = is_enabled((environ.get('IMDB', "False")), False)
SINGLE_BUTTON = is_enabled((environ.get('SINGLE_BUTTON', "True")), True)
CUSTOM_FILE_CAPTION = environ.get("CUSTOM_FILE_CAPTION", None)
BATCH_FILE_CAPTION = environ.get("BATCH_FILE_CAPTION", CUSTOM_FILE_CAPTION)
IMDB_TEMPLATE = environ.get("IMDB_TEMPLATE", "<b>Query: {query}</b>\n\n𝗜𝗠𝗗𝗯 𝗗𝗮𝘁𝗮:\n\nTitle: <a href={url}>{title}</a>\nGenres: {genres}\nYear: <a href={url}/releaseinfo>{year}</a>\nRating: <a href={url}/ratings>{rating}</a> / 10\n\n<b>𝙿𝙾𝚆𝙴𝚁𝙴𝙳 𝙱𝚈 @𝙲𝙸𝙽𝙴𝙼𝙰𝙲𝙷𝙰𝚃𝚁𝙾𝙾𝙼</b>")
LONG_IMDB_DESCRIPTION = is_enabled(environ.get("LONG_IMDB_DESCRIPTION", "False"), False)
SPELL_CHECK_REPLY = is_enabled(environ.get("SPELL_CHECK_REPLY", "True"), True)
MAX_LIST_ELM = environ.get("MAX_LIST_ELM", None)
_idx_ch = environ.get('INDEX_REQ_CHANNEL', '').strip()
INDEX_REQ_CHANNEL = int(_idx_ch) if _idx_ch and id_pattern.search(_idx_ch) else LOG_CHANNEL
FILE_STORE_CHANNEL = [int(ch) for ch in (environ.get('FILE_STORE_CHANNEL', '')).split() if id_pattern.search(ch)]

_autopost_ch = environ.get('AUTOPOST_CHANNEL', '').strip()
if _autopost_ch and id_pattern.search(_autopost_ch):
    AUTOPOST_CHANNEL = int(_autopost_ch)
elif _autopost_ch:
    AUTOPOST_CHANNEL = _autopost_ch
else:
    AUTOPOST_CHANNEL = None
BACKUP_CHANNEL = environ.get('BACKUP_CHANNEL', 'https://t.me/CinemaRoom').strip()
AUTOPOST_POSTER = is_enabled(environ.get('AUTOPOST_POSTER', 'True'), True)
AUTOPOST_PROTECT = is_enabled(environ.get('AUTOPOST_PROTECT', 'False'), False)
TMDB_API_KEY = environ.get('TMDB_API_KEY', 'ebc26f2b5b32b5600e93fc64f186d60d').strip()
MELCOW_NEW_USERS = is_enabled((environ.get('MELCOW_NEW_USERS', "False")), False)
PROTECT_CONTENT = is_enabled((environ.get('PROTECT_CONTENT', "False")), False)
PROTECT_DM_FILES = is_enabled((environ.get('PROTECT_DM_FILES', "Falae")), False)
SHORTLINK_URL = environ.get('SHORTLINK_URL', 'cuty.io')
SHORTLINK_API = environ.get('SHORTLINK_API', '0bb7f40b8e3f2a654b385e273')
_raw_shortner = environ.get('IS_SHORTNER', environ.get('IS_SHORTLINK', 'False'))
IS_SHORTNER = is_enabled(_raw_shortner, False)
IS_SHORTLINK = IS_SHORTNER
BUTTON_LINKS_VISIBLE = is_enabled(environ.get('BUTTON_LINKS_VISIBLE', 'False'), False)
SEASON_PACK_BTN = is_enabled(environ.get('SEASON_PACK_BTN', 'False'), False)
SMART_FILTER_BTNS = is_enabled(environ.get('SMART_FILTER_BTNS', 'True'), True)
PUBLIC_FILE_STORE = is_enabled((environ.get('PUBLIC_FILE_STORE', "False")), False)

LOG_STR = "𝙱𝙾𝚃 𝚂𝚃𝙰𝚁𝚃𝙴𝙳 𝚂𝚄𝙲𝙲𝙴𝚂𝚂𝙵𝚄𝙻𝙻𝚈.\n"
