"""The webhook that receives leads, and the inbox page where people answer them."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from .models import LeadIn
from .office import LeadOffice

MAX_BODY = 32_000
TOLERANCE = 300
USER = "sales"
BASIC = HTTPBasic(auto_error=False)
TIERS = {"hot": 0, "warm": 1, "cold": 2, "not a lead": 3}


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def is_signed(secret: str, timestamp: str, signature: str, body: bytes) -> bool:
    try:
        fresh = abs(time.time() - int(timestamp)) <= TOLERANCE
    except ValueError:
        return False
    expected = sign(secret, timestamp, body)
    return fresh and hmac.compare_digest(expected.encode(), signature.encode())


async def read_body(request: Request) -> bytes:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise HTTPException(413, "The lead is too large")
    return body


def create_app(office: LeadOffice, secret: str, password: str | None = None) -> FastAPI:
    if not secret:
        raise ValueError("A webhook secret is required")
    templates = Jinja2Templates(Path(__file__).parent / "templates")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Finish leads that were saved just before the last shutdown.
        await run_in_threadpool(office.process_waiting)
        yield

    app = FastAPI(title="Lead bot", docs_url=None, redoc_url=None, lifespan=lifespan)

    def signed_in(credentials: Annotated[HTTPBasicCredentials | None, Depends(BASIC)]) -> None:
        if password is None:
            return
        given = credentials or HTTPBasicCredentials(username="", password="")
        user_ok = secrets.compare_digest(given.username.encode(), USER.encode())
        password_ok = secrets.compare_digest(given.password.encode(), password.encode())
        if not (user_ok and password_ok):
            raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})

    def same_site(request: Request) -> None:
        """Refuse forms that another website submits with the user's session."""
        if request.headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
            raise HTTPException(403, "Send this form from the inbox page")

    @app.post("/leads")
    async def receive(request: Request, background: BackgroundTasks) -> JSONResponse:
        body = await read_body(request)
        timestamp = request.headers.get("x-timestamp", "")
        if not is_signed(secret, timestamp, request.headers.get("x-signature", ""), body):
            raise HTTPException(401, "Not authorized")
        try:
            lead = LeadIn.model_validate_json(body)
        except ValidationError as error:
            problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
            return JSONResponse({"errors": problems}, 422)
        is_new = await run_in_threadpool(office.store.add, lead)
        if is_new:
            background.add_task(office.process_waiting)
        return JSONResponse({"status": "saved" if is_new else "already saved"}, 202)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(signed_in)])
    def inbox(request: Request, owner: str = ""):
        clock = office.store.clock()
        rows = office.store.all()
        owners = sorted({r.decision.owner for r in rows if r.decision})
        if owner:
            rows = [r for r in rows if r.decision and r.decision.owner == owner]

        def waited(row) -> int:
            return int((clock - row.received_at).total_seconds() // 60)

        def order(row) -> tuple:
            tier = TIERS[row.decision.tier] if row.decision else -1
            return (row.status == "done", tier, row.received_at)

        view = {
            "company": office.settings.company,
            "rows": sorted(rows, key=order),
            "owners": owners,
            "owner": owner,
            "waited": waited,
            "late_after": office.settings.hot_reply_minutes,
        }
        return templates.TemplateResponse(request, "inbox.html", view)

    @app.get("/leads/{number}", response_class=HTMLResponse, dependencies=[Depends(signed_in)])
    def show(request: Request, number: int):
        row = office.store.get(number)
        if row is None:
            raise HTTPException(404, "No such lead")
        view = {"company": office.settings.company, "row": row}
        return templates.TemplateResponse(request, "lead.html", view)

    @app.post("/leads/{number}/done", dependencies=[Depends(signed_in), Depends(same_site)])
    def done(number: int, reply: Annotated[str, Form(max_length=10_000)] = ""):
        if office.store.get(number) is None:
            raise HTTPException(404, "No such lead")
        office.store.finish(number, reply.replace("\r\n", "\n"))
        return RedirectResponse("/", 303)

    return app
