"""What the tests of the service share: settings, adapters, a running application. Test code.

``settings_for`` gives the committed configuration with the records folder of the test and any
setting of ``[tracer]`` changed. ``replay_entries`` gives ``create_app`` adapters that play a
script, under the names the configuration uses. ``Service`` runs the application under Uvicorn
on a free loopback port **in the test's own event loop**, so that the clock a test advances by
hand, the replay adapter and the fake toolbox are all reached without crossing a thread, while
the stream, a cancel and a dropped connection are real on a socket.
"""

import asyncio
import io
import re
import socket
import tomllib
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI
from PIL import Image

from tests.replay.adapter import ReplayAdapter, Script
from tracer import config
from tracer.adapters.registry import AdapterEntry, effort_levels
from tracer.clock import Clock
from tracer.config import Settings

REPOSITORY = Path(__file__).resolve().parents[3]
COMMITTED_CONFIG = REPOSITORY / "config" / "lightmaps.toml"
PROMPTS_DIR = REPOSITORY / "tracer" / "prompts"
API = "/api/v1"

FAKE_KEY = "sk-test-RECOGNISABLE-0123456789"
"""What every provider's variable is set to in tests: searched for in everything written."""


def raw_configuration() -> dict[str, Any]:
    """The committed configuration file, as a document."""
    return tomllib.loads(COMMITTED_CONFIG.read_text(encoding="utf-8"))


def environ_with_keys(*without: str) -> dict[str, str]:
    """An environment with every provider's variable set, except the providers named."""
    providers: dict[str, dict[str, str]] = raw_configuration()["tracer"]["providers"]
    return {
        table["key_variable"]: FAKE_KEY
        for provider_id, table in providers.items()
        if provider_id not in without
    }


def _toml(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return repr(value)


def _dummy_prompts(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "system.md").write_text("You trace maps.\n", encoding="utf-8")
    for phase in raw_configuration()["tracer"]["phases"]:
        (folder / phase["prompt"]).write_text(f"Phase: {phase['name']}.\n", encoding="utf-8")
    return team_prompts(folder)


def team_prompts(folder: Path) -> Path:
    """Short stand-ins for the prompts of the team that ``folder`` does not have, so that a
    folder made for the single agent's prompts can be loaded. A file that exists is left."""
    for agent, table in raw_configuration()["tracer"]["team"]["roles"].items():
        for setting, value in table.items():
            if setting.startswith("prompt") and not (folder / value).exists():
                (folder / value).parent.mkdir(parents=True, exist_ok=True)
                (folder / value).write_text(f"{agent}: {setting}.\n", encoding="utf-8")
    return folder


def settings_for(
    tmp_path: Path,
    adapters: Mapping[str, AdapterEntry] | None = None,
    *,
    prompts_dir: Path | None = None,
    **changes: object,
) -> Settings:
    """The committed settings, with the test's records folder and ``changes`` to top-level
    settings of ``[tracer]`` (``budget_cap="0.01"``, ``step_limit=3``, ...).

    The prompts are short stand-ins written to the test's folder unless ``prompts_dir`` is
    given; the tests of the prompt files themselves give the real one.
    """
    # The single agent traces unless the test says the team does: the tests of the single
    # agent's trace were written before the team, and the shipped setting is the team.
    changes.setdefault("agent", "single")
    text = COMMITTED_CONFIG.read_text(encoding="utf-8")
    records = tmp_path / "records"
    records.mkdir(exist_ok=True)
    start = text.index("\n[tracer]\n")
    head, body = text[:start], text[start:]
    for name, value in {"records_dir": str(records), **changes}.items():
        body, count = re.subn(
            rf"^{re.escape(name)} = .*$", f"{name} = {_toml(value)}", body, count=1, flags=re.M
        )
        assert count == 1, f"[tracer] has no top-level setting {name}"
    path = tmp_path / "lightmaps.toml"
    path.write_text(head + body, encoding="utf-8")
    return config.load(
        {config.CONFIG_VARIABLE: str(path)},
        team_prompts(prompts_dir) if prompts_dir else _dummy_prompts(tmp_path / "prompts"),
        effort_levels(adapters) if adapters is not None else effort_levels(),
    )


def replay_entries(script: Script, clock: Clock) -> tuple[dict[str, AdapterEntry], ReplayAdapter]:
    """Entries for ``create_app`` under the three configured adapter names, all of them the
    one replay adapter returned beside them, which plays ``script``."""
    adapter = ReplayAdapter(script, clock)
    levels = effort_levels()
    entries = {
        name: AdapterEntry(efforts=efforts, build=lambda api_key, a=adapter: a)
        for name, efforts in levels.items()
    }
    return entries, adapter


def image_bytes(
    width: int,
    height: int,
    library_format: str = "PNG",
    colour: tuple[int, int, int] = (120, 110, 100),
) -> bytes:
    """A plain image of this size in this format of the image library."""
    data = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(data, format=library_format)
    return data.getvalue()


def client_of(app: FastAPI, *, raise_app_exceptions: bool = True) -> httpx.AsyncClient:
    """A client that calls the application in process, for requests that are not streams."""
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    return httpx.AsyncClient(transport=transport, base_url="http://tracer.test")


@dataclass
class Service:
    """The application under Uvicorn on a free loopback port, in the running event loop."""

    app: FastAPI
    base_url: str = ""
    _server: uvicorn.Server | None = None
    _task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> "Service":
        listening = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listening.bind(("127.0.0.1", 0))
        self.base_url = f"http://127.0.0.1:{listening.getsockname()[1]}"
        self._server = uvicorn.Server(
            uvicorn.Config(
                self.app,
                log_level="warning",
                access_log=False,
                lifespan="off",
                timeout_graceful_shutdown=1,
            )
        )
        self._task = asyncio.ensure_future(self._server.serve(sockets=[listening]))
        while not self._server.started:
            if self._task.done():
                self._task.result()
            await asyncio.sleep(0.001)
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None and self._task is not None
        self._server.should_exit = True
        await asyncio.wait_for(self._task, 10.0)

    def client(self) -> httpx.AsyncClient:
        """A client of the running service. The caller closes it."""
        return httpx.AsyncClient(base_url=self.base_url, timeout=10.0)


@dataclass(frozen=True)
class Sse:
    """One server-sent event, or a comment line, as it arrived."""

    event: str
    id: str
    data: dict[str, Any]
    comment: str | None = None


async def iter_sse(response: httpx.Response) -> AsyncIterator[Sse]:
    """The events and comment lines of a streamed response, as they arrive."""
    import json

    fields: dict[str, str] = {}
    async for line in response.aiter_lines():
        if line == "":
            if fields:
                yield Sse(fields["event"], fields["id"], json.loads(fields["data"]))
            fields = {}
        elif line.startswith(":"):
            yield Sse("", "", {}, comment=line[1:].strip())
        else:
            name, _, value = line.partition(":")
            fields[name] = value.removeprefix(" ")
