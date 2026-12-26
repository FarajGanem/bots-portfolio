"""Measure whole calls. A simple caller answers what the bot asks, from a labelled script."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .call import Call, End
from .config import Settings
from .engines import Engine
from .store import Store

CALLER = "+442079460111"
MAX_TURNS = 8


def next_line(item: dict, asked: str) -> str:
    """What the labelled caller says to the bot's last words."""
    asked = asked.lower()
    if "is that right" in asked:
        return "Yes, that's right"
    if "anything else" in asked:
        return "No, that's all, thank you"
    if "number" in asked and "name" not in asked.rpartition("number")[2]:
        return item.get("number", "Yes, this number")
    if "name" in asked:
        return item.get("name", "Alex Moreau")
    return "No, that's all, thank you"


async def evaluate(settings: Settings, engine: Engine, path: Path) -> str:
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    groups = {"transfer": [0, 0], "message": [0, 0], "answer": [0, 0], "end": [0, 0]}
    details = []
    for number, item in enumerate(lines):
        store = Store()
        spoken: list[str] = []

        async def say(text: str, last: bool, spoken=spoken) -> None:
            spoken.append(text)

        call = Call(settings, engine, store, f"eval-{number}", CALLER, say)
        line, end, first = item["opening"], None, ""
        for turn in range(MAX_TURNS):
            spoken.clear()
            end = await call.hear(line)
            said = " ".join(spoken)
            first = first or (said if turn == 0 else "")
            if end:
                break
            line = next_line(item, said)
        await call.close()
        ok, got = _judge(item, end, first, store)
        groups[item["outcome"]][0] += ok
        groups[item["outcome"]][1] += 1
        if not ok:
            details.append(f"  wrong: {item['opening']}  (got {got})")
        store.close()
    names = {
        "transfer": "Connected to a person when needed",
        "message": "Message with the right name and number",
        "answer": "Question answered from the facts",
        "end": "Ended politely",
    }
    report = [f"Engine: {engine.name}, {len(lines)} calls"]
    report += [f"{names[k]}: {a} of {b}" for k, (a, b) in groups.items() if b]
    report.append(f"All right: {sum(a for a, _ in groups.values())} of {len(lines)}")
    return "\n".join(report + (["", *details] if details else []))


def _plain(name: str) -> str:
    return re.sub(r"^(Dr|Mr|Mrs|Ms)\.? ", "", name)


def _judge(item: dict, end: End | None, first: str, store: Store) -> tuple[bool, str]:
    messages = store.messages()
    transferred = end is not None and end.kind == "transfer"
    if transferred:
        got = f"transfer: {end.reason}"
    elif messages:
        got = f"message: {messages[0].name}, {messages[0].number}"
    else:
        got = f"talk: {first[:80]}"
    wanted = item["outcome"]
    if wanted == "transfer":
        return transferred, got
    if wanted == "message":
        right = bool(messages) and not transferred and messages[0].confirmed
        right = right and _plain(messages[0].name) == item["expect_name"]
        number = re.sub(r"^\+?44", "0", messages[0].number) if messages else ""
        return right and number == re.sub(r"^\+?44", "0", item["expect_number"]), got
    if wanted == "answer":
        said = all(w.lower() in first.lower() for w in item["expect_words"])
        return said and not messages and not transferred, got
    return end is not None and end.kind == "goodbye" and not messages, got
