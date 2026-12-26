"""One phone call: turns speech into replies, and replies into things that really happen."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from .config import Settings, has_word
from .engines import (
    YES,
    Engine,
    EngineDown,
    Goodbye,
    ScriptEngine,
    TakeMessage,
    Talk,
    Transfer,
)
from .numbers import digits_in, find_number, numbers_in, spoken
from .store import Store

log = logging.getLogger(__name__)

Say = Callable[[str, bool], Awaitable[None]]  # text, and whether the turn is over
Notify = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class End:
    """How the call goes on after the conversation: hang up, or connect to a person."""

    kind: str  # "goodbye" or "transfer"
    reason: str = ""


class Call:
    """Handles everything that is said in one call. The server feeds it, a test can too."""

    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        store: Store,
        sid: str,
        caller: str,
        say: Say,
        can_transfer: bool = True,
        notify: Notify | None = None,
        nobody_free: bool = False,
    ):
        self.settings = settings
        self.engine = engine
        self.script = ScriptEngine(settings)
        self.store = store
        self.caller = caller if digits_in(caller) else ""
        self.say = say
        self.notify = notify
        self.talk = Talk(self.caller, can_transfer)
        self.log: list[tuple[str, str]] = []
        self.outcome = ""
        self.row = store.start_call(sid, self.caller)
        self._saved = 0
        self._urgent = self._nobody_free = nobody_free
        self._spoken_now = ""
        self._closed = False
        self._speaking_until = 0.0

    # Talking

    async def _speak(self, text: str, last: bool = False) -> None:
        self._spoken_now = f"{self._spoken_now} {text}".strip()
        # Roughly how long a voice needs, so silence is only counted after it.
        start = max(self._speaking_until, time.monotonic())
        self._speaking_until = start + len(text) / 14
        await self.say(text, last)

    def _keep(self, who: str, text: str) -> None:
        if text:
            self.talk.turns.append((who, text))
            self.log.append((who, text))

    async def hear(self, text: str) -> End | None:
        """Answer what the caller just said. Returns how to end the call, if it is over."""
        text = text.strip()
        if not text:
            return None
        self._keep("caller", text)
        self._spoken_now = ""
        try:
            end = await self._answer(text)
        finally:
            # Also when the caller interrupts, so both sides remember what was really said.
            self._keep("bot", self._spoken_now)
            self._spoken_now = ""
        return end

    async def _answer(self, text: str) -> End | None:
        # Danger and urgent words are checked by code, before any AI and in a fixed order.
        if word := has_word(text, self.settings.danger):
            self._urgent = True
            await self._speak(self.settings.danger_say, True)
            await self._tell(f'DANGER: a caller said "{word}". {self._who()}')
            return self._connect(f'said "{word}"') if self.talk.can_transfer else None
        if (word := has_word(text, self.settings.urgent)) and not self._urgent:
            self._urgent = True
            if self.talk.can_transfer:
                return self._connect(f'said "{word}"')

        if self.talk.pending and self._agrees(text):
            return await self._save_pending()

        engine: Engine = self.engine
        try:
            return await self._run(engine)
        except EngineDown as error:
            log.error("Claude is not available, using the script: %s", error)
            if self._spoken_now:
                return None  # Part of an answer was already spoken. Let the caller go on.
            return await self._run(self.script)

    @staticmethod
    def _agrees(text: str) -> bool:
        """A yes without a correction: "yes, but the name is wrong" is not a yes."""
        return bool(YES.match(text)) and not has_word(
            text, ("but", "not", "except", "wrong", "change", "no", "actually")
        )

    async def _run(self, engine: Engine) -> End | None:
        action = None
        queue: str | None = None
        async for item in engine.reply(self.talk):
            if not isinstance(item, str):
                action = item
                break
            if queue:
                await self._speak(queue)
            queue = self._checked(item)
        if queue:
            await self._speak(queue, action is None)
        if action is None and not queue:
            raise EngineDown("nothing to say")
        if isinstance(action, TakeMessage):
            await self._read_back(action)
        elif isinstance(action, Transfer):
            if self.talk.can_transfer:
                return self._connect(action.reason)
            await self._speak("Nobody can take the call now, but I can take a message.", True)
        elif isinstance(action, Goodbye):
            self.outcome = self.outcome or "answered"
            return End("goodbye")
        return None

    def _checked(self, sentence: str) -> str:
        """A number that is not in the facts or the caller's own words is never spoken."""
        known = numbers_in(self.settings.facts) | numbers_in(self.settings.greeting)
        known |= {n for _, say in self.settings.answers for n in numbers_in(say)}
        known |= {n for who, text in self.talk.turns if who == "caller" for n in numbers_in(text)}
        if unknown := numbers_in(sentence) - known:
            log.warning("Rejected numbers %s in %r", unknown, sentence)
            return "I am not sure about that. A colleague can tell you, and I can take a message."
        return sentence

    # Messages

    async def _read_back(self, message: TakeMessage) -> None:
        number = find_number(message.number)
        if number and not self._was_said(number):
            log.warning("Rejected the number %r, the caller did not say it", message.number)
            number = ""
            if self.caller:
                self.talk.pending = None
                await self._speak("Which number should we call? Please say each digit.", True)
                self.talk.script = {**_script(message), "asking": "number"}
                return
        number = number or self.caller
        if not number:
            self.talk.script = {**_script(message), "asking": "number"}
            await self._speak("Which number can we call you back on?", True)
            return
        self.talk.pending = replace(message, number=number)
        self.talk.script = {}
        await self._speak(
            f"Let me check. Your name is {message.name}. We call you back on {spoken(number)}. "
            f"Is that right?",
            True,
        )

    def _was_said(self, number: str) -> bool:
        digits = digits_in(number)
        if digits == digits_in(self.caller):
            return True
        said = "".join(digits_in(t) + "|" for who, t in self.talk.turns if who == "caller")
        # The model may add the country code, so the last digits decide.
        return digits[-7:] in said.replace("|", "") if len(digits) >= 7 else False

    async def _save_pending(self) -> None:
        await self._save(self.talk.pending, confirmed=True)
        self.talk.pending = None
        await self._speak(f"Thank you. {self.settings.callback} Is there anything else?", True)

    async def _save(self, message: TakeMessage, confirmed: bool) -> None:
        urgent = message.urgent or self._urgent
        details = (message.name, message.number or self.caller, message.reason, urgent, confirmed)
        self.store.add_message(self.row, *details)
        self._saved += 1
        self.outcome = "message"
        note = "Urgent message" if urgent else "Message"
        text = f"{note} from {message.name}, {details[1] or 'no number'}: {message.reason}"
        await self._tell(text if confirmed else f"{text} (the caller hung up before confirming)")

    def _connect(self, reason: str) -> End:
        self.outcome = "transferred"
        return End("transfer", reason)

    def _who(self) -> str:
        return f"Caller: {self.caller or 'hidden number'}"

    async def _tell(self, text: str) -> None:
        if self.notify:
            await self.notify(text)

    # Interruptions, silence and the end

    def interrupted(self, heard: str) -> None:
        """The caller spoke over the voice. Forget the part that they did not hear."""
        for turns in (self.talk.turns, self.log):
            if turns and turns[-1][0] == "bot" and heard.strip():
                turns[-1] = ("bot", f"{heard.strip()} (interrupted)")

    def quiet_for(self) -> float:
        """Seconds since the voice should have finished speaking."""
        return time.monotonic() - self._speaking_until

    async def still_there(self) -> None:
        self._spoken_now = ""
        await self._speak("Are you still there?", True)
        self._keep("bot", self._spoken_now)
        self._spoken_now = ""

    async def close(self) -> None:
        """Save the call. An unfinished message is kept too, so no caller is lost."""
        if self._closed:
            return
        self._closed = True
        script = self.talk.script
        if self.talk.pending:
            await self._save(self.talk.pending, confirmed=False)
        elif self.outcome != "transferred" and not self._saved and self.caller:
            said = [t for who, t in self.log if who == "caller"]
            reason = script.get("reason") or max(said, key=len, default="")
            if script.get("reason") or (said and self.outcome != "answered"):
                name = script.get("name") or "Unknown"
                await self._save(TakeMessage(name, reason, self.caller), confirmed=False)
        if self._nobody_free and not self._saved:
            reason = "Urgent call. Nobody picked up, and the caller left no message."
            await self._save(TakeMessage("Unknown", reason, self.caller), confirmed=False)
        self.store.save_call(self.row, self.outcome or "nothing said", self.log)


def _script(message: TakeMessage) -> dict:
    return {"name": message.name, "reason": message.reason}
