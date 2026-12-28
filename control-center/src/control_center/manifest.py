"""bot.toml: how a bot tells the control center what it is and how to run it."""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

CONTRACT = 1
PLACEHOLDER = re.compile(r"\{([A-Za-z_][\w-]*)\}")
FIXED = {"data", "output", "port"}
MANAGED = {"ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENROUTER_API_KEY"}

Slug = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
# A list inside the list is dropped as a whole when one of its values is empty.
Args = list[str | list[str]]


class ManifestError(ValueError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Setting(Strict):
    name: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    label: str
    help: str = ""
    required: bool = False
    secret: bool = False
    generate: bool = False
    default: str = ""


class Input(Strict):
    name: Slug
    label: str
    type: Literal["text", "file", "files", "choice"] = "text"
    help: str = ""
    accept: str = ""
    choices: list[str] = []
    required: bool = True
    folder: str = ""
    """For uploads: a folder inside the bot's data folder where the files stay."""


class Task(Strict):
    id: Slug
    label: str
    help: str = ""
    args: Args
    inputs: list[Input] = []


class Service(Strict):
    label: str
    args: Args
    port: int | None = Field(default=None, ge=1024, le=65535)
    health: str = Field(default="", pattern=r"^(/.*)?$")
    page: str = Field(default="", pattern=r"^(/.*)?$")


class StatusCommand(Strict):
    args: Args


class Manifest(Strict):
    contract: Literal[1]
    name: Slug
    title: str
    description: str
    command: str = Field(pattern=r"^[\w-]+$")
    offline_flag: str = ""
    env: dict[str, str] = {}
    settings: list[Setting] = []
    service: Service | None = None
    status: StatusCommand
    tasks: list[Task] = []
    demo: list[Args] = []

    @model_validator(mode="after")
    def names_must_match(self) -> Manifest:
        # The control center has one place for the key, so a bot's own field for it is left out.
        self.settings = [s for s in self.settings if s.name not in MANAGED]
        settings = [s.name for s in self.settings]
        tasks = [t.id for t in self.tasks]
        for kind, names in (("setting", settings), ("task", tasks)):
            if repeated := {n for n in names if names.count(n) > 1}:
                raise ValueError(f"{kind} defined twice: {', '.join(sorted(repeated))}")
        if clash := MANAGED & set(self.env):
            raise ValueError(f"{', '.join(sorted(clash))} is set by the control center")
        known = FIXED | set(settings)
        places: list[tuple[str, Args, set[str]]] = [
            ("[status]", self.status.args, known),
            ("[env]", list(self.env.values()), known),
            ("settings", [s.default for s in self.settings], FIXED),
            *(("demo", args, known) for args in self.demo),
        ]
        if self.service:
            places.append(("[service]", self.service.args, known))
        for task in self.tasks:
            names = {i.name for i in task.inputs}
            places.append((f"task {task.id}", task.args, known | names))
            for item in task.inputs:
                if item.type == "choice" and not item.choices:
                    raise ValueError(f"task {task.id}: input {item.name} needs choices")
                if item.type == "files" and not item.folder:
                    raise ValueError(f"task {task.id}: input {item.name} needs a folder")
                parts = Path(item.folder).parts
                if ".." in parts or Path(item.folder).is_absolute():
                    raise ValueError(f"task {task.id}: folder must stay in the data folder")
        for where, args, allowed in places:
            if unknown := placeholders(args) - allowed:
                raise ValueError(f"{where} uses unknown values: {', '.join(sorted(unknown))}")
        return self

    def task(self, task_id: str) -> Task | None:
        return next((t for t in self.tasks if t.id == task_id), None)


def placeholders(args: Args) -> set[str]:
    flat = [text for item in args for text in (item if isinstance(item, list) else [item])]
    return {name for text in flat for name in PLACEHOLDER.findall(text)}


def fill(text: str, values: dict[str, str]) -> str:
    return PLACEHOLDER.sub(lambda m: values.get(m.group(1), ""), text)


def fill_args(args: Args, values: dict[str, str]) -> list[str]:
    """Put values into the arguments. Each value stays one argument; no shell is involved."""
    result: list[str] = []
    for item in args:
        if isinstance(item, str):
            result.append(fill(item, values))
        elif all(values.get(name) for name in placeholders([item])):
            result.extend(fill(text, values) for text in item)
    return result


def read_manifest(folder: Path) -> Manifest:
    path = folder / "bot.toml"
    try:
        manifest = Manifest.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ManifestError(f"{path}: {error}") from error
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, e['loc'])) or 'file'}: {e['msg'].removeprefix('Value error, ')}"
            for e in error.errors()
        ]
        raise ManifestError(f"{path}: {'; '.join(problems)}") from error
    if manifest.name != folder.resolve().name:
        raise ManifestError(f"{path}: name must match the folder, {folder.resolve().name}")
    return manifest


def find_manifests(root: Path) -> tuple[list[tuple[Path, Manifest]], list[str]]:
    """Every bot below the folder, and a message for each bot.toml that cannot be used."""
    found, problems, ports = [], [], {}
    for path in sorted(root.glob("*/bot.toml")):
        try:
            manifest = read_manifest(path.parent)
        except ManifestError as error:
            problems.append(str(error))
            continue
        port = manifest.service.port if manifest.service else None
        if port in ports:
            problems.append(f"{path}: port {port} is already used by {ports[port]}")
            continue
        if port:
            ports[port] = manifest.name
        found.append((path.parent.resolve(), manifest))
    return found, problems


def executable(folder: Path, command: str) -> Path:
    if os.name == "nt":
        return folder / ".venv" / "Scripts" / f"{command}.exe"
    return folder / ".venv" / "bin" / command
