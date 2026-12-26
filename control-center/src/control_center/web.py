"""The pages of the control center. They answer only to a browser on this computer."""

from __future__ import annotations

import asyncio
import datetime as dt
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.datastructures import UploadFile
from starlette.types import ASGIApp, Receive, Scope, Send

from .center import Bot, Center, CenterError
from .gateway import UPSTREAM, create_gateway

HERE = Path(__file__).parent
MAX_UPLOAD = 100_000_000
POLICY = "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"


class LocalOnly:
    """Refuse requests that a web page on another site sends to this computer.

    The host check stops DNS rebinding. The origin check stops forms and scripts of other sites.
    """

    def __init__(self, app: ASGIApp, port: int):
        self.app = app
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _refusal(self, scope: Scope) -> str:
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        host = headers.get("host", "")
        if host not in self.hosts:
            return "Open the control center at http://127.0.0.1 or http://localhost."
        if scope["method"] in {"GET", "HEAD"}:
            return ""
        origin, site = headers.get("origin"), headers.get("sec-fetch-site", "same-origin")
        if (origin and origin != f"http://{host}") or site not in {"same-origin", "none"}:
            return "Send this form from the control center itself."
        if int(headers.get("content-length") or 0) > MAX_UPLOAD:
            return "Uploads can be 100 MB at most."
        return ""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if refusal := self._refusal(scope):
            await Response(refusal, 403, media_type="text/plain")(scope, receive, send)
            return

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message["headers"],
                    (b"content-security-policy", POLICY.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"same-origin"),
                ]
            await send(message)

        await self.app(scope, receive, send_with_headers)


