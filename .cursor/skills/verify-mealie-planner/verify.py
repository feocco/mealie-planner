#!/usr/bin/env python3
"""Drive the mealie-planner process against loopback fakes.

The fakes stand in for Mealie, the OpenAI Responses API, and the
homelab-functions notify routes. The planner process is the real
``mealie_planner.main:app`` module from this checkout.
"""

from __future__ import annotations

import json
import os
import secrets
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SECRET_NOTE = "FULL_RECIPE_NOTE_NOT_FOR_OPENAI"
SECRET_STEP = "STEP_BY_STEP_NOT_FOR_OPENAI"
SUGGEST_BODY = {
    "start_date": "2026-06-01",
    "day_count": 3,
    "dinner_count": 2,
    "guidance": "tofu",
}


class CheckError(RuntimeError):
    pass


def log_line(evidence: Path, message: str) -> None:
    print(message, flush=True)
    with evidence.open("a", encoding="utf-8") as handle:
        handle.write(message + "\n")


def send_json(handler: BaseHTTPRequestHandler, status: int, payload: object) -> None:
    body = json.dumps(payload).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length) if length else b""
    if not raw:
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise CheckError("edge body was not a JSON object")
    return parsed


def bearer_ok(handler: BaseHTTPRequestHandler, token: str) -> bool:
    return handler.headers.get("Authorization") == f"Bearer {token}"


class MealieState:
    def __init__(self, token: str) -> None:
        self.token = token
        self.lock = threading.Lock()
        self.authorized = 0
        self.rejected = 0
        self.mealplans: list[dict[str, Any]] = []
        self.next_id = 1
        self.recipes = mealie_recipes()

    def recipe(self, recipe_id: str) -> dict[str, Any] | None:
        for item in self.recipes:
            if item["id"] == recipe_id:
                return item
        return None


class OpenAIState:
    def __init__(self, token: str) -> None:
        self.token = token
        self.lock = threading.Lock()
        self.bodies: list[str] = []
        self.authorized = 0
        self.rejected = 0


class NotifyState:
    def __init__(self, token: str) -> None:
        self.token = token
        self.lock = threading.Lock()
        self.notes: list[dict[str, Any]] = []
        self.authorized = 0
        self.rejected = 0


class MealieServer(ThreadingHTTPServer):
    def __init__(self, state: MealieState) -> None:
        self.state = state
        super().__init__(("127.0.0.1", 0), MealieHandler)


class OpenAIServer(ThreadingHTTPServer):
    def __init__(self, state: OpenAIState) -> None:
        self.state = state
        super().__init__(("127.0.0.1", 0), OpenAIHandler)


class NotifyServer(ThreadingHTTPServer):
    def __init__(self, state: NotifyState) -> None:
        self.state = state
        super().__init__(("127.0.0.1", 0), NotifyHandler)


def edge_state(handler: BaseHTTPRequestHandler, kind: type[Any]) -> Any:
    server = handler.server
    if not isinstance(server, kind):
        raise CheckError("handler is bound to the wrong server")
    return server.state


class MealieHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        state = edge_state(self, MealieServer)
        if not isinstance(state, MealieState):
            send_json(self, 500, {"error": "mealie state missing"})
            return
        if not self._auth(state):
            return
        parsed = urlsplit(self.path)
        if parsed.path == "/api/recipes":
            send_json(self, 200, {"items": state.recipes, "page": 1, "total_pages": 1})
            return
        prefix = "/api/recipes/"
        if parsed.path.startswith(prefix):
            item = state.recipe(parsed.path.removeprefix(prefix))
            if item is None:
                send_json(self, 404, {"error": "recipe not found"})
                return
            send_json(self, 200, item)
            return
        if parsed.path == "/api/households/mealplans":
            query = parse_qs(parsed.query)
            start = query.get("start_date", [""])[0]
            end = query.get("end_date", [""])[0]
            with state.lock:
                items = [
                    dict(entry)
                    for entry in state.mealplans
                    if start <= str(entry.get("date", "")) < end
                ]
            send_json(self, 200, {"items": items})
            return
        send_json(self, 404, {"error": "not found"})

    def do_POST(self) -> None:
        state = edge_state(self, MealieServer)
        if not isinstance(state, MealieState):
            send_json(self, 500, {"error": "mealie state missing"})
            return
        if not self._auth(state):
            return
        if urlsplit(self.path).path != "/api/households/mealplans":
            send_json(self, 404, {"error": "not found"})
            return
        payload = read_json(self)
        with state.lock:
            entry_id = f"mp-{state.next_id}"
            state.next_id += 1
            entry = {"id": entry_id, **payload}
            state.mealplans.append(entry)
        send_json(self, 201, entry)

    def do_DELETE(self) -> None:
        state = edge_state(self, MealieServer)
        if not isinstance(state, MealieState):
            send_json(self, 500, {"error": "mealie state missing"})
            return
        if not self._auth(state):
            return
        prefix = "/api/households/mealplans/"
        path = urlsplit(self.path).path
        if not path.startswith(prefix):
            send_json(self, 404, {"error": "not found"})
            return
        entry_id = path.removeprefix(prefix)
        with state.lock:
            state.mealplans = [entry for entry in state.mealplans if entry.get("id") != entry_id]
        send_json(self, 200, {"id": entry_id})

    def _auth(self, state: MealieState) -> bool:
        if bearer_ok(self, state.token):
            with state.lock:
                state.authorized += 1
            return True
        with state.lock:
            state.rejected += 1
        send_json(self, 401, {"error": "unauthorized"})
        return False


class OpenAIHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_POST(self) -> None:
        try:
            self._post()
        except Exception as exc:
            send_json(self, 500, {"error": str(exc)})

    def _post(self) -> None:
        state = edge_state(self, OpenAIServer)
        if not isinstance(state, OpenAIState):
            send_json(self, 500, {"error": "openai state missing"})
            return
        if not bearer_ok(self, state.token):
            with state.lock:
                state.rejected += 1
            send_json(self, 401, {"error": "unauthorized"})
            return
        if urlsplit(self.path).path != "/v1/responses":
            send_json(self, 404, {"error": "not found"})
            return
        payload = read_json(self)
        encoded = json.dumps(payload)
        with state.lock:
            state.authorized += 1
            state.bodies.append(encoded)
        plan = plan_from_prompt(user_payload(payload))
        model = payload.get("model")
        model_name = model if isinstance(model, str) else "verify-model"
        send_json(self, 200, openai_response(json.dumps(plan), model_name))


class NotifyHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_POST(self) -> None:
        state = edge_state(self, NotifyServer)
        if not isinstance(state, NotifyState):
            send_json(self, 500, {"error": "notify state missing"})
            return
        path = urlsplit(self.path).path
        if path not in {"/v1/notify/joe", "/v1/notify/jess"}:
            send_json(self, 404, {"error": "not found"})
            return
        if not bearer_ok(self, state.token):
            with state.lock:
                state.rejected += 1
            send_json(self, 401, {"error": "unauthorized"})
            return
        payload = read_json(self)
        with state.lock:
            state.authorized += 1
            state.notes.append({"path": path, "body": payload})
        send_json(self, 200, {"status": "sent"})


def mealie_recipes() -> list[dict[str, Any]]:
    return [
        {
            "id": "recipe-tofu",
            "slug": "tofu-tikka-masala",
            "name": "Tofu Tikka Masala",
            "recipeCategory": [{"name": "Dinner"}],
            "tags": [{"name": "60 Minutes"}, {"name": "Indian"}],
            "tools": [],
            "recipeServings": 4,
            "recipeInstructions": [{"text": SECRET_STEP}],
            "recipeIngredient": [
                {
                    "quantity": 1.0,
                    "unit": {"id": "u1", "name": "block"},
                    "food": {"id": "f1", "name": "tofu"},
                    "note": SECRET_NOTE,
                    "display": "1 block tofu",
                    "originalText": "1 block tofu",
                }
            ],
        },
        {
            "id": "recipe-soba",
            "slug": "soba-noodle-salad",
            "name": "Soba Noodle Salad",
            "recipeCategory": [{"name": "Dinner"}],
            "tags": [{"name": "30 Minutes"}],
            "tools": [],
            "recipeServings": 4,
            "recipeInstructions": [{"text": SECRET_STEP}],
            "recipeIngredient": [
                {
                    "quantity": 200.0,
                    "unit": {"id": "u2", "name": "gram"},
                    "food": {"id": "f2", "name": "soba noodles"},
                    "note": None,
                    "display": "200 gram soba noodles",
                    "originalText": "200 g soba noodles",
                }
            ],
        },
    ]


