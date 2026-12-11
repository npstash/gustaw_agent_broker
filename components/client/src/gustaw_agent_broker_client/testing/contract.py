"""The contract suite of the broker API: a broker runs it against its own code.

Each case sends requests to one agent of the broker and checks the answers against the schema and
the rules of the broker API. ``run_broker_contract`` gives the names of the cases that failed, with
the reason. The agent must run and accept a new session in the workspace ``workspace`` with ``force``.
"""
from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import aiohttp

from .. import messages
from ..jsontypes import JsonObject, JsonValue
from ..tls import client_context

type BrokerCase = Callable[["BrokerUnderTest"], Awaitable[None]]


class BrokerContractError(Exception):
    """An answer of the broker does not agree with the broker API."""


@dataclass
class BrokerUnderTest:
    """The broker under test at ``base_url`` with the login, and the agent of the cases."""
    http: aiohttp.ClientSession
    base_url: str
    username: str
    password: str
    agent: str
    workspace: str

    async def call(self, method: str, path: str, body: JsonObject | None = None,
                   password: str | None = None) -> tuple[int, JsonValue]:
        """One request. ``password`` replaces the password of the login."""
        auth = aiohttp.encode_basic_auth(self.username, self.password if password is None else password)
        async with self.http.request(method, self.base_url + path, json=body,
                                     headers={"Authorization": auth}) as answer:
            text = await answer.text()
            value: JsonValue = json.loads(text) if text else None
            return answer.status, value

    async def default_model(self) -> str:
        """The default model of the agent, from GET /agents/{agent}/models."""
        status, body = await self.call("GET", f"/agents/{self.agent}/models")
        expect(status == 200, f"GET /agents/{{agent}}/models gave {status}")
        return str(checked("ModelList", body)["default"])

    async def new_session(self) -> JsonObject:
        request: JsonObject = {"client": "contract", "workspace": self.workspace, "force": True,
                               "model": await self.default_model()}
        status, body = await self.call("POST", f"/agents/{self.agent}/sessions", request)
        expect(status == 201, f"POST /agents/{{agent}}/sessions gave {status}, not 201")
        session = checked("Session", body)
        expect(session.get("agent") == self.agent, f"a new session has the agent {session.get('agent')}")
        expect(session.get("client") == "contract", f"a new session has the client {session.get('client')}")
        expect(session.get("state") == "idle", f"a new session has the state {session.get('state')}")
        return session

    async def new_session_id(self) -> str:
        return str((await self.new_session())["id"])

    async def first_event(self, session_id: str) -> tuple[str, JsonObject]:
        """The first event of the session stream. Check it against the schema."""
        auth = aiohttp.encode_basic_auth(self.username, self.password)
        url = f"{self.base_url}/agents/{self.agent}/sessions/{session_id}/events"
        async with self.http.get(url, headers={"Authorization": auth}) as answer:
            expect(answer.status == 200, f"the session stream gave {answer.status}")
            event, data = "", ""
            async for raw in answer.content:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data = line[5:].strip()
                elif line == "" and event:
                    value: JsonValue = json.loads(data)
                    try:
                        messages.validate_event(event, value)
                    except messages.MessageError as exc:
                        raise BrokerContractError(f"{event}: {exc}") from None
                    if not isinstance(value, dict):
                        raise BrokerContractError(f"{event}: not an object")
                    return event, value
        raise BrokerContractError("the session stream ended before its first event")


def expect(condition: bool, text: str) -> None:
    if not condition:
        raise BrokerContractError(text)


def checked(name: str, value: JsonValue) -> JsonObject:
    """The value as a message of the schema. Raise BrokerContractError if it does not agree."""
    try:
        messages.validate(name, value)
    except messages.MessageError as exc:
        raise BrokerContractError(f"{name}: {exc}") from None
    if not isinstance(value, dict):
        raise BrokerContractError(f"{name}: not an object")
    return value


async def wrong_login(broker: BrokerUnderTest) -> None:
    code, body = await broker.call("GET", "/agents", password=broker.password + "-wrong")
    expect(code == 401, f"a wrong login gave {code}, not 401")
    expect(checked("ErrorResponse", body).get("error") == "unauthorized", "a wrong login is not unauthorized")


async def agent_list(broker: BrokerUnderTest) -> None:
    code, body = await broker.call("GET", "/agents")
    expect(code == 200, f"GET /agents gave {code}")
    agents = checked("AgentList", body)["agents"]
    expect(isinstance(agents, list) and any(isinstance(a, dict) and a.get("name") == broker.agent for a in agents),
           "GET /agents does not list the agent")


async def unknown_agent(broker: BrokerUnderTest) -> None:
    code, body = await broker.call("GET", "/agents/no-such-agent/sessions?client=contract")
    expect(code == 404, f"an unknown agent gave {code}, not 404")
    expect(checked("ErrorResponse", body).get("error") == "not_found", "an unknown agent is not not_found")