def ago(moment: dt.datetime | None) -> str:
    if moment is None:
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.UTC)
    seconds = (dt.datetime.now(dt.UTC) - moment).total_seconds()
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            number = int(seconds // size)
            return f"{number} {unit}{'s' if number > 1 else ''} ago"
    return "just now"


def money(micros: float) -> str:
    dollars = micros / 1e6
    return f"${dollars:,.4f}" if 0 < dollars < 0.1 else f"${dollars:,.2f}"


def file_size(path: Path) -> str:
    size = path.stat().st_size
    return f"{size / 1e6:.1f} MB" if size >= 1e6 else f"{max(1, round(size / 1e3))} KB"


def file_url(bot: Bot, path: Path) -> str:
    return f"/bots/{bot.name}/files/{quote(path.relative_to(bot.data / 'output').as_posix())}"


STATES = {
    "running": ("good", "Running"),
    "starting": ("wait", "Starting"),
    "restarting": ("wait", "Restarting"),
    "not responding": ("bad", "Not responding"),
    "failed": ("bad", "Failed"),
    "stopped": ("off", "Stopped"),
}


def create_app(
    center: Center, client: httpx.AsyncClient | None = None, upstream: str = UPSTREAM
) -> FastAPI:
    # Long answers can take minutes to begin, so only connecting has a short limit.
    client = client or httpx.AsyncClient(timeout=httpx.Timeout(600, connect=15))
    messages: dict[str, tuple[str, str]] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await run_in_threadpool(center.start)
        yield
        await run_in_threadpool(center.close)
        await client.aclose()

    app = FastAPI(title="Control center", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(LocalOnly, port=center.port)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.include_router(create_gateway(center, client, upstream))

    templates = Jinja2Templates(HERE / "templates")
    templates.env.globals["file_url"] = file_url
    templates.env.filters |= {"ago": ago, "money": money, "file_size": file_size}

    def badge(bot: Bot) -> tuple[str, str]:
        if not bot.is_installed:
            return "off", "Not installed"
        if bot.service is None:
            return ("wait", "Working") if bot.busy.locked() else ("ready", "Ready")
        if bot.service.state == "stopped" and center.missing(bot):
            return "off", "Needs setup"
        return STATES[bot.service.state]

    def page(request: Request, name: str, **values) -> HTMLResponse:
        shown = messages.pop(request.query_params.get("m", ""), None)
        running = sum(b.service is not None and b.service.is_on for b in center.bots.values())
        view = {"center": center, "badge": badge, "message": shown, "running": running}
        return templates.TemplateResponse(request, name, view | values)

    def go(path: str, text: str = "", kind: str = "good") -> RedirectResponse:
        if text:
            if len(messages) > 100:
                messages.clear()
            number = secrets.token_hex(6)
            messages[number] = (kind, text)
            path += f"?m={number}"
        return RedirectResponse(path, 303)

    @app.exception_handler(CenterError)
    async def explain(request: Request, error: CenterError):
        if request.method == "GET":
            return page(request, "problem.html", text=str(error))
        name = request.path_params.get("name")
        return go(f"/bots/{name}" if name in center.bots else "/", str(error), "bad")

    # Pages

    @app.get("/", response_class=HTMLResponse)
    def overview(request: Request):
        waiting = [(b, item) for b in center.bots.values() for item in center.attention(b)]
        oldest = dt.datetime.min.replace(tzinfo=dt.UTC)

        def newest_first(pair) -> dt.datetime:
            at = pair[1].at
            return at.replace(tzinfo=at.tzinfo or dt.UTC) if at else oldest

        waiting.sort(key=newest_first, reverse=True)
        broken = [b for b in center.bots.values() if b.service and b.service.problem]
        silent = [b for b in center.bots.values() if b.status_problem]
        stopped = {b.name: r for b in center.bots.values() if (r := center.over_budget(b.name))}
        return page(
            request,
            "overview.html",
            waiting=waiting,
            broken=broken,
            silent=silent,
            over=sorted(set(stopped.values())) if center.api_key() else [],
        )

    @app.get("/bots/{name}", response_class=HTMLResponse)
    def show_bot(request: Request, name: str):
        bot = center.bot(name)
        settings = [(s, *center.setting(bot, s)) for s in bot.manifest.settings]
        return page(
            request,
            "bot.html",
            bot=bot,
            settings=settings,
            waiting=center.attention(bot),
            runs=center.store.runs(name, 10),
            files=center.files(bot),
        )

    @app.get("/bots/{name}/files/{path:path}")
    def download(name: str, path: str):
        file = center.file(center.bot(name), path)
        return FileResponse(file, filename=file.name, content_disposition_type="attachment")

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def show_run(request: Request, run_id: int):
        run = center.store.run(run_id)
        if run is None or run.bot not in center.bots:
            raise CenterError("There is no such run.")
        bot = center.bot(run.bot)
        return page(request, "run.html", run=run, bot=bot, task=bot.manifest.task(run.task))

    @app.get("/claude", response_class=HTMLResponse)
    def claude(request: Request):
        days = center.store.usage_by_day()
        return page(
            request,
            "claude.html",
            days=days,
            top=max(micros for _, micros in days),
            table=center.store.usage_by_model(),
            source=center.settings.get("claude", "api_key") and "saved here",
        )

    @app.get("/activity", response_class=HTMLResponse)
    def activity(request: Request):
        return page(
            request, "activity.html", events=center.store.events(), runs=center.store.runs()
        )

    # Actions

    @app.post("/stop-all")
    def stop_all():
        center.stop_all()
        return go("/", "Every service and task was stopped.")

    @app.post("/refresh")
    def refresh():
        center.refresh_all()
        return go("/")

    @app.post("/bots/{name}/service/{action}")
    def service(name: str, action: str):
        actions = {
            "start": center.start_service,
            "stop": center.stop_service,
            "restart": center.restart_service,
        }
        if action not in actions:
            raise CenterError("Unknown action.")
        actions[action](name)
        return go(f"/bots/{name}")

    @app.post("/bots/{name}/settings")
    async def save_settings(request: Request, name: str):
        bot, form = center.bot(name), await request.form()

        def save() -> None:
            for item in bot.manifest.settings:
                section = f"bot:{name}"
                value = str(form.get(item.name, "")).strip()
                if form.get(f"clear:{item.name}"):
                    center.settings.set(section, item.name, None)
                elif value and "\0" not in value:
                    center.settings.set(section, item.name, value)
                elif item.name in form and not item.secret:
                    center.settings.set(section, item.name, None)

        await run_in_threadpool(save)
        note = " Restart the service to use them." if bot.service and bot.service.is_on else ""
        return go(f"/bots/{name}", f"Settings saved.{note}")

    @app.post("/bots/{name}/tasks/{task_id}")
    async def run_task(request: Request, name: str, task_id: str):
        bot = center.bot(name)
        task = bot.manifest.task(task_id)
        if task is None:
            raise CenterError("There is no such task.")
        inputs: dict[str, str] = {}
        async with request.form(max_files=200, max_fields=100) as form:
            for item in task.inputs:
                if item.type in {"text", "choice"}:
                    inputs[item.name] = str(form.get(item.name, ""))
                    continue
                uploads = [
                    f for f in form.getlist(item.name) if isinstance(f, UploadFile) and f.filename
                ]
                saved = [
                    await run_in_threadpool(
                        center.save_upload, bot, item.folder, upload.filename, upload.file
                    )
                    for upload in uploads
                ]
                if saved:
                    whole = item.type == "files"
                    inputs[item.name] = str(saved[0].parent if whole else saved[0])
        run_id = await run_in_threadpool(center.run_task, name, task_id, inputs)
        for _ in range(15):
            # Most tasks are quick. Waiting a moment shows the result at once.
            await asyncio.sleep(0.2)
            run = await run_in_threadpool(center.store.run, run_id)
            if run.ended_at:
                break
        return go(f"/runs/{run_id}")

    @app.post("/runs/{run_id}/cancel")
    def cancel(run_id: int):
        center.cancel(run_id)
        return go(f"/runs/{run_id}")

    @app.post("/bots/{name}/dismiss")
    async def dismiss(request: Request, name: str):
        form = await request.form()
        await run_in_threadpool(
            center.store.dismiss, center.bot(name).name, str(form.get("item", ""))
        )
        return go("/" if form.get("from") == "overview" else f"/bots/{name}")

    @app.post("/claude")
    async def save_claude(request: Request):
        form = await request.form()

        def amount(field: str) -> float | None:
            text = str(form.get(field, "")).strip()
            if not text:
                return None
            try:
                value = float(text)
            except ValueError:
                value = -1
            if not 0 <= value <= 1_000_000:
                raise CenterError("A budget is a number of dollars, for example 10.")
            return value

        def save() -> None:
            limits = {name: amount(f"budget:{name}") for name in ["total", *center.bots]}
            for name, limit in limits.items():
                center.settings.set("budget", name, limit)
            for name in center.bots:
                center.settings.set("claude-on", name, bool(form.get(f"on:{name}")))
            if key := str(form.get("api_key", "")).strip():
                center.settings.set("claude", "api_key", key)
            elif form.get("clear_key"):
                center.settings.set("claude", "api_key", None)

        await run_in_threadpool(save)
        on = any(b.service and b.service.is_on for b in center.bots.values())
        note = " Budgets apply at once. Restart running services to switch Claude on or off."
        return go("/claude", f"Saved.{note if on else ''}")

    return app
