"""One report from start to finish: plan, collect, select, assess, write."""

from __future__ import annotations

import datetime as dt
import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .analyst import Analyst, OfflineAnalyst, ScopeError
from .collect import telegram_account, telegram_public, web
from .config import Source, Sources
from .evidence import hits, select
from .llm import LLMError
from .models import Item, Plan, Report, Task
from .net import Fetcher, FetchError, clean
from .output import save

MAX_PAGES = 40


class RunError(Exception):
    """The report could not be made. The message is shown to the person."""


def new_folder(output: Path, task: Task) -> Path:
    """A folder such as 2026-12-27-0930-npm-attacks. The name is safe to use in a web address."""
    words = re.findall(r"[a-z0-9]+", task.text.lower())
    slug = "-".join(words)[:40].strip("-") or "report"
    base = f"{dt.datetime.now():%Y-%m-%d-%H%M}-{slug}"
    for number in range(1, 1000):
        folder = output / (base if number == 1 else f"{base}-{number}")
        try:
            folder.mkdir(parents=True)
        except FileExistsError:
            continue
        return folder
    raise RunError("no free folder name")


class State:
    """Progress in run.json, so that the web page and the control center can follow a report."""

    def __init__(self, folder: Path, task: Task, say: Callable[[str], None] = lambda text: None):
        self.path = folder / "run.json"
        self.say = say
        self.data = {
            "id": folder.name,
            "title": task.text[:120],
            "language": task.language,
            "state": "running",
            "started": dt.datetime.now(dt.UTC).isoformat(),
            "steps": [],
        }
        self._save()

    def step(self, text: str) -> None:
        self.data["steps"].append(text)
        self._save()
        self.say(text)

    def finish(self, state: str, **more) -> None:
        self.data |= {"state": state, "finished": dt.datetime.now(dt.UTC).isoformat(), **more}
        self._save()

    def _save(self) -> None:
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(self.path)


