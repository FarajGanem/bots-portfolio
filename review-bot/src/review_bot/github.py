"""Pull requests on GitHub: read the change, post one review."""

from __future__ import annotations

import base64
import logging
import re
from dataclasses import dataclass

import httpx

from .diff import FileDiff, parse_hunks
from .findings import Finding
from .review import Review, comment, summary

log = logging.getLogger(__name__)

MARK = "<!-- review-bot {} -->"
KEY = re.compile(r"<!-- review-bot key=(\w+) -->")
HEAD = re.compile(r"<!-- review-bot head=(\w+) -->")
MAX_PAGES = 30  # GitHub lists at most 3,000 files


class GitHubError(Exception):
    """GitHub refused a request or could not be reached."""


@dataclass(frozen=True)
class PullRequest:
    repo: str
    number: int
    title: str
    body: str
    head: str
    draft: bool
    labels: tuple[str, ...]


class GitHub:
    def __init__(self, token: str, api: str = "https://api.github.com"):
        self._http = httpx.Client(
            base_url=api,
            timeout=30,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "review-bot",
            },
        )
        self._me: str | None = None

    def _call(self, method: str, path: str, **options) -> httpx.Response:
        try:
            response = self._http.request(method, path, **options)
        except httpx.HTTPError as error:
            raise GitHubError(f"GitHub could not be reached: {error}") from error
        if response.is_error:
            try:
                message = response.json().get("message", "")
            except ValueError:
                message = ""
            raise GitHubError(f"GitHub answered {response.status_code}: {message or path}")
        return response

    def _pages(self, path: str) -> list[dict]:
        items: list[dict] = []
        for page in range(1, MAX_PAGES + 1):
            batch = self._call("GET", path, params={"per_page": 100, "page": page}).json()
            items += batch
            if len(batch) < 100:
                break
        return items

    @property
    def me(self) -> str:
        """The account that the token belongs to. The token of a workflow has no user."""
        if self._me is None:
            try:
                self._me = self._call("GET", "/user").json()["login"]
            except GitHubError:
                self._me = "github-actions[bot]"
        return self._me

    @staticmethod
    def _pull(repo: str, data: dict) -> PullRequest:
        return PullRequest(
            repo,
            data["number"],
            data["title"],
            data["body"] or "",
            data["head"]["sha"],
            bool(data.get("draft")),
            tuple(x["name"] for x in data["labels"]),
        )

    def pull(self, repo: str, number: int) -> PullRequest:
        return self._pull(repo, self._call("GET", f"/repos/{repo}/pulls/{number}").json())

    def open_pulls(self, repo: str) -> list[PullRequest]:
        return [self._pull(repo, x) for x in self._pages(f"/repos/{repo}/pulls")]

    def files(self, pull: PullRequest) -> list[FileDiff]:
        found = []
        for item in self._pages(f"/repos/{pull.repo}/pulls/{pull.number}/files"):
            if item["status"] == "removed":
                found.append(FileDiff(item["filename"], deleted=True))
            else:  # A missing patch means a binary or very large file.
                found.append(parse_hunks(item["filename"], item.get("patch") or ""))
        return found

    def read(self, pull: PullRequest, path: str) -> str | None:
        """The whole file as it is in the pull request, or None when it cannot be read."""
        url = httpx.URL(f"/repos/{pull.repo}/contents/{path}")
        try:
            data = self._call("GET", str(url), params={"ref": pull.head}).json()
            return base64.b64decode(data["content"]).decode("utf-8")
        except (GitHubError, KeyError, TypeError, UnicodeDecodeError, ValueError) as error:
            log.warning("Reading only the changed part of %s: %s", path, error)
            return None

    def reviewed(self, pull: PullRequest) -> bool:
        """Whether this bot already reviewed the newest commit."""
        reviews = self._pages(f"/repos/{pull.repo}/pulls/{pull.number}/reviews")
        heads = {m for r in reviews if self._mine(r) for m in HEAD.findall(r["body"] or "")}
        return pull.head in heads

    def _mine(self, item: dict) -> bool:
        # Anyone can write the marker in a comment, so only the bot's own comments count.
        return (item.get("user") or {}).get("login") == self.me

    def publish(self, pull: PullRequest, result: Review, limit: int = 10) -> int:
        """Post one review with inline comments. Returns how many comments are new."""
        existing = self._pages(f"/repos/{pull.repo}/pulls/{pull.number}/comments")
        known = {k for c in existing if self._mine(c) for k in KEY.findall(c["body"] or "")}
        shown = result.findings[:limit]
        fresh = [f for f in shown if f.key not in known]
        text = summary(result, len(fresh), len(result.findings) - len(shown))
        body = {
            "commit_id": pull.head,
            "event": "COMMENT",  # The bot never approves and never blocks a merge.
            "body": f"{text}\n\n{MARK.format(f'head={pull.head}')}",
            "comments": [self._comment(f) for f in fresh],
        }
        path = f"/repos/{pull.repo}/pulls/{pull.number}/reviews"
        try:
            self._call("POST", path, json=body)
        except GitHubError as error:
            if "422" not in str(error) or not fresh:
                raise
            log.warning("GitHub refused the inline comments, posting them as text: %s", error)
            listed = "\n\n".join(f"**`{f.path}:{f.line}`**\n\n{comment(f)}" for f in fresh)
            body |= {"comments": [], "body": f"{body['body']}\n\n{listed}"}
            self._call("POST", path, json=body)
        return len(fresh)

    @staticmethod
    def _comment(finding: Finding) -> dict:
        end = finding.end_line or finding.line
        place = {"path": finding.path, "line": end, "side": "RIGHT"}
        if end != finding.line:
            place |= {"start_line": finding.line, "start_side": "RIGHT"}
        return {**place, "body": f"{comment(finding)}\n\n{MARK.format(f'key={finding.key}')}"}
