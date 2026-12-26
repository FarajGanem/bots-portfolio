"""Telegram front end: messages and buttons in, reminders out."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.error import Forbidden, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .desk import Desk, Reply

log = logging.getLogger(__name__)


def keyboard(reply: Reply) -> InlineKeyboardMarkup | None:
    if not reply.buttons:
        return None
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(b.label, callback_data=b.data)] for b in reply.buttons]
    )


class TelegramFrontend:
    def __init__(self, desk: Desk, owner_chat_id: int | None, tick_seconds: float = 30):
        self.desk = desk
        self.owner_chat_id = owner_chat_id
        self.tick_seconds = tick_seconds
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._ticker: asyncio.Task | None = None

    def build(self, token: str, base_url: str | None = None) -> Application:
        builder = (
            Application.builder()
            .token(token)
            .concurrent_updates(True)
            .post_init(self._start_ticker)
            .post_stop(self._stop_ticker)
        )
        if base_url:
            builder = builder.base_url(base_url)
        app = builder.build()
        private = filters.ChatType.PRIVATE
        app.add_handler(CommandHandler("id", self.show_id))
        app.add_handler(CommandHandler(["start", "help"], self.start, private))
        app.add_handler(CommandHandler("human", self.human, private))
        app.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, self.message))
        app.add_handler(MessageHandler(private & ~filters.TEXT, self.not_text))
        app.add_handler(CallbackQueryHandler(self.button))
        app.add_error_handler(self.on_error)
        return app

    async def show_id(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(f"This chat's id is {update.effective_chat.id}")

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(self.desk.welcome())

    async def not_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message:
            await update.message.reply_text("I can only read text. Please write what you need.")

    async def message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message is None:  # An edited message. The original was already answered.
            return
        chat_id, text = update.effective_chat.id, update.message.text
        async with self._locks[chat_id]:
            await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
            customer = update.effective_user.full_name
            reply = await asyncio.to_thread(self.desk.handle, str(chat_id), customer, text)
            await self._send(context, chat_id, reply)

    async def human(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message is None:
            return
        chat_id, customer = update.effective_chat.id, update.effective_user.full_name
        reason = "customer asked for a person"
        reply = self.desk.pass_on(str(chat_id), customer, "/human", reason)
        await self._send(context, chat_id, reply)

    async def button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        chat_id = update.effective_chat.id
        async with self._locks[chat_id]:
            customer = update.effective_user.full_name
            reply = await asyncio.to_thread(self.desk.press, str(chat_id), customer, query.data)
            try:
                await query.edit_message_reply_markup(None)
            except TelegramError as error:
                log.info("Old buttons stay visible: %s", error)
            await self._send(context, chat_id, reply)

    async def _send(self, context, chat_id: int, reply: Reply) -> None:
        await context.bot.send_message(chat_id, reply.text, reply_markup=keyboard(reply))
        if reply.notify and self.owner_chat_id is not None:
            note = reply.notify
            if note.startswith("Request"):
                note += f"\n\nWrite to them: tg://user?id={chat_id}"
            try:
                await context.bot.send_message(self.owner_chat_id, note)
            except TelegramError as error:
                log.error("The owner was not notified: %s", error)

    # Reminders and waiting calendar changes

    async def _start_ticker(self, app: Application) -> None:
        self._ticker = asyncio.create_task(self._tick_forever(app))

    async def _stop_ticker(self, app: Application) -> None:
        if self._ticker:
            self._ticker.cancel()

    async def _tick_forever(self, app: Application) -> None:
        while True:
            try:
                await self.tick(app)
            except Exception:
                log.exception("Reminders failed, trying again soon")
            await asyncio.sleep(self.tick_seconds)

    async def tick(self, app: Application) -> None:
        for appointment, hours, text in await asyncio.to_thread(self.desk.due_reminders):
            try:
                await app.bot.send_message(int(appointment.chat_id), text)
            except Forbidden:
                log.warning("Appointment %s: the customer blocked the bot", appointment.id)
            except TelegramError as error:
                log.warning("Reminder %s not sent, trying again: %s", appointment.id, error)
                continue
            self.desk.store.mark_reminded(appointment.id, hours)
        await asyncio.to_thread(self.desk.sync)

    async def on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        log.error("Update failed", exc_info=context.error)
        if isinstance(update, Update) and update.effective_chat:
            try:
                await context.bot.send_message(
                    update.effective_chat.id, "Something went wrong. Please try again."
                )
            except TelegramError:
                log.warning("Could not report the failure to the customer")
