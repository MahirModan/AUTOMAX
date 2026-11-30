import time
import motor.motor_asyncio
from pyrogram import enums
from info import DATABASE_URI, DATABASE_NAME
import logging

logger = logging.getLogger(__name__)
logger.setLevel(logging.ERROR)

myclient = motor.motor_asyncio.AsyncIOMotorClient(DATABASE_URI)
mydb = myclient[DATABASE_NAME]

_FILTERS_CACHE = {}
_FILTERS_TTL = 60


def _invalidate_filters(grp_id):
    _FILTERS_CACHE.pop(str(grp_id), None)


async def add_filter(grp_id, text, reply_text, btn, file, alert):
    mycol = mydb[str(grp_id)]

    data = {
        'text': str(text),
        'reply': str(reply_text),
        'btn': str(btn),
        'file': str(file),
        'alert': str(alert)
    }

    try:
        await mycol.update_one({'text': str(text)}, {"$set": data}, upsert=True)
        _invalidate_filters(grp_id)
    except Exception:
        logger.exception('Some error occurred!', exc_info=True)


async def find_filter(group_id, name):
    mycol = mydb[str(group_id)]
    try:
        file = await mycol.find_one({"text": name})
        if not file:
            return None, None, None, None
        reply_text = file.get('reply')
        btn = file.get('btn')
        fileid = file.get('file')
        alert = file.get('alert')
        return reply_text, btn, alert, fileid
    except Exception:
        return None, None, None, None


async def get_filters(group_id):
    key = str(group_id)
    now = time.monotonic()
    cached = _FILTERS_CACHE.get(key)
    if cached and (now - cached[0]) < _FILTERS_TTL:
        return cached[1]

    mycol = mydb[key]
    texts = []
    try:
        async for file in mycol.find({}, {'text': 1, '_id': 0}):
            if 'text' in file:
                texts.append(file['text'])
    except Exception:
        pass
    _FILTERS_CACHE[key] = (now, texts)
    return texts


async def delete_filter(message, text, group_id):
    mycol = mydb[str(group_id)]
    myquery = {'text': text}
    count = await mycol.count_documents(myquery)
    if count >= 1:
        await mycol.delete_many(myquery)
        _invalidate_filters(group_id)
        await message.reply_text(
            f"'`{text}`' deleted. I'll not respond to that filter anymore.",
            quote=True,
            parse_mode=enums.ParseMode.MARKDOWN
        )
    else:
        await message.reply_text("Couldn't find that filter!", quote=True)


async def del_all(message, group_id, title):
    collections = await mydb.list_collection_names()
    if str(group_id) not in collections:
        await message.edit_text(f"Nothing to remove in {title}!")
        return

    mycol = mydb[str(group_id)]
    try:
        await mycol.drop()
        _invalidate_filters(group_id)
        await message.edit_text(f"All filters from {title} have been removed")
    except Exception:
        await message.edit_text("Couldn't remove all filters from group!")


async def count_filters(group_id):
    mycol = mydb[str(group_id)]
    count = await mycol.count_documents({})
    return False if count == 0 else count


async def filter_stats():
    collections = await mydb.list_collection_names()
    for system_col in ("CONNECTION", "users", "groups"):
        if system_col in collections:
            collections.remove(system_col)

    totalcount = 0
    for collection in collections:
        mycol = mydb[collection]
        count = await mycol.count_documents({})
        totalcount += count

    totalcollections = len(collections)
    return totalcollections, totalcount