def user_payload(body: dict[str, Any]) -> dict[str, Any]:
    raw_input = body.get("input")
    if not isinstance(raw_input, list):
        raise CheckError("OpenAI request has no input list")
    for item in raw_input:
        if not isinstance(item, dict) or item.get("role") != "user":
            continue
        content = item.get("content")
        text = content if isinstance(content, str) else content_text(content)
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    raise CheckError("OpenAI request has no user plan payload")


def content_text(content: object) -> str:
    if not isinstance(content, list):
        raise CheckError("OpenAI user content is not text")
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and isinstance(block.get("text"), str):
            parts.append(block["text"])
        elif isinstance(block, str):
            parts.append(block)
    if not parts:
        raise CheckError("OpenAI user content is empty")
    return "".join(parts)


def plan_from_prompt(payload: dict[str, Any]) -> dict[str, Any]:
    dates = payload.get("target_dates")
    recipes = payload.get("recipes")
    if not isinstance(dates, list) or not dates:
        raise CheckError("OpenAI prompt is missing target dates")
    if not isinstance(recipes, list) or not recipes:
        raise CheckError("OpenAI prompt is missing recipes")
    meals: list[dict[str, str]] = []
    for index, day in enumerate(dates):
        recipe = recipes[index % len(recipes)]
        if not isinstance(day, str) or not isinstance(recipe, dict):
            raise CheckError("OpenAI prompt dates or recipes have the wrong shape")
        recipe_id = recipe.get("id")
        title = recipe.get("title")
        if not isinstance(recipe_id, str) or not isinstance(title, str):
            raise CheckError("OpenAI prompt recipe is missing id or title")
        meals.append(
            {
                "date": day,
                "recipe_id": recipe_id,
                "title": title,
                "rationale": "Fits the requested dates.",
            }
        )
    return {"meals": meals, "rationale": "Two dinners from the Mealie list."}


