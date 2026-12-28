"""The control center: knows every bot, and starts, stops, checks and runs them."""

from __future__ import annotations

import contextlib
import datetime as dt
import hmac
import logging
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import psutil
from pydantic import BaseModel, Field, ValidationError

from .manifest import Manifest, Setting, Task, executable, fill, fill_args, find_manifests
from .process import ServiceProcess, spawn, stop_tree
from .store import Settings, Store

log = logging.getLogger(__name__)

DEFAULT_BUDGET = 10.0
KEYS = ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY")
STATUS_TIMEOUT = 10
STATUS_EVERY = 60
TASK_TIMEOUT = 30 * 60
MAX_OUTPUT = 200_000


class CenterError(Exception):
    """A request that cannot be carried out, with a message for the person who made it."""


class Action(BaseModel):
    task: str
    inputs: dict[str, str] = {}
    label: str = ""


class Attention(BaseModel):
    id: str
    title: str
    detail: str = ""
    at: dt.datetime | None = None
    page: str = Field(default="", pattern=r"^(/.*)?$")
    action: Action | None = None


class Count(BaseModel):
    label: str
    value: int | float | str


class Status(BaseModel):
    """What a bot's status command prints."""

    ok: bool
    mode: str = ""
    counts: list[Count] = []
    attention: list[Attention] = []


@dataclass
class Bot:
    folder: Path
    manifest: Manifest
    data: Path
    service: ServiceProcess | None = None
    status: Status | None = None
    status_problem: str = ""
    checking: threading.Lock = field(default_factory=threading.Lock)
    busy: threading.Lock = field(default_factory=threading.Lock)

    @property
    def name(self) -> str:
        return self.manifest.name

    @property
    def is_installed(self) -> bool:
        return executable(self.folder, self.manifest.command).is_file()