async def models_and_efforts(broker: BrokerUnderTest) -> None:
    code, body = await broker.call("GET", f"/agents/{broker.agent}/models")
    expect(code == 200, f"GET /agents/{{agent}}/models gave {code}")
    models = checked("ModelList", body)
    ids = [m.get("id") for m in models["models"] if isinstance(m, dict)] if isinstance(models["models"], list) else []
    expect(models["default"] in ids, "the default model is not in the list of models")
    code, body = await broker.call("GET", f"/agents/{broker.agent}/efforts")
    expect(code == 200, f"GET /agents/{{agent}}/efforts gave {code}")
    efforts = checked("EffortList", body)
    expect(isinstance(efforts["efforts"], list) and efforts["default"] in efforts["efforts"],
           "the default effort is not in the list of efforts")


async def session_create_read_list_delete(broker: BrokerUnderTest) -> None:
    session_id = await broker.new_session_id()
    path = f"/agents/{broker.agent}/sessions"
    code, body = await broker.call("GET", f"{path}/{session_id}")
    expect(code == 200, f"GET /agents/{{agent}}/sessions/{{id}} gave {code}")
    expect(checked("Session", body).get("id") == session_id, "GET of the session gives another session")
    code, body = await broker.call("GET", f"{path}?client=contract")
    expect(code == 200, f"GET /agents/{{agent}}/sessions gave {code}")
    sessions = checked("SessionList", body)["sessions"]
    expect(isinstance(sessions, list) and any(isinstance(s, dict) and s.get("id") == session_id for s in sessions),
           "the list of the client does not have the new session")
    code, _ = await broker.call("DELETE", f"{path}/{session_id}")
    expect(code == 204, f"DELETE gave {code}, not 204")
    code, body = await broker.call("GET", f"{path}/{session_id}")
    expect(code == 404, f"a deleted session gave {code}, not 404")
    checked("ErrorResponse", body)


async def session_list_needs_the_client(broker: BrokerUnderTest) -> None:
    code, body = await broker.call("GET", f"/agents/{broker.agent}/sessions")
    expect(code == 400, f"a list with no client gave {code}, not 400")
    expect(checked("ErrorResponse", body).get("error") == "bad_request", "a list with no client is not bad_request")


async def stream_starts_with_state(broker: BrokerUnderTest) -> None:
    session_id = await broker.new_session_id()
    event, body = await broker.first_event(session_id)
    expect(event == "state", f"the first event is {event}, not state")
    expect(body.get("agent") == broker.agent, "the first event does not have the name of the agent")
    expect(body.get("session") == session_id, "the first event does not have the session")


async def command_and_interrupt(broker: BrokerUnderTest) -> None:
    session_id = await broker.new_session_id()
    path = f"/agents/{broker.agent}/sessions/{session_id}"
    command: JsonObject = {"id": str(uuid.uuid4()), "text": "contract", "mode": "text"}
    code, body = await broker.call("POST", f"{path}/commands", command)
    expect(code == 202, f"a command gave {code}, not 202")
    accepted = checked("CommandAccepted", body)
    expect(accepted.get("status") == "accepted" and accepted.get("id") == command["id"],
           "a new command is not accepted with its ID")
    code, body = await broker.call("POST", f"{path}/interrupt")
    expect(code == 200, f"an interrupt gave {code}")
    expect(checked("SessionResult", body).get("session_state") == "idle", "an interrupt does not give the state idle")


BROKER_CASES: dict[str, BrokerCase] = {
    "wrong_login": wrong_login,
    "agent_list": agent_list,
    "unknown_agent": unknown_agent,
    "models_and_efforts": models_and_efforts,
    "session_create_read_list_delete": session_create_read_list_delete,
    "session_list_needs_the_client": session_list_needs_the_client,
    "stream_starts_with_state": stream_starts_with_state,
    "command_and_interrupt": command_and_interrupt,
}


async def run_broker_contract(base_url: str, *, username: str, password: str, cert_file: Path, agent: str,
                              workspace: str = "contract") -> dict[str, str]:
    """Run each case against the broker at ``base_url``. Give the failed cases: name -> reason."""
    failed: dict[str, str] = {}
    connector = aiohttp.TCPConnector(ssl=client_context(cert_file))
    async with aiohttp.ClientSession(connector=connector, timeout=aiohttp.ClientTimeout(total=30)) as http:
        broker = BrokerUnderTest(http=http, base_url=base_url.rstrip("/"), username=username, password=password,
                                 agent=agent, workspace=workspace)
        for name, case in BROKER_CASES.items():
            try:
                await case(broker)
            except BrokerContractError as exc:
                failed[name] = str(exc)
    return failed