def openai_response(text: str, model: str) -> dict[str, Any]:
    return {
        "id": "resp_verify",
        "created_at": 0,
        "model": model,
        "object": "response",
        "status": "completed",
        "parallel_tool_calls": True,
        "tool_choice": "none",
        "tools": [],
        "output": [
            {
                "id": "msg_verify",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ],
    }


def request_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with OPENER.open(request, timeout=20) as response:
            status = response.status
            raw = response.read().decode()
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read().decode()
    try:
        parsed: object = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        parsed = {"raw": raw[:500]}
    if not isinstance(parsed, dict):
        raise CheckError(f"{method} {url} did not return a JSON object")
    return status, parsed


def request_text(url: str) -> tuple[int, str]:
    request = urllib.request.Request(url, method="GET")
    with OPENER.open(request, timeout=20) as response:
        return response.status, response.read().decode()


def loopback_url(port: int, path: str) -> str:
    return f"http://127.0.0.1:{port}{path}"


def assert_loopback(url: str) -> None:
    host = urlsplit(url).hostname
    if host != "127.0.0.1":
        raise CheckError(f"refusing non-loopback URL {url}")


def notes_for(state: NotifyState, path: str) -> list[dict[str, Any]]:
    with state.lock:
        return [dict(note) for note in state.notes if note["path"] == path]


def mealplan_ids(state: MealieState) -> list[str]:
    with state.lock:
        return [str(entry.get("id")) for entry in state.mealplans]


def button_titles(note: dict[str, Any]) -> list[str]:
    body = note.get("body")
    if not isinstance(body, dict):
        return []
    buttons = body.get("buttons")
    if not isinstance(buttons, list):
        return []
    titles: list[str] = []
    for button in buttons:
        if isinstance(button, dict) and isinstance(button.get("title"), str):
            titles.append(button["title"])
    return titles


def button_actions(note: dict[str, Any]) -> list[str]:
    body = note.get("body")
    if not isinstance(body, dict):
        return []
    buttons = body.get("buttons")
    if not isinstance(buttons, list):
        return []
    actions: list[str] = []
    for button in buttons:
        if isinstance(button, dict) and isinstance(button.get("action"), str):
            actions.append(button["action"])
    return actions


class Session:
    def __init__(self) -> None:
        self.run_id = uuid4().hex[:12]
        self.evidence_dir = Path("/tmp/verify-mealie-planner") / self.run_id
        self.evidence_dir.mkdir(parents=True)
        self.evidence = self.evidence_dir / "evidence.txt"
        self.scratch = Path(tempfile.mkdtemp(prefix=f"mealie-planner-verify-{self.run_id}-"))
        self.mealie_token = secrets.token_hex(16)
        self.openai_token = secrets.token_hex(16)
        self.notify_token = secrets.token_hex(16)
        self.mealie = MealieState(self.mealie_token)
        self.openai = OpenAIState(self.openai_token)
        self.notify = NotifyState(self.notify_token)
        self.mealie_server = MealieServer(self.mealie)
        self.openai_server = OpenAIServer(self.openai)
        self.notify_server = NotifyServer(self.notify)
        self.app: subprocess.Popen[bytes] | None = None
        self.app_log: Any = None
        self.app_port = 0
        self.cleaned = False
        self.edges_started = False
        self._plan_id = ""

    def line(self, message: str) -> None:
        log_line(self.evidence, message)

    def start_edges(self) -> None:
        for server in (self.mealie_server, self.openai_server, self.notify_server):
            server.daemon_threads = True
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
        self.edges_started = True
        time.sleep(0.05)
        self._assert_port(self.mealie_server, "mealie")
        self._assert_port(self.openai_server, "openai")
        self._assert_port(self.notify_server, "notify")

    def _assert_port(self, server: ThreadingHTTPServer, name: str) -> None:
        address = server.server_address
        if not isinstance(address, tuple) or address[0] != "127.0.0.1":
            raise CheckError(f"{name} fake is not bound to 127.0.0.1")

    def port_of(self, server: ThreadingHTTPServer) -> int:
        address = server.server_address
        if not isinstance(address, tuple):
            raise CheckError("server address is not a host and port")
        port = address[1]
        if not isinstance(port, int):
            raise CheckError("server port is not an int")
        return port

    def start_app(self) -> None:
        python = ROOT / ".venv" / "bin" / "python"
        if not python.is_file():
            raise CheckError(f"missing venv python at {python}")
        self.app_port = free_port()
        mealie_url = f"http://127.0.0.1:{self.port_of(self.mealie_server)}"
        openai_url = f"http://127.0.0.1:{self.port_of(self.openai_server)}/v1"
        notify_url = f"http://127.0.0.1:{self.port_of(self.notify_server)}"
        for url in (mealie_url, openai_url, notify_url):
            assert_loopback(url)
        env = {
            "PATH": f"{python.parent}:{os.environ.get('PATH', '')}",
            "HOME": self.scratch.as_posix(),
            "LANG": "C.UTF-8",
            "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENAI_API_KEY": self.openai_token,
            "OPENAI_BASE_URL": openai_url,
            "OPENAI_MODEL": "verify-model",
            "MEALIE_BASE_URL": mealie_url,
            "MEALIE_API_TOKEN": self.mealie_token,
            "MEALIE_PUBLIC_URL": mealie_url,
            "HOMELAB_FUNCTIONS_URL": notify_url,
            "HOMELAB_FUNCTIONS_TOKEN": self.notify_token,
            "DATA_DIR": str(self.scratch / "data"),
            "HOUSEHOLD_LOCATION": "Auburn, NY",
            "LOG_LEVEL": "INFO",
        }
        log_path = self.scratch / "app.log"
        self.app_log = log_path.open("wb")
        self.app = subprocess.Popen(
            [
                str(python),
                "-m",
                "uvicorn",
                "mealie_planner.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.app_port),
                "--log-level",
                "info",
            ],
            cwd=self.scratch,
            env=env,
            stdout=self.app_log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.line(
            "lifecycle launch "
            f"pid={self.app.pid} url=http://127.0.0.1:{self.app_port} scratch={self.scratch}"
        )
        self.wait_until_ready()

    def wait_until_ready(self) -> None:
        deadline = time.monotonic() + 20
        url = loopback_url(self.app_port, "/health")
        last_error = "health did not answer"
        while time.monotonic() < deadline:
            if self.app is not None and self.app.poll() is not None:
                raise CheckError(f"planner exited early\n{self.app_log_tail()}")
            try:
                status, payload = request_json("GET", url)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = str(exc)
                time.sleep(0.1)
                continue
            if status == 200 and payload.get("status") == "ok":
                self.doctor()
                return
            last_error = f"health status={status} body={payload}"
            time.sleep(0.1)
        raise CheckError(f"{last_error}\n{self.app_log_tail()}")

    def doctor(self) -> None:
        if self.app is None or self.app.poll() is not None:
            raise CheckError("doctor found no live planner process")
        status, spec = request_json("GET", loopback_url(self.app_port, "/openapi.json"))
        if status != 200:
            raise CheckError(f"openapi status={status}")
        info = spec.get("info")
        title = info.get("title") if isinstance(info, dict) else None
        if title != "Mealie Planner":
            raise CheckError(f"openapi title={title}")
        self.line(
            "doctor health status=ok service=mealie-planner "
            f"pid={self.app.pid} url=http://127.0.0.1:{self.app_port}"
        )

    def app_log_tail(self) -> str:
        path = self.scratch / "app.log"
        if not path.exists():
            return ""
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-40:])

    def check_health(self) -> None:
        status, payload = request_json("GET", loopback_url(self.app_port, "/health"))
        if status != 200 or payload.get("status") != "ok":
            raise CheckError(f"health status={status} body={payload}")

    def check_docs(self) -> None:
        status, html = request_text(loopback_url(self.app_port, "/docs"))
        if status != 200 or "Mealie Planner" not in html:
            raise CheckError(f"docs status={status}")
        spec_status, spec = request_json("GET", loopback_url(self.app_port, "/openapi.json"))
        if spec_status != 200:
            raise CheckError(f"openapi status={spec_status}")
        paths = spec.get("paths")
        if not isinstance(paths, dict) or "/v1/plans/suggest" not in paths:
            raise CheckError("openapi is missing /v1/plans/suggest")

    def suggest(self) -> dict[str, Any]:
        before_plans = len(mealplan_ids(self.mealie))
        before_joe = len(notes_for(self.notify, "/v1/notify/joe"))
        status, draft = request_json(
            "POST",
            loopback_url(self.app_port, "/v1/plans/suggest"),
            SUGGEST_BODY,
        )
        if status != 200:
            raise CheckError(f"suggest status={status} body={draft}")
        meals = draft.get("meals")
        if not isinstance(meals, list) or len(meals) != 2:
            raise CheckError(f"suggest meals={meals}")
        titles = [meal.get("title") for meal in meals if isinstance(meal, dict)]
        if titles != ["Tofu Tikka Masala", "Soba Noodle Salad"]:
            raise CheckError(f"suggest titles={titles}")
        if len(mealplan_ids(self.mealie)) != before_plans:
            raise CheckError("suggest wrote a Mealie mealplan")
        joe_notes = notes_for(self.notify, "/v1/notify/joe")
        if len(joe_notes) != before_joe + 1:
            raise CheckError("suggest did not notify Joe")
        note = joe_notes[-1]
        body = note.get("body")
        if not isinstance(body, dict) or body.get("title") != "Dinner plan ready":
            raise CheckError("Joe notification title is not Dinner plan ready")
        plan_id = draft.get("plan_id")
        if not isinstance(plan_id, str):
            raise CheckError("suggest did not return a plan id")
        if "Accept" not in button_titles(note) or not any(
            plan_id in action for action in button_actions(note)
        ):
            raise CheckError("Joe notification is missing an Accept action for this plan")
        self.assert_openai_compact()
        return draft

    def assert_openai_compact(self) -> None:
        with self.openai.lock:
            if not self.openai.bodies:
                raise CheckError("OpenAI fake saw no request")
            latest = self.openai.bodies[-1]
        if SECRET_NOTE in latest or SECRET_STEP in latest:
            raise CheckError("OpenAI request included full recipe text")
        user = user_payload(json.loads(latest))
        weather = user.get("weather")
        if not isinstance(weather, dict) or weather.get("weather_unavailable") is not True:
            raise CheckError("OpenAI request did not record weather_unavailable")
        recipes = user.get("recipes")
        if not isinstance(recipes, list) or not any(
            isinstance(recipe, dict) and recipe.get("id") == "recipe-tofu" for recipe in recipes
        ):
            raise CheckError("OpenAI request did not include the Mealie recipe id")

    def check_get_plan(self, plan_id: str) -> None:
        status, stored = request_json("GET", loopback_url(self.app_port, f"/v1/plans/{plan_id}"))
        if status != 200:
            raise CheckError(f"get plan status={status}")
        if stored.get("plan_id") != plan_id or stored.get("status") != "draft_for_joe":
            raise CheckError(f"stored plan={stored.get('plan_id')} status={stored.get('status')}")

    def check_accept(self, plan_id: str) -> None:
        before = mealplan_ids(self.mealie)
        before_jess = len(notes_for(self.notify, "/v1/notify/jess"))
        status, result = request_json(
            "POST", loopback_url(self.app_port, f"/v1/plans/{plan_id}/accept")
        )
        if status != 200:
            raise CheckError(f"accept status={status} body={result}")
        created = result.get("created_entry_ids")
        if not isinstance(created, list) or len(created) != 2:
            raise CheckError(f"created_entry_ids={created}")
        after = mealplan_ids(self.mealie)
        if any(entry_id in before for entry_id in created):
            raise CheckError("accept reused an existing mealplan id")
        if not {str(entry_id) for entry_id in created}.issubset(set(after)):
            raise CheckError("accept response ids are not in Mealie")
        stored_status, stored = request_json(
            "GET", loopback_url(self.app_port, f"/v1/plans/{plan_id}")
        )
        if stored_status != 200 or stored.get("status") != "joe_accepted":
            raise CheckError(f"accepted status={stored.get('status')}")
        jess_notes = notes_for(self.notify, "/v1/notify/jess")
        if len(jess_notes) != before_jess + 1:
            raise CheckError("accept did not notify Jess")
        body = jess_notes[-1].get("body")
        if not isinstance(body, dict) or body.get("title") != "Dinner plan from Joe":
            raise CheckError("Jess notification title is not Dinner plan from Joe")

    def check_ingredients(self, plan_id: str) -> None:
        status, payload = request_json(
            "GET",
            loopback_url(self.app_port, f"/v1/plans/{plan_id}/ingredients"),
        )
        if status != 200:
            raise CheckError(f"ingredients status={status} body={payload}")
        foods = food_names(payload.get("consolidated"))
        if "tofu" not in foods:
            raise CheckError(f"consolidated foods={foods}")
        latest_status, latest = request_json(
            "GET",
            loopback_url(self.app_port, "/v1/plans/latest/ingredients"),
        )
        if latest_status != 200 or latest.get("plan_id") != plan_id:
            raise CheckError("latest ingredients did not return the accepted plan")

    def check_dismiss(self) -> None:
        draft = self.suggest()
        plan_id = str(draft["plan_id"])
        before = mealplan_ids(self.mealie)
        before_notes = len(notes_for(self.notify, "/v1/notify/joe")) + len(
            notes_for(self.notify, "/v1/notify/jess")
        )
        status, payload = request_json(
            "POST",
            loopback_url(self.app_port, f"/v1/plans/{plan_id}/dismiss"),
        )
        if status != 200 or payload.get("status") != "dismissed":
            raise CheckError(f"dismiss status={status} body={payload}")
        stored_status, stored = request_json(
            "GET", loopback_url(self.app_port, f"/v1/plans/{plan_id}")
        )
        if stored_status != 200 or stored.get("status") != "dismissed":
            raise CheckError(f"dismissed plan status={stored.get('status')}")
        if mealplan_ids(self.mealie) != before:
            raise CheckError("dismiss wrote or deleted a Mealie mealplan")
        after_notes = len(notes_for(self.notify, "/v1/notify/joe")) + len(
            notes_for(self.notify, "/v1/notify/jess")
        )
        if after_notes != before_notes:
            raise CheckError("dismiss sent a notification")

    def check_refuse_human_dinner(self) -> None:
        draft = self.suggest()
        plan_id = str(draft["plan_id"])
        meals = draft.get("meals")
        if not isinstance(meals, list) or not meals or not isinstance(meals[0], dict):
            raise CheckError("refuse setup has no meal date")
        meal_date = meals[0].get("date")
        if not isinstance(meal_date, str):
            raise CheckError("refuse setup meal date is missing")
        with self.mealie.lock:
            self.mealie.mealplans.append(
                {
                    "id": "human-dinner-1",
                    "date": meal_date,
                    "entryType": "dinner",
                    "title": "Leftovers",
                    "recipeId": "human-recipe",
                }
            )
        before = mealplan_ids(self.mealie)
        status, _payload = request_json(
            "POST", loopback_url(self.app_port, f"/v1/plans/{plan_id}/accept")
        )
        if status < 400:
            raise CheckError(f"accept overwrote a human dinner with status={status}")
        after = mealplan_ids(self.mealie)
        if after != before or "human-dinner-1" not in after:
            raise CheckError(f"human dinner was changed: before={before} after={after}")
        stored_status, stored = request_json(
            "GET", loopback_url(self.app_port, f"/v1/plans/{plan_id}")
        )
        if stored_status != 200 or stored.get("status") != "draft_for_joe":
            raise CheckError("refused plan did not stay a Joe draft")

    def assert_edge_auth(self) -> None:
        if self.mealie.authorized < 1 or self.mealie.rejected != 0:
            raise CheckError(
                f"mealie auth authorized={self.mealie.authorized} rejected={self.mealie.rejected}"
            )
        if self.openai.authorized < 1 or self.openai.rejected != 0:
            raise CheckError(
                f"openai auth authorized={self.openai.authorized} rejected={self.openai.rejected}"
            )
        if self.notify.authorized < 1 or self.notify.rejected != 0:
            raise CheckError(
                f"notify auth authorized={self.notify.authorized} rejected={self.notify.rejected}"
            )

    def run_checks(self) -> None:
        checks = [
            ("health", self.check_health),
            ("docs", self.check_docs),
            ("suggest", self._check_suggest),
            ("get-plan", self._check_get),
            ("accept", self._check_accept),
            ("ingredients", self._check_ingredients),
            ("dismiss", self.check_dismiss),
            ("refuse-human-dinner", self.check_refuse_human_dinner),
        ]
        for name, check in checks:
            check()
            self.line(f"check {name} PASS")
        self.assert_edge_auth()
        self.line("check edge-auth PASS")

    def _check_suggest(self) -> None:
        draft = self.suggest()
        plan_id = draft.get("plan_id")
        if not isinstance(plan_id, str):
            raise CheckError("suggest plan id missing")
        self._plan_id = plan_id

    def _check_get(self) -> None:
        self.check_get_plan(self._plan_id)

    def _check_accept(self) -> None:
        self.check_accept(self._plan_id)

    def _check_ingredients(self) -> None:
        self.check_ingredients(self._plan_id)

    def cleanup(self) -> None:
        if self.cleaned:
            return
        self.cleaned = True
        if self.app is not None and self.app.poll() is None:
            os.killpg(self.app.pid, signal.SIGTERM)
            try:
                self.app.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.app.pid, signal.SIGKILL)
                self.app.wait(timeout=5)
        if self.app_log is not None:
            self.app_log.close()
        for server in (self.mealie_server, self.openai_server, self.notify_server):
            if self.edges_started:
                server.shutdown()
            server.server_close()
        if self.scratch.exists():
            for child in sorted(self.scratch.rglob("*"), reverse=True):
                if child.is_file() or child.is_symlink():
                    child.unlink()
                else:
                    child.rmdir()
            self.scratch.rmdir()
        removed = not self.scratch.exists()
        evidence_exists = self.evidence.is_file() and self.evidence.stat().st_size > 0
        self.line(f"lifecycle cleanup complete scratch_removed={str(removed).lower()}")
        self.line(f"lifecycle evidence exists={str(evidence_exists).lower()}")


def food_names(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    names: list[str] = []
    for item in value:
        if isinstance(item, dict) and isinstance(item.get("food_name"), str):
            names.append(item["food_name"])
    return names


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        if not isinstance(port, int):
            raise CheckError("could not reserve a port")
        return port


def main() -> int:
    session = Session()
    session.line(f"lifecycle start run_id={session.run_id} evidence={session.evidence}")
    failed: CheckError | None = None
    try:
        session.start_edges()
        session.start_app()
        session.run_checks()
    except CheckError as exc:
        failed = exc
        session.line(f"check FAIL {exc}")
    except Exception as exc:
        failed = CheckError(str(exc))
        session.line(f"check FAIL {exc}")
    finally:
        session.cleanup()
    if failed is not None:
        tail = session.app_log_tail()
        if tail:
            session.line("app log tail")
            for message in tail.splitlines():
                session.line(message)
        session.line("result FAIL")
        return 1
    if not session.evidence.is_file():
        print("result FAIL evidence missing", flush=True)
        return 1
    session.line("result PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
