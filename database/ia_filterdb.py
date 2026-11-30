import logging
import time
from struct import pack
import re
import base64
from pyrogram.file_id import FileId
from pymongo.errors import DuplicateKeyError
from umongo import Instance, Document, fields
from motor.motor_asyncio import AsyncIOMotorClient
from marshmallow.exceptions import ValidationError
import os
from info import DATABASE_URI, DATABASE_NAME, COLLECTION_NAME, USE_CAPTION_FILTER, ALLOWED_EXTENSIONS

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

client = AsyncIOMotorClient(
    DATABASE_URI,
    maxPoolSize=50,
    minPoolSize=5,
    serverSelectionTimeoutMS=5000,
)
db = client[DATABASE_NAME]
instance = Instance.from_db(db)

# Lightweight in-memory TTL cache for fast repeated/paginated searches
_SEARCH_CACHE = {}
_CACHE_TTL = 120  # seconds
_MAX_CACHE_SIZE = 500


def _clear_search_cache():
    _SEARCH_CACHE.clear()


@instance.register
class Media(Document):
    file_id = fields.StrField(attribute='_id')
    file_ref = fields.StrField(allow_none=True)
    file_name = fields.StrField(required=True)
    file_size = fields.IntField(required=True)
    file_type = fields.StrField(allow_none=True)
    mime_type = fields.StrField(allow_none=True)
    caption = fields.StrField(allow_none=True)

    class Meta:
        indexes = ('$file_name', )
        collection_name = COLLECTION_NAME


async def ensure_fast_indexes():
    """Ensure MongoDB text & compound indexes exist for fast querying."""
    try:
        await Media.ensure_indexes()
        await Media.collection.create_index([("file_type", 1), ("_id", -1)], background=True)
    except Exception as e:
        logger.warning(f"Index creation warning: {e}")



def is_allowed_media(media) -> bool:
    """Return True only if the file name ends with one of ALLOWED_EXTENSIONS."""
    raw_name = (getattr(media, "file_name", None) or "").strip().lower()
    if not raw_name:
        return False
    _, ext = os.path.splitext(raw_name)
    return ext in ALLOWED_EXTENSIONS


async def save_file(media):
    """Save file in database"""
    if not is_allowed_media(media):
        logger.info(f'Skipped disallowed extension: {getattr(media, "file_name", "NO_FILE")}')
        return False, 3
    file_id, file_ref = unpack_new_file_id(media.file_id)
    file_name = re.sub(r"(_|\-|\.|\+)", " ", str(media.file_name))
    try:
        file = Media(
            file_id=file_id,
            file_ref=file_ref,
            file_name=file_name,
            file_size=media.file_size,
            file_type=media.file_type,
            mime_type=media.mime_type,
            caption=media.caption.html if media.caption else None,
        )
    except ValidationError:
        logger.exception('Error occurred while saving file in database')
        return False, 2
    else:
        try:
            await file.commit()
        except DuplicateKeyError:
            logger.warning(
                f'{getattr(media, "file_name", "NO_FILE")} is already saved in database'
            )
            return False, 0
        else:
            _clear_search_cache()
            logger.info(f'{getattr(media, "file_name", "NO_FILE")} is saved to database')
            return True, 1


async def save_files_bulk(media_list):
    """Bulk insert multiple media items in a single MongoDB round-trip for ultra-fast indexing."""
    if not media_list:
        return 0, 0, 0

    docs = []
    errors = 0
    for media in media_list:
        if not is_allowed_media(media):
            continue
        try:
            file_id, file_ref = unpack_new_file_id(media.file_id)
            file_name = re.sub(r"(_|\-|\.|\+)", " ", str(media.file_name))
            docs.append({
                '_id': file_id,
                'file_ref': file_ref,
                'file_name': file_name,
                'file_size': int(media.file_size),
                'file_type': media.file_type,
                'mime_type': media.mime_type,
                'caption': media.caption.html if media.caption else None,
            })
        except Exception:
            errors += 1

    if not docs:
        return 0, 0, errors

    # Deduplicate inside the current batch by _id
    unique_docs = {}
    in_batch_dups = 0
    for d in docs:
        if d['_id'] in unique_docs:
            in_batch_dups += 1
        else:
            unique_docs[d['_id']] = d
    docs_to_insert = list(unique_docs.values())

    try:
        res = await Media.collection.insert_many(docs_to_insert, ordered=False)
        saved = len(res.inserted_ids)
        duplicates = in_batch_dups
    except Exception as e:
        write_errors = getattr(e, 'details', {}).get('writeErrors', [])
        dup_count = sum(1 for err in write_errors if err.get('code') == 11000)
        other_err = len(write_errors) - dup_count
        inserted = getattr(e, 'details', {}).get('nInserted', max(0, len(docs_to_insert) - len(write_errors)))
        saved = inserted
        duplicates = in_batch_dups + dup_count
        errors += other_err

    if saved > 0:
        _clear_search_cache()

    return saved, duplicates, errors