@dataclass
class Desk:
    sources: Sources
    fetcher: Fetcher
    analyst: Analyst | OfflineAnalyst
    session: Path = Path("telegram-session/account")

    def run(self, task: Task, folder: Path, state: State) -> Report:
        try:
            report = self._run(task, state)
            save(report, folder)
        except (ScopeError, LLMError, RunError) as error:
            state.finish("failed", error=str(error), cost=self.analyst.cost)
            raise RunError(str(error)) from error
        except Exception:
            state.finish("failed", error="Unexpected error. See the program's log.")
            raise
        state.finish(
            "done",
            title=report.plan.title,
            assessed=report.assessed,
            findings=len(report.findings),
            items=len(report.items),
            cost=report.cost,
        )
        return report

    def _run(self, task: Task, state: State) -> Report:
        state.step("Planning the collection")
        plan = self.analyst.plan(task)
        limits: list[str] = []
        raw = self._collect(task, plan, limits, state)
        items = select(raw, task, plan.keywords, needed=plan.needed)
        state.step(f"Collected {len(raw)} items, kept {len(items)} that fit the task")
        report = Report(task, plan, self.analyst.name, items, limits=limits, seen=len(raw))
        if items:
            state.step("Writing and checking the assessment")
            self.analyst.assess(report)
        report.cost = self.analyst.cost
        return report

    def _collect(self, task: Task, plan: Plan, limits: list[str], state: State) -> list[Item]:
        items: list[Item] = []
        to_open: list[dict] = [{"url": url, "requested": True} for url in task.urls]

        if task.use_feeds and self.sources.feeds:
            state.step(f"Reading {len(self.sources.feeds)} news feeds")
            for feed in self.sources.feeds:
                try:
                    entries = web.read_feed(self.fetcher, feed)
                except FetchError as error:
                    limits.append(f"{feed.name}: {error}")
                    continue
                for entry in entries:
                    if entry.published and entry.published < task.since:
                        continue
                    items.append(entry)
                    if hits(f"{entry.title}\n{entry.text}", plan.keywords) >= plan.needed:
                        to_open.append(
                            {
                                "url": entry.url,
                                "source": entry.source,
                                "title": entry.title,
                                "published": entry.published,
                                "reliability": entry.reliability,
                            }
                        )
        if task.use_search:
            state.step("Searching the web")
            to_open += self._search(task, plan, limits)
        items += self._open_pages(to_open, limits, state)

        channels = {telegram_name(c.name): c for c in self.sources.channels}
        for name in task.channels:
            channels.setdefault(telegram_name(name), Source(name))
        for channel in channels.values():
            state.step(f"Reading the Telegram channel {channel.name}")
            try:
                found = telegram_public.read_channel(
                    self.fetcher, channel.name, task.since, channel.reliability
                )
                items += found
                if not found:
                    limits.append(f"Telegram, {channel.name}: no messages in this period")
            except FetchError as error:
                limits.append(f"Telegram, {channel.name}: {error}")

        groups = {telegram_name(g.name): (g.name, g.reliability) for g in self.sources.groups}
        for name in task.groups:
            groups.setdefault(telegram_name(name), (name, "F"))
        if groups:
            state.step(f"Reading {len(groups)} Telegram groups with your account")
            wanted = list(groups.values())
            try:
                found, missing = telegram_account.read_groups(self.session, wanted, task.since)
                items += found
                limits += [f"Telegram, {n}: your account does not belong to it" for n in missing]
            except FetchError as error:
                limits.append(f"Telegram groups: {error}")
        return items

    def _search(self, task: Task, plan: Plan, limits: list[str]) -> list[dict]:
        found: list[dict] = []
        if plan.searches:
            try:
                results = self.analyst.search(plan, task)
                found += [{**result, "requested": True} for result in results]
            except LLMError as error:
                limits.append(f"Web search through OpenRouter: {error}")
        for name, search in (
            ("GDELT news search", web.search_gdelt),
            ("Hacker News search", web.search_hacker_news),
        ):
            for query in plan.searches[:3]:
                try:
                    found += search(self.fetcher, query, task.days)
                except FetchError as error:
                    limits.append(f"{name}: {error}")
                    break
        return found

    def _open_pages(self, to_open: list[dict], limits: list[str], state: State) -> list[Item]:
        unique: dict[str, dict] = {}
        for page in to_open:
            try:
                page["url"] = clean(page["url"])
            except ValueError:
                continue
            if page["url"]:
                unique.setdefault(page["url"], page)
        if unique:
            state.step(f"Opening {min(len(unique), MAX_PAGES)} pages")
        if len(unique) > MAX_PAGES:
            limits.append(f"{len(unique) - MAX_PAGES} more pages were found but not opened")
        items = []
        failed: dict[str, list[str]] = defaultdict(list)
        for page in list(unique.values())[:MAX_PAGES]:
            known = {key: value for key, value in page.items() if key not in {"url", "excerpt"}}
            try:
                items.append(web.read_page(self.fetcher, page["url"], self.sources, **known))
            except FetchError as error:
                failed[str(error)].append(web.domain_of(page["url"]) or page["url"])
                if page.get("excerpt"):  # The search engine's own extract is better than nothing.
                    items.append(self._from_excerpt(page))
        for reason, places in failed.items():
            names = ", ".join(dict.fromkeys(places))
            pages = "1 page" if len(places) == 1 else f"{len(places)} pages"
            limits.append(f"{pages} not opened, {reason}: {names}")
        return items

    def _from_excerpt(self, page: dict) -> Item:
        domain = web.domain_of(page["url"])
        letter = self.sources.rating_for(domain)
        title, text = page["title"] or page["url"], page["excerpt"]
        item = Item("page", domain, domain, page["url"], title, text, None, letter)
        item.excerpt_only = item.requested = True
        return item


def telegram_name(name: str) -> str:
    return name.strip().rstrip("/").split("/")[-1].removeprefix("@").casefold()
