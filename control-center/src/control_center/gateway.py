"""A local stand-in for the Claude API. It holds the real key, counts cost and enforces budgets.

Bots get this address and a token of their own, so the real key never reaches them.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator

import httpx
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response, StreamingResponse

from .center import Center
from .prices import charges

log = logging.getLogger(__name__)

UPSTREAM = "https://api.anthropic.com"
OPENROUTER = "https://openrouter.ai/api"
MAX_BODY = 32_000_000
FREE = "messages/count_tokens"
PATHS = {"messages", FREE}
# Headers that belong to one connection, or that carry a key, are not passed on.
DROP_IN = {
    "host",
    "content-length",
    "connection",
    "transfer-encoding",
    "accept-encoding",
    "x-api-key",
    "authorization",
    "cookie",
}
DROP_OUT = {"content-length", "connection", "transfer-encoding", "content-encoding"}


def refuse(status: int, kind: str, message: str) -> JSONResponse:
    """An error in the shape the Claude SDKs understand."""
    # The SDK would otherwise retry some of these, and none of them gets better by itself.
    return JSONResponse(
        {"type": "error", "error": {"type": kind, "message": message}},
        status,
        headers={"x-should-retry": "false"},
    )


def for_openrouter(body: dict, headers: dict[str, str]) -> bytes:
    """The same request in OpenRouter's terms: its model name, and no `fallbacks`."""
    if "/" not in body["model"]:
        body["model"] = "anthropic/" + re.sub(r"(\d+)-(\d{1,2})$", r"\1.\2", body["model"])
    body.pop("fallbacks", None)
    betas = [b.strip() for b in headers.pop("anthropic-beta", "").split(",")]
    if kept := [b for b in betas if b and not b.startswith("server-side-fallback")]:
        headers["anthropic-beta"] = ",".join(kept)
    return json.dumps(body).encode()


class UsageReader:
    """Collects the usage block from a streamed response while it passes through."""

    def __init__(self) -> None:
        self.model = ""
        self.usage: dict = {}
        self._rest = b""

    def feed(self, chunk: bytes) -> None:
        *lines, self._rest = (self._rest + chunk).split(b"\n")
        for line in lines:
            if not line.startswith(b"data:"):
                continue
            try:
                event = json.loads(line[5:])
            except ValueError:
                continue
            if event.get("type") == "message_start":
                self.model = event["message"].get("model", "")
                self._merge(event["message"].get("usage"))
            elif event.get("type") == "message_delta":
                self._merge(event.get("usage"))

    def _merge(self, usage: dict | None) -> None:
        self.usage.update({k: v for k, v in (usage or {}).items() if v is not None})


def create_gateway(center: Center, client: httpx.AsyncClient, upstream: str = UPSTREAM):
    router = APIRouter(prefix="/gateway")

    def record(bot: str, asked_model: str, model: str, usage: dict) -> None:
        for item in charges(model or asked_model, usage):
            center.store.add_usage(bot, item.model, item.tokens_in, item.tokens_out, item.micros)

    @router.post("/v1/{path:path}")
    async def forward(path: str, request: Request) -> Response:
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
        bot = center.bot_for_token(request.headers.get("x-api-key") or bearer)
        if bot is None:
            return refuse(401, "authentication_error", "This is not a token of a connected bot.")
        if path not in PATHS:
            return refuse(404, "not_found_error", "The control center passes on /v1/messages only.")
        key = center.api_key()
        if not key or not center.uses_claude(bot):
            return refuse(403, "permission_error", "Claude is turned off for this bot.")
        if path != FREE and (reason := await run_in_threadpool(center.over_budget, bot)):
            return refuse(403, "permission_error", reason)

        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                return refuse(413, "request_too_large", "The request is larger than 32 MB.")
        try:
            asked = json.loads(body)
            asked_model = asked["model"] = str(asked["model"])
        except (ValueError, KeyError, TypeError):
            return refuse(400, "invalid_request_error", "The request has no model.")

        headers = {k: v for k, v in request.headers.items() if k not in DROP_IN}
        target, content = upstream, bytes(body)
        if key.startswith("sk-or-"):
            target, content = OPENROUTER, for_openrouter(asked, headers)
            headers["authorization"] = f"Bearer {key}"
        else:
            headers["x-api-key"] = key
        outgoing = client.build_request(
            "POST",
            f"{target}/v1/{path}",
            params=request.query_params,
            headers={**headers, "accept-encoding": "identity"},
            content=content,
        )
        try:
            incoming = await client.send(outgoing, stream=True)
        except httpx.HTTPError as error:
            log.warning("The Claude API could not be reached: %s", type(error).__name__)
            return JSONResponse(
                {
                    "type": "error",
                    "error": {"type": "api_error", "message": "The Claude API is unreachable."},
                },
                502,
            )
        out = {k: v for k, v in incoming.headers.items() if k not in DROP_OUT}

        if "text/event-stream" not in incoming.headers.get("content-type", ""):
            try:
                content = await incoming.aread()
            except httpx.HTTPError:
                return refuse(502, "api_error", "The Claude API stopped answering.")
            finally:
                await incoming.aclose()
            if incoming.is_success and path != FREE:
                try:
                    answer = json.loads(content)
                    model, usage = answer.get("model", ""), answer["usage"]
                except (ValueError, KeyError, TypeError, AttributeError):
                    log.error("A response for %s had no usage block and was not counted", bot)
                else:
                    await run_in_threadpool(record, bot, asked_model, model, usage)
            return Response(content, incoming.status_code, out)

        async def relay() -> AsyncIterator[bytes]:
            reader = UsageReader()
            try:
                async for chunk in incoming.aiter_bytes():
                    reader.feed(chunk)
                    yield chunk
            finally:
                # Also runs when the bot hangs up, because those tokens are billed too.
                if reader.usage:
                    record(bot, asked_model, reader.model, reader.usage)
                await incoming.aclose()

        return StreamingResponse(relay(), incoming.status_code, out)

    return router
