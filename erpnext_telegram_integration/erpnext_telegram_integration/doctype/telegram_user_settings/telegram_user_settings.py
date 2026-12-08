# -*- coding: utf-8 -*-
# Copyright (c) 2019, Youssef Restom and contributors
# For license information, please see license.txt

from __future__ import unicode_literals
import frappe
import asyncio
import telegram
from ..telegram_settings.telegram_settings import bot_token
import binascii
import os
from frappe.model.document import Document
from frappe import _


class TelegramUserSettings(Document):
	

	def validate(self):
		pass


	def get_token_settings(self):
		return bot_token(self.telegram_settings)

	def get_chat_id(self):
		self.telegram_chat_id = asyncio.run(get_chat_id(self.get_token_settings(), self.telegram_token))


@frappe.whitelist()
def generate_telegram_token(is_group_chat):
	frappe.only_for("System Manager")
	if int(is_group_chat) == 1:
		return "/"+ binascii.hexlify(os.urandom(19)).decode()
	else:
		return binascii.hexlify(os.urandom(20)).decode()

@frappe.whitelist()
def get_chat_id_button(telegram_token, telegram_settings):
	frappe.only_for("System Manager")
	telegram_token_bot = bot_token(telegram_settings)
	chat_id = asyncio.run(get_chat_id(telegram_token_bot, telegram_token))
	if chat_id:
		return str(chat_id)
	else:
		frappe.msgprint(_("No chat id found for this token, please check the token and make sure you are pasting it in the right chat boot or group in Telegram"))
	
async def get_chat_id(telegram_token_bot, telegram_token):
	bot = telegram.Bot(token = telegram_token_bot)
	async with bot:
		updates = await bot.get_updates(limit=100)
		for u in updates:
			# ignore messages without text
			if not u.message or not u.message.text :
				continue
			message = u.message.text
			chat_id = u.message.chat_id
			if telegram_token == message:
				pass
				return chat_id