import os
import logging
import logging.config

# Get logging configurations
logging.config.fileConfig('logging.conf')
logging.getLogger().setLevel(logging.INFO)
logging.getLogger("pyrogram").setLevel(logging.ERROR)
logging.getLogger("imdbpy").setLevel(logging.ERROR)

from pyrogram import Client, __version__
from pyrogram.raw.all import layer
from database.ia_filterdb import Media, ensure_fast_indexes
from database.users_chats_db import db
from info import SESSION, API_ID, API_HASH, BOT_TOKEN, LOG_STR, CHANNELS
from utils import temp
from typing import Union, Optional, AsyncGenerator
from pyrogram import types
from aiohttp import web
from plugins import web_server

PORT = int(os.environ.get("PORT", 8186))


class Bot(Client):

    def __init__(self):
        super().__init__(
            name=SESSION,
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            workers=200,
            plugins={"root": "plugins"},
            sleep_threshold=5,
        )

    async def start(self):
        b_users, b_chats = await db.get_banned()
        temp.BANNED_USERS = b_users
        temp.BANNED_CHATS = b_chats
        await super().start()
        temp.DB_CHANNELS = await db.get_db_channels(CHANNELS)
        from info import AUTH_CHANNELS, REQ_CHANNELS
        temp.FSUB_AUTH_CHANNELS, temp.FSUB_REQ_CHANNELS = await db.get_fsub_channels(AUTH_CHANNELS, REQ_CHANNELS)
        temp.AUTO_INDEX = await db.get_bot_setting('auto_index', True)
        temp.AUTO_POST = await db.get_bot_setting('auto_post', True)
        from info import AUTOPOST_PROTECT
        temp.AUTO_POST_PROTECT = await db.get_bot_setting('auto_post_protect', AUTOPOST_PROTECT)
        from info import AUTOPOST_CHANNEL
        temp.AUTOPOST_CHANNEL = await db.get_autopost_channel(AUTOPOST_CHANNEL)
        await ensure_fast_indexes()
        me = await self.get_me()
        temp.ME = me.id
        temp.U_NAME = me.username
        temp.B_NAME = me.first_name
        self.username = ('@' + me.username) if me.username else me.first_name
        app = web.AppRunner(await web_server())
        await app.setup()
        bind_address = "0.0.0.0"
        await web.TCPSite(app, bind_address, PORT).start()
        logging.info(f"{me.first_name} with Pyrogram v{__version__} (Layer {layer}) started on {me.username}.")
        logging.info(LOG_STR)

    async def stop(self, *args):
        await super().stop()
        logging.info("Bot stopped. Bye.")

    async def iter_messages(
        self,
        chat_id: Union[int, str],
        limit: int,
        offset: int = 0,
    ) -> Optional[AsyncGenerator["types.Message", None]]:
        current = offset
        while True:
            new_diff = min(200, limit - current)
            if new_diff <= 0:
                return
            messages = await self.get_messages(chat_id, list(range(current, current + new_diff + 1)))
            for message in messages:
                yield message
                current += 1


app = Bot()
app.run()
