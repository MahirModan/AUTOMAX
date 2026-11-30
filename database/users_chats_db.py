# https://github.com/odysseusmax/animated-lamp/blob/master/bot/database/database.py
import motor.motor_asyncio
from info import DATABASE_NAME, DATABASE_URI, IMDB, IMDB_TEMPLATE, MELCOW_NEW_USERS, P_TTI_SHOW_OFF, SINGLE_BUTTON, SPELL_CHECK_REPLY, PROTECT_CONTENT, SHORTLINK_URL, SHORTLINK_API, IS_SHORTLINK, SEASON_PACK_BTN, SMART_FILTER_BTNS

class Database:
    
    def __init__(self, uri, database_name):
        self._client = motor.motor_asyncio.AsyncIOMotorClient(uri)
        self.db = self._client[database_name]
        self.col = self.db.users
        self.grp = self.db.groups


    def new_user(self, id, name):
        return dict(
            id = id,
            name = name,
            ban_status=dict(
                is_banned=False,
                ban_reason="",
            ),
        )


    def new_group(self, id, title):
        return dict(
            id = id,
            title = title,
            chat_status=dict(
                is_disabled=False,
                reason="",
            ),
        )
    
    async def add_user(self, id, name):
        user = self.new_user(id, name)
        await self.col.insert_one(user)
    
    async def is_user_exist(self, id):
        user = await self.col.find_one({'id':int(id)})
        return bool(user)
    
    async def total_users_count(self):
        count = await self.col.count_documents({})
        return count
    
    async def remove_ban(self, id):
        ban_status = dict(
            is_banned=False,
            ban_reason=''
        )
        await self.col.update_one({'id': id}, {'$set': {'ban_status': ban_status}})
    
    async def ban_user(self, user_id, ban_reason="No Reason"):
        ban_status = dict(
            is_banned=True,
            ban_reason=ban_reason
        )
        await self.col.update_one({'id': user_id}, {'$set': {'ban_status': ban_status}})

    async def get_ban_status(self, id):
        default = dict(
            is_banned=False,
            ban_reason=''
        )
        user = await self.col.find_one({'id':int(id)})
        if not user:
            return default
        return user.get('ban_status', default)

    async def get_all_users(self):
        return self.col.find({})
    

    async def delete_user(self, user_id):
        await self.col.delete_many({'id': int(user_id)})


    async def get_banned(self):
        users = self.col.find({'ban_status.is_banned': True})
        chats = self.grp.find({'chat_status.is_disabled': True})
        b_chats = [chat['id'] async for chat in chats]
        b_users = [user['id'] async for user in users]
        return b_users, b_chats
    


    async def add_chat(self, chat, title):
        chat = self.new_group(chat, title)
        await self.grp.insert_one(chat)
    

    async def get_chat(self, chat):
        chat = await self.grp.find_one({'id':int(chat)})
        return False if not chat else chat.get('chat_status')
    

    async def re_enable_chat(self, id):
        chat_status=dict(
            is_disabled=False,
            reason="",
            )
        await self.grp.update_one({'id': int(id)}, {'$set': {'chat_status': chat_status}})
        
    async def update_settings(self, id, settings):
        await self.grp.update_one({'id': int(id)}, {'$set': {'settings': settings}})
        
    
    async def get_settings(self, id):
        default = {
            'button': SINGLE_BUTTON,
            'botpm': P_TTI_SHOW_OFF,
            'file_secure': PROTECT_CONTENT,
            'imdb': IMDB,
            'spell_check': SPELL_CHECK_REPLY,
            'welcome': MELCOW_NEW_USERS,
            'template': IMDB_TEMPLATE,
            'shortlink': SHORTLINK_URL,
            'shortlink_api': SHORTLINK_API,
            'is_shortlink': IS_SHORTLINK,
            'season_pack_btn': SEASON_PACK_BTN,
            'smart_filter_btns': SMART_FILTER_BTNS
        }
        chat = await self.grp.find_one({'id':int(id)})
        if chat:
            return chat.get('settings', default)
        return default
    

    async def disable_chat(self, chat, reason="No Reason"):
        chat_status=dict(
            is_disabled=True,
            reason=reason,
            )
        await self.grp.update_one({'id': int(chat)}, {'$set': {'chat_status': chat_status}})
    

    async def total_chat_count(self):
        count = await self.grp.count_documents({})
        return count
    

    async def get_all_chats(self):
        return self.grp.find({})


    async def get_db_size(self):
        return (await self.db.command("dbstats"))['dataSize']


    async def get_bot_setting(self, key: str, default=True):
        doc = await self.db.bot_settings.find_one({'_id': 'global_config'})
        if not doc:
            return default
        return doc.get(key, default)

    async def set_bot_setting(self, key: str, value):
        await self.db.bot_settings.update_one(
            {'_id': 'global_config'},
            {'$set': {key: value}},
            upsert=True
        )

    async def get_db_channels(self, fallback_channels):
        doc = await self.db.bot_settings.find_one({'_id': 'global_config'})
        if doc and 'db_channels' in doc and isinstance(doc['db_channels'], list):
            return [int(c) for c in doc['db_channels']]
        return [int(c) for c in (fallback_channels or [])]

    async def set_db_channels(self, channels_list):
        clean_list = []
        for ch in channels_list:
            c_int = int(ch)
            if c_int not in clean_list:
                clean_list.append(c_int)
        await self.db.bot_settings.update_one(
            {'_id': 'global_config'},
            {'$set': {'db_channels': clean_list}},
            upsert=True
        )
        return clean_list


    async def get_autopost_channel(self, fallback_channel=None):
        doc = await self.db.bot_settings.find_one({'_id': 'global_config'})
        if doc and doc.get('autopost_channel'):
            return doc['autopost_channel']
        return fallback_channel

    async def set_autopost_channel(self, channel_id):
        await self.db.bot_settings.update_one(
            {'_id': 'global_config'},
            {'$set': {'autopost_channel': channel_id}},
            upsert=True
        )
        return channel_id



    async def get_fsub_channels(self, fallback_auth_channels, fallback_req_channels):
        doc = await self.db.bot_settings.find_one({'_id': 'global_config'})
        if doc and 'fsub_config' in doc and isinstance(doc['fsub_config'], dict):
            cfg = doc['fsub_config']
            auth_list = cfg.get('auth_channels', [])
            req_list = cfg.get('req_channels', [])
            return list(auth_list), list(req_list)
        return list(fallback_auth_channels or []), list(fallback_req_channels or [])

    async def set_fsub_channels(self, auth_channels, req_channels):
        clean_auth = []
        for ch in (auth_channels or []):
            if ch not in clean_auth:
                clean_auth.append(ch)
        clean_req = []
        for ch in (req_channels or []):
            if ch not in clean_req:
                clean_req.append(ch)
        await self.db.bot_settings.update_one(
            {'_id': 'global_config'},
            {'$set': {'fsub_config': {'auth_channels': clean_auth, 'req_channels': clean_req}}},
            upsert=True
        )
        return clean_auth, clean_req


db = Database(DATABASE_URI, DATABASE_NAME)
