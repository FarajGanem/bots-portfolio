"""Telegram front end. Customers write in private, the support team answers in a group."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict

from telegram import Update
from telegram.constants import ChatAction, MessageLimit
from telegram.error import TelegramError
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from .desk import Outcome, SupportDesk

log = logging.getLogger(__name__)


def shorten(text: str, limit: int = MessageLimit.MAX_TEXT_LENGTH) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class TelegramFrontend:
    def __init__(self, desk: SupportDesk, agent_chat_id: int | None):
        self.desk = desk
        self.agent_chat_id = agent_chat_id
        # One customer's messages are handled in order. Different customers run in parallel.
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    def build(self, token: str, base_url: str | None = None) -> Application:
        builder = Application.builder().token(token).concurrent_updates(True)
        if base_url:
            builder = builder.base_url(base_url)
        app = builder.build()
        private = filters.ChatType.PRIVATE
        app.add_handler(CommandHandler("id", self.show_id))
        app.add_handler(CommandHandler(["start", "help"], self.start, private))
        app.add_handler(CommandHandler("human", self.human, private))
        if self.agent_chat_id is not None:
            team = filters.Chat(self.agent_chat_id)
            app.add_handler(CommandHandler("close", self.close_ticket, team))
            app.add_handler(MessageHandler(team & filters.REPLY & ~filters.COMMAND, self.agent))
        app.add_handler(MessageHandler(private & filters.TEXT & ~filters.COMMAND, self.customer))
        app.add_handler(MessageHandler(private & ~filters.TEXT, self.not_text))
        app.add_error_handler(self.on_error)
        return app

    async def show_id(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(f"This chat's id is {update.effective_chat.id}")

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(self.desk.welcome())

    async def not_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message:
            await update.message.reply_text(
                "I can only read text. Please describe it in words, or send /human for a person."
            )

    async def customer(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message is None:  # An edited message. The original was already answered.
            return
        chat_id, text = update.effective_chat.id, update.message.text
        async with self._locks[chat_id]:
            await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
            outcome = await asyncio.to_thread(self.desk.handle, str(chat_id), text)
            await self._deliver(update, context, outcome, text)

    async def human(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message is None:
            return
        chat_id = update.effective_chat.id
        async with self._locks[chat_id]:
            outcome = self.desk.hand_off(str(chat_id), "/human", "customer asked for a person")
            await self._deliver(update, context, outcome, "/human")

    async def _deliver(self, update, context, outcome: Outcome, text: str) -> None:
        if outcome.ticket:
            await self._tell_team(update, context, outcome, text)
        if outcome.customer_text:
            await update.message.reply_text(shorten(outcome.customer_text))

    async def _tell_team(self, update, context, outcome: Outcome, text: str) -> None:
        ticket = outcome.ticket
        if self.agent_chat_id is None:
            log.warning("Ticket #%s has nowhere to go: AGENT_CHAT_ID is not set", ticket.id)
            return
        if outcome.is_new_ticket:
            body = (
                f"Ticket #{ticket.id} from {update.effective_user.first_name}\n"
                f"Why: {ticket.reason}\n\n{self.desk.transcript(ticket.chat_id)}\n\n"
                "Reply to this message to answer the customer. Reply /close when done."
            )
        else:
            body = f"Ticket #{ticket.id}\nCustomer: {text}"
        sent = await context.bot.send_message(self.agent_chat_id, shorten(body))
        self.desk.store.link_relay(sent.message_id, ticket.id)

    async def agent(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message is None:
            return
        ticket = self.desk.store.ticket_for_relay(update.message.reply_to_message.message_id)
        if ticket is None:
            return  # Team members talking to each other.
        if not ticket.is_open:
            await update.message.reply_text(f"Ticket #{ticket.id} is closed. Nothing was sent.")
            return
        if not update.message.text:
            await update.message.reply_text("Only text reaches the customer. Nothing was sent.")
            return
        try:
            await context.bot.send_message(int(ticket.chat_id), update.message.text)
        except TelegramError as error:
            await update.message.reply_text(f"Not delivered: {error.message}")
            return
        self.desk.agent_reply(ticket, update.message.text)

    async def close_ticket(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.message is None:
            return
        target = update.message.reply_to_message
        ticket = self.desk.store.ticket_for_relay(target.message_id) if target else None
        if ticket is None:
            await update.message.reply_text("Reply /close to a ticket message.")
            return
        if ticket.is_open:
            self.desk.store.close_ticket(ticket.id)
            try:
                await context.bot.send_message(
                    int(ticket.chat_id),
                    "My colleague closed this conversation. I am back if you have more questions.",
                )
            except TelegramError as error:
                log.warning("Could not tell the customer: %s", error)
        await update.message.reply_text(f"Ticket #{ticket.id} is closed.")

    async def on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        log.error("Update failed", exc_info=context.error)
        if not isinstance(update, Update) or update.message is None:
            return
        if update.effective_chat.type == "private":
            try:
                await update.message.reply_text("Something went wrong. Please try again.")
            except TelegramError:
                log.warning("Could not report the failure to the customer")