def _build_regex_filter(query: str, file_type=None):
    query = query.strip()
    if not query:
        raw_pattern = '.'
    elif ' ' not in query:
        raw_pattern = r'(\b|[\.\+\-_])' + re.escape(query) + r'(\b|[\.\+\-_])'
    else:
        tokens = query.split()
        # If the trailing token is a 4-digit year (e.g. "Street Fighter 2026"), make year optional
        # and allow any separator/parentheses around it so "(2026)" or missing year still matches.
        if re.fullmatch(r'(?:19|20)\d{2}', tokens[-1]) and len(tokens) > 1:
            title_parts = [re.escape(p) for p in tokens[:-1]]
            yr_esc = re.escape(tokens[-1])
            title_pat = r'.*[\s\.\+\-_\(\[\{]'.join(title_parts)
            raw_pattern = rf'{title_pat}(?:.*\b{yr_esc}\b)?'
        else:
            parts = [re.escape(part) for part in tokens]
            raw_pattern = r'.*[\s\.\+\-_\(\[\{]'.join(parts)

    try:
        regex = re.compile(raw_pattern, flags=re.IGNORECASE)
    except Exception:
        return None

    if USE_CAPTION_FILTER:
        db_filter = {'$or': [{'file_name': regex}, {'caption': regex}]}
    else:
        db_filter = {'file_name': regex}

    if file_type:
        db_filter['file_type'] = file_type

    return db_filter


async def get_search_results(query, file_type=None, max_results=10, offset=0, filter=False):
    """For given query return (results, next_offset, total_results) with fast single-query pagination & TTL cache."""
    norm_query = query.strip().lower()
    cache_key = (norm_query, file_type, max_results, offset)
    now = time.monotonic()

    cached = _SEARCH_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL:
        return cached[1]

    db_filter = _build_regex_filter(query, file_type=file_type)
    if db_filter is None:
        return [], '', 0

    # Fetch max_results + 1 docs in ONE query instead of slow count_documents() + find()
    # Only run count_documents when needed for exact page count, and skip it if results <= max_results
    projection = {'_id': 1, 'file_name': 1, 'file_size': 1, 'file_type': 1, 'caption': 1}
    cursor = Media.collection.find(db_filter, projection).sort('$natural', -1).skip(offset).limit(max_results + 1)
    raw_docs = await cursor.to_list(length=max_results + 1)

    has_more = len(raw_docs) > max_results
    page_docs = raw_docs[:max_results]

    class _FastMedia:
        __slots__ = ('file_id', 'file_name', 'file_size', 'file_type', 'caption')
        def __init__(self, doc):
            self.file_id = doc['_id']
            self.file_name = doc.get('file_name', '')
            self.file_size = doc.get('file_size', 0)
            self.file_type = doc.get('file_type')
            self.caption = doc.get('caption')

    files = [_FastMedia(d) for d in page_docs]

    if not has_more:
        total_results = offset + len(files)
        next_offset = ''
    else:
        next_offset = offset + max_results
        # Check if we already cached total_results for page 0 of this query
        page0_cached = _SEARCH_CACHE.get((norm_query, file_type, max_results, 0))
        if page0_cached and (now - page0_cached[0]) < _CACHE_TTL:
            total_results = page0_cached[1][2]
        else:
            total_results = await Media.collection.count_documents(db_filter)

    result = (files, next_offset, total_results)

    if len(_SEARCH_CACHE) >= _MAX_CACHE_SIZE:
        # Evict oldest 100 entries
        for k in list(_SEARCH_CACHE.keys())[:100]:
            _SEARCH_CACHE.pop(k, None)
    _SEARCH_CACHE[cache_key] = (now, result)

    return result


async def get_file_details(query):
    db_filter = {'file_id': query}
    cursor = Media.find(db_filter)
    filedetails = await cursor.to_list(length=1)
    return filedetails


def build_keyword_filter(query: str):
    return _build_regex_filter(query)


async def count_files_by_keyword(query: str) -> int:
    db_filter = build_keyword_filter(query)
    if not db_filter:
        return 0
    return await Media.collection.count_documents(db_filter)


async def delete_files_by_keyword(query: str) -> int:
    db_filter = build_keyword_filter(query)
    if not db_filter:
        return 0
    result = await Media.collection.delete_many(db_filter)
    if result.deleted_count > 0:
        _clear_search_cache()
    return result.deleted_count


def encode_file_id(s: bytes) -> str:
    r = b""
    n = 0

    for i in s + bytes([22]) + bytes([4]):
        if i == 0:
            n += 1
        else:
            if n:
                r += b"\x00" + bytes([n])
                n = 0

            r += bytes([i])

    return base64.urlsafe_b64encode(r).decode().rstrip("=")


def encode_file_ref(file_ref: bytes) -> str:
    return base64.urlsafe_b64encode(file_ref).decode().rstrip("=")


def unpack_new_file_id(new_file_id):
    """Return file_id, file_ref"""
    decoded = FileId.decode(new_file_id)
    file_id = encode_file_id(
        pack(
            "<iiqq",
            int(decoded.file_type),
            decoded.dc_id,
            decoded.media_id,
            decoded.access_hash
        )
    )
    file_ref = encode_file_ref(decoded.file_reference)
    return file_id, file_ref