def read_env_file(path: Path) -> dict[str, str]:
    """The bot's own .env. Values set in the control center win over it."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line and line.strip()[0] != "#")
    return {k.strip(): v.strip().strip("\"'") for k, v in pairs if v.strip().strip("\"'")}


def is_listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


class Center:
    def __init__(self, root: Path, data: Path, port: int = 8700, offline: bool = False):
        self.root = root.resolve()
        self.data = data.resolve()
        self.port = port
        self.offline = offline
        """Keep every bot away from the Claude API, whatever the settings say."""
        self.data.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.settings = Settings(self.data / "settings.json")
        self._claim()
        self.store = Store(self.data / "control-center.db")
        self.store.close_interrupted_runs()
        self._stopping = threading.Event()
        self._tasks: dict[int, subprocess.Popen] = {}
        self._cancelled: set[int] = set()
        self._start_lock = threading.RLock()

        manifests, self.problems = find_manifests(self.root)
        self.bots: dict[str, Bot] = {}
        for folder, manifest in manifests:
            self.bots[manifest.name] = self._connect(folder, manifest)

    def _connect(self, folder: Path, manifest: Manifest) -> Bot:
        bot = Bot(folder, manifest, self.data / "bots" / manifest.name)
        (bot.data / "output").mkdir(parents=True, exist_ok=True)
        for task in manifest.tasks:
            for item in task.inputs:
                if item.folder:
                    (bot.data / item.folder).mkdir(parents=True, exist_ok=True)
        if manifest.service:
            service = manifest.service
            health = f"http://127.0.0.1:{service.port}{service.health}" if service.health else ""
            bot.service = ServiceProcess(
                bot.name,
                launch=lambda: self._launch_service(bot),
                health_url=health if service.port else "",
                clean=self.clean,
                on_event=lambda text: self._service_event(bot, text),
            )
        return bot

    # One control center per data folder

    def _claim(self) -> None:
        """Refuse to share the data folder, and end services that a crash left behind."""
        owner = self.settings.get("process", "control-center", None)
        if owner and owner[0] != os.getpid() and _same_process(*owner):
            raise CenterError(f"The control center is already running (process {owner[0]}).")
        for pid, created in self.settings.get("process", "services", []):
            if _same_process(pid, created):
                stop_tree(psutil.Process(pid))
        self.settings.set("process", "services", [])
        me = psutil.Process()
        self.settings.set("process", "control-center", [me.pid, me.create_time()])

    def _remember_services(self, process: subprocess.Popen) -> None:
        with self._start_lock:
            alive = [p for p in self.settings.get("process", "services", []) if _same_process(*p)]
            with contextlib.suppress(psutil.Error):
                alive.append([process.pid, psutil.Process(process.pid).create_time()])
            self.settings.set("process", "services", alive)

    # Life cycle

    def start(self) -> None:
        """Resume the services that were on, and keep the overview up to date."""
        for bot in self.bots.values():
            if bot.service and self.settings.get("service", bot.name, False):
                try:
                    self.start_service(bot.name)
                except CenterError as error:
                    self.store.add_event(bot.name, f"Not resumed: {error}")
        threading.Thread(target=self._poll, daemon=True).start()

    def close(self) -> None:
        """Stop everything, but remember which services should resume next time."""
        self._stopping.set()
        self._stop_processes()
        self.settings.set("process", "control-center", None)
        self.store.close()

    def _stop_processes(self) -> None:
        for run_id in list(self._tasks):
            self.cancel(run_id)
        services = [b.service for b in self.bots.values() if b.service]
        if services:
            with ThreadPoolExecutor(len(services)) as pool:
                list(pool.map(ServiceProcess.stop, services))

    def stop_all(self) -> None:
        for bot in self.bots.values():
            if bot.service:
                self.settings.set("service", bot.name, None)
        self._stop_processes()
        self.store.add_event("", "Everything was stopped")

    def _poll(self) -> None:
        self.refresh_all()
        while not self._stopping.wait(STATUS_EVERY):
            # A bot without a running service changes only through tasks, which refresh it.
            self.refresh_all(only_running=True)

    def refresh_all(self, only_running: bool = False) -> None:
        names = [
            b.name for b in self.bots.values() if not only_running or b.service and b.service.is_on
        ]
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(self.refresh, names))

    # Settings

    def bot(self, name: str) -> Bot:
        if name not in self.bots:
            raise CenterError(f"There is no bot called {name}.")
        return self.bots[name]

    def api_key(self) -> str:
        """A Claude API key, or an OpenRouter key, which starts with sk-or-."""
        if self.offline:
            return ""
        saved = self.settings.get("claude", "api_key")
        return saved or next(filter(None, (os.environ.get(name) for name in KEYS)), "")

    def uses_claude(self, name: str) -> bool:
        return bool(self.api_key()) and self.settings.get("claude-on", name, True)

    def token(self, name: str) -> str:
        """The stand-in key a bot gets instead of the real one."""
        with self._start_lock:
            token = self.settings.get("tokens", name)
            if not token:
                token = f"bot-{secrets.token_urlsafe(32)}"
                self.settings.set("tokens", name, token)
        return token

    def bot_for_token(self, token: str) -> str | None:
        for name in self.bots:
            saved = self.settings.get("tokens", name)
            if saved and hmac.compare_digest(saved.encode(), token.encode()):
                return name
        return None

    def setting(self, bot: Bot, item: Setting) -> tuple[str, str]:
        """The value of a setting, and where it comes from."""
        if value := self.settings.get(f"bot:{bot.name}", item.name):
            return value, "control center"
        if value := read_env_file(bot.folder / ".env").get(item.name):
            return value, ".env"
        if item.generate:
            with self._start_lock:
                value = self.settings.get(f"bot:{bot.name}", item.name) or secrets.token_hex(32)
                self.settings.set(f"bot:{bot.name}", item.name, value)
            return value, "control center"
        return fill(item.default, self._places(bot)), "default" if item.default else ""

    def missing(self, bot: Bot) -> list[Setting]:
        return [s for s in bot.manifest.settings if s.required and not self.setting(bot, s)[0]]

    def _places(self, bot: Bot) -> dict[str, str]:
        port = bot.manifest.service.port if bot.manifest.service else None
        return {
            "data": str(bot.data),
            "output": str(bot.data / "output"),
            "port": str(port or ""),
        }

    def _values(self, bot: Bot) -> dict[str, str]:
        saved = {s.name: self.setting(bot, s)[0] for s in bot.manifest.settings}
        return {**saved, **self._places(bot)}

    def environment(self, bot: Bot) -> dict[str, str]:
        ours = ("ANTHROPIC_", "OPENROUTER_", "VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME")
        env = {k: v for k, v in os.environ.items() if not k.startswith(ours)}
        values = self._values(bot)
        env |= {s.name: values[s.name] for s in bot.manifest.settings if values[s.name]}
        env |= {k: fill(v, values) for k, v in bot.manifest.env.items()}
        # An empty key also keeps the bot from picking one up from its own .env file.
        env |= dict.fromkeys(KEYS, "")
        if self.uses_claude(bot.name):
            env["ANTHROPIC_API_KEY"] = self.token(bot.name)
            env["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{self.port}/gateway"
        direct = [*filter(None, [env.get("NO_PROXY") or env.get("no_proxy")])]
        env["NO_PROXY"] = env["no_proxy"] = ",".join([*direct, "127.0.0.1", "localhost"])
        return env | {"PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}

    def clean(self, text: str) -> str:
        """Hide secrets in anything that is shown or saved."""
        hidden = {self.settings.get("claude", "api_key"), *(os.environ.get(k, "") for k in KEYS)}
        for bot in self.bots.values():
            hidden.add(self.settings.get("tokens", bot.name))
            hidden |= {self.setting(bot, s)[0] for s in bot.manifest.settings if s.secret}
        for secret in sorted(hidden, key=len, reverse=True):
            if len(secret) >= 6:
                text = text.replace(secret, "[hidden]")
        return text

    # Budgets

    def budget(self, name: str = "total") -> float | None:
        return self.settings.get("budget", name, DEFAULT_BUDGET if name == "total" else None)

    def over_budget(self, name: str) -> str:
        """Why this bot may not spend more this month, or an empty text."""
        total, own = self.budget(), self.budget(name)
        if total is not None and self.store.spent() >= total * 1e6:
            return f"The monthly budget of ${total:,.2f} for all bots is used up."
        if own is not None and self.store.spent(name) >= own * 1e6:
            return f"The monthly budget of ${own:,.2f} for {name} is used up."
        return ""

    # Commands

    def command(self, bot: Bot, args: list[str | list[str]], inputs: dict[str, str] | None = None):
        manifest = bot.manifest
        offline = (
            []
            if self.uses_claude(bot.name) or not manifest.offline_flag
            else [manifest.offline_flag]
        )
        values = {**self._values(bot), **(inputs or {})}
        program = str(executable(bot.folder, manifest.command))
        return [program, *offline, *fill_args(args, values)]

    def _check_ready(self, bot: Bot) -> None:
        if not bot.is_installed:
            raise CenterError(f"{bot.manifest.title} is not installed. Run: control-center setup")

    def _launch_service(self, bot: Bot) -> subprocess.Popen:
        service = bot.manifest.service
        if service.port and is_listening(service.port):
            raise OSError(0, f"port {service.port} is used by another program")
        process = spawn(self.command(bot, service.args), bot.folder, self.environment(bot))
        self._remember_services(process)
        return process

    def _service_event(self, bot: Bot, text: str) -> None:
        if not self._stopping.is_set():
            self.store.add_event(bot.name, f"{bot.manifest.service.label}: {text}")

    def start_service(self, name: str) -> None:
        bot = self.bot(name)
        if bot.service is None:
            raise CenterError(f"{bot.manifest.title} has nothing that runs in the background.")
        self._check_ready(bot)
        if missing := self.missing(bot):
            raise CenterError(f"Fill in first: {', '.join(s.label for s in missing)}.")
        self.settings.set("service", name, True)
        bot.service.start()
        self.store.add_event(name, f"{bot.manifest.service.label}: started")

    def stop_service(self, name: str) -> None:
        bot = self.bot(name)
        if bot.service is None:
            return
        self.settings.set("service", name, None)
        bot.service.stop()
        self.store.add_event(name, f"{bot.manifest.service.label}: stopped")

    def restart_service(self, name: str) -> None:
        self.stop_service(name)
        self.start_service(name)

    # Status

    def refresh(self, name: str) -> None:
        """Ask a bot how it is doing. The answer is kept until the next time."""
        bot = self.bot(name)
        if self._stopping.is_set() or not bot.is_installed:
            return
        # Wait for a check that is already going on, because its answer may be out of date.
        with bot.checking:
            status, problem = self._ask_status(bot)
            if status:
                bot.status = status
            bot.status_problem = problem

    def _ask_status(self, bot: Bot) -> tuple[Status | None, str]:
        try:
            process = spawn(
                self.command(bot, bot.manifest.status.args),
                bot.folder,
                # Reading the status is free, so it gets no key at all.
                {**self.environment(bot), "ANTHROPIC_API_KEY": ""},
            )
        except OSError as error:
            return None, f"The status command could not start: {error}"
        try:
            output, _ = process.communicate(timeout=STATUS_TIMEOUT)
        except subprocess.TimeoutExpired:
            stop_tree(process, grace=1)
            process.communicate()
            return None, f"The status command took longer than {STATUS_TIMEOUT} seconds."
        if process.returncode:
            last = self.clean(output.strip()).splitlines()[-1:] or ["no message"]
            return None, f"The status command failed: {last[0]}"
        try:
            # Warnings may come first. The status is the last line.
            return Status.model_validate_json(output.strip().splitlines()[-1]), ""
        except IndexError:
            return None, "The status command printed nothing."
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(map(str, first["loc"])) or "output"
            return None, f"The status is not valid: {where}: {first['msg']}"

    def attention(self, bot: Bot) -> list[Attention]:
        """What needs a person, without the items somebody dismissed."""
        if bot.status is None:
            return []
        dismissed = self.store.dismissed(bot.name)
        return [item for item in bot.status.attention if item.id not in dismissed]

    # Tasks

    def save_upload(self, bot: Bot, folder: str, filename: str, content) -> Path:
        """Store an uploaded file under a safe name, without replacing another file."""
        name = re.sub(r"[^\w.() -]+", "_", Path(filename.replace("\\", "/")).name).strip(" .")
        name = name[-120:] or "file"
        target = (bot.data / (folder or f"uploads/{secrets.token_hex(6)}")).resolve()
        if not target.is_relative_to(bot.data.resolve()):
            raise CenterError("That folder is outside the bot's data folder.")
        target.mkdir(parents=True, exist_ok=True)
        path, number = target / name, 2
        while True:
            try:
                with path.open("xb") as file:
                    while chunk := content.read(1_000_000):
                        file.write(chunk)
                return path
            except FileExistsError:
                path = target / f"{Path(name).stem}-{number}{Path(name).suffix}"
                number += 1

    def check_inputs(self, task: Task, inputs: dict[str, str]) -> dict[str, str]:
        checked = {}
        for item in task.inputs:
            value = inputs.get(item.name, "").strip()
            if item.required and not value:
                raise CenterError(f"Fill in: {item.label}.")
            if item.type == "choice" and value and value not in item.choices:
                raise CenterError(f"{item.label}: choose one of the listed values.")
            if value.startswith("-"):
                # The bot would read it as an option instead of a value.
                raise CenterError(f"{item.label}: the value may not start with a dash.")
            checked[item.name] = value
        return checked

    def run_task(
        self,
        name: str,
        task_id: str,
        inputs: dict[str, str],
        on_done: Callable[[], None] | None = None,
    ) -> int:
        """Start a one-time task in the background and return the number of the run."""
        bot = self.bot(name)
        task = bot.manifest.task(task_id)
        if task is None:
            raise CenterError(f"{bot.manifest.title} has no task called {task_id}.")
        self._check_ready(bot)
        if missing := self.missing_for(bot, task):
            raise CenterError(f"Fill in first: {', '.join(s.label for s in missing)}.")
        values = self.check_inputs(task, inputs)
        command = self.command(bot, task.args, values)
        if not bot.busy.acquire(blocking=False):
            raise CenterError(f"{bot.manifest.title} is still working on the previous task.")
        shown = {
            i.label: Path(values[i.name]).name if i.type == "file" else values[i.name]
            for i in task.inputs
            if values[i.name] and i.type != "files"
        }
        run_id = self.store.start_run(name, task_id, shown)
        threading.Thread(
            target=self._run, args=(bot, run_id, command, on_done), daemon=True
        ).start()
        return run_id

    def missing_for(self, bot: Bot, task: Task) -> list[Setting]:
        """Required settings matter to a task only when it uses them."""
        used = {
            name for arg in task.args for name in re.findall(r"\{([A-Z][A-Z0-9_]*)\}", str(arg))
        }
        return [s for s in self.missing(bot) if s.name in used]

    def _run(self, bot: Bot, run_id: int, command: list[str], on_done) -> None:
        code, output = self._execute(bot, run_id, command)
        bot.busy.release()
        if self._stopping.is_set():
            return
        self.store.end_run(run_id, code, output)
        self.refresh(bot.name)
        if on_done:
            on_done()

    def _execute(self, bot: Bot, run_id: int, command: list[str]) -> tuple[int, str]:
        try:
            process = spawn(command, bot.folder, self.environment(bot))
        except OSError as error:
            return -1, f"Could not start: {error}"
        self._tasks[run_id] = process
        too_long = threading.Timer(TASK_TIMEOUT, stop_tree, [process])
        too_long.start()
        started = time.monotonic()
        parts, size = [], 0
        for line in process.stdout:
            if size < MAX_OUTPUT:
                parts.append(line)
            size += len(line)
        code = process.wait()
        too_long.cancel()
        del self._tasks[run_id]
        output = self.clean("".join(parts))
        if size >= MAX_OUTPUT:
            output += "\n[The rest of the output was left out.]"
        if run_id in self._cancelled:
            self._cancelled.discard(run_id)
            output += "\n[Stopped by a person.]"
        elif time.monotonic() - started >= TASK_TIMEOUT:
            output += f"\n[Stopped after {TASK_TIMEOUT // 60} minutes.]"
        return code, output

    def cancel(self, run_id: int) -> None:
        if process := self._tasks.get(run_id):
            self._cancelled.add(run_id)
            stop_tree(process)

    # Files a bot made

    def files(self, bot: Bot) -> list[Path]:
        folder = bot.data / "output"
        found = [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()]
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)[:100]

    def file(self, bot: Bot, name: str) -> Path:
        folder = (bot.data / "output").resolve()
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or not path.is_file():
            raise CenterError("There is no such file.")
        return path


def _same_process(pid: int, created: float) -> bool:
    try:
        process = psutil.Process(pid)
        return abs(process.create_time() - created) < 1 and process.is_running()
    except psutil.Error:
        return False
