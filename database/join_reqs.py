#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import motor.motor_asyncio
from info import REQ_CHANNEL, REQ_CHANNELS, JOIN_REQS_DB, JOIN_REQS_DBS

_CLIENTS_BY_URI = {}


def _get_client_for_uri(uri: str):
    if not uri:
        return None
    if uri not in _CLIENTS_BY_URI:
        _CLIENTS_BY_URI[uri] = motor.motor_asyncio.AsyncIOMotorClient(uri)
    return _CLIENTS_BY_URI[uri]


def _uri_for_channel(channel_id):
    if channel_id is not None and REQ_CHANNELS:
        for idx, ch in enumerate(REQ_CHANNELS):
            if str(ch) == str(channel_id):
                if idx < len(JOIN_REQS_DBS) and JOIN_REQS_DBS[idx]:
                    return JOIN_REQS_DBS[idx]
    return JOIN_REQS_DB


class JoinReqs:

    def __init__(self, channel_id=None):
        target_ch = channel_id if channel_id is not None else REQ_CHANNEL
        uri = _uri_for_channel(target_ch)
        self.channel_id = target_ch
        self.client = _get_client_for_uri(uri)
        if self.client is not None and target_ch:
            self.db = self.client["JoinReqs"]
            self.col = self.db[str(target_ch)]
        else:
            self.db = None
            self.col = None

    def isActive(self):
        return self.client is not None and self.col is not None

    async def add_user(self, user_id, first_name, username, date):
        if not self.isActive():
            return
        try:
            await self.col.update_one(
                {"user_id": int(user_id)},
                {
                    "$set": {
                        "user_id": int(user_id),
                        "first_name": first_name,
                        "username": username,
                        "date": date,
                    }
                },
                upsert=True,
            )
        except Exception:
            pass

    async def get_user(self, user_id):
        if not self.isActive():
            return None
        return await self.col.find_one({"user_id": int(user_id)})

    async def get_all_users(self):
        if not self.isActive():
            return []
        return await self.col.find().to_list(None)

    async def delete_user(self, user_id):
        if not self.isActive():
            return
        await self.col.delete_one({"user_id": int(user_id)})

    async def delete_all_users(self):
        if not self.isActive():
            return
        await self.col.delete_many({})

    async def get_all_users_count(self):
        if not self.isActive():
            return 0
        return await self.col.count_documents({})
