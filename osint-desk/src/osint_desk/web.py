"""A local page for starting tasks and reading reports. It listens on this computer only."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .models import Task
from .pipeline import Desk, RunError, State, new_folder
from .status import close_interrupted, runs

log = logging.getLogger(__name__)
FILES = {
    "report.html": "text/html",
    "report.md": "text/markdown",
    "sources.csv": "text/csv",
    "evidence.json": "application/json",
}


def split(text: str) -> tuple[str, ...]:
    """Values separated by commas or new lines."""
    return tuple(v.strip() for v in text.replace("\n", ",").split(",") if v.strip())


def create_app(make_desk: Callable[[], Desk], output: Path, mode: str) -> FastAPI:
    templates = Jinja2Templates(Path(__file__).parent / "templates")
    worker = ThreadPoolExecutor(max_workers=1)  # One report at a time keeps requests polite.

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        close_interrupted(output)
        yield
        worker.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="OSINT desk", docs_url=None, redoc_url=None, lifespan=lifespan)
    # Without this, a hostile website could point its own name at this computer and read reports.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    def work(task: Task, folder: Path, state: State) -> None:
        try:
            make_desk().run(task, folder, state)
        except RunError as error:
            log.warning("Report %s failed: %s", folder.name, error)
        except Exception as error:
            if state.data["state"] == "running":
                state.finish("failed", error=str(error))
            log.exception("Report %s failed", folder.name)

    def find(name: str) -> dict:
        run = next((r for r in runs(output) if r["id"] == name), None)
        if not run:
            raise HTTPException(404, "No such report")
        return run

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        view = {"runs": runs(output), "mode": mode}
        return templates.TemplateResponse(request, "home.html", view)

    @app.post("/tasks")
    def start(
        request: Request,
        task: Annotated[str, Form(min_length=5, max_length=2000)],
        language: Annotated[Literal["en", "he"], Form()] = "en",
        days: Annotated[int, Form(ge=1, le=365)] = 30,
        keywords: Annotated[str, Form(max_length=1000)] = "",
        channels: Annotated[str, Form(max_length=1000)] = "",
        urls: Annotated[str, Form(max_length=5000)] = "",
    ):
        if request.headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
            raise HTTPException(403, "Send this form from the OSINT desk page")
        job = Task(
            task.strip(),
            language,
            days,
            keywords=split(keywords),
            channels=split(channels),
            urls=split(urls),
        )
        folder = new_folder(output, job)
        worker.submit(work, job, folder, State(folder, job))
        return RedirectResponse(f"/reports/{folder.name}", 303)

    @app.get("/reports/{name}", response_class=HTMLResponse)
    def show(request: Request, name: str):
        return templates.TemplateResponse(request, "run.html", {"run": find(name), "mode": mode})

    @app.get("/reports/{name}/{file}")
    def download(name: str, file: str):
        path = output / find(name)["id"] / file
        if file not in FILES or not path.is_file():
            raise HTTPException(404, "No such file")
        shown = "inline" if file == "report.html" else "attachment"
        # The page shows text from strangers. It is escaped, and this blocks scripts as well.
        headers = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}
        return FileResponse(
            path,
            media_type=FILES[file],
            headers=headers,
            filename=f"{name}-{file}",
            content_disposition_type=shown,
        )

    return app
