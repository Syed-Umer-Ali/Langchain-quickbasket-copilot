"""FastAPI backend for the QuickBasket customer assistant (A8-A12, G15, G16)."""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from copilot.config import (
    DEFAULT_LOG_PATH,
    db_path as settings_db_path,
    frontend_origin as settings_frontend_origin,
    get_embeddings,
    get_model,
    get_vector_client,
    log_path as settings_log_path,
    max_messages_per_10_min,
    min_score,
    qdrant_collection,
    staff_password as settings_staff_password,
    staff_username as settings_staff_username,
)
from copilot.customer_agent import (
    TICKET_REPLY_SUFFIX,
    _normalize_customer_id,
    _owns_order,
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.history import ChatHistory
from copilot.knowledge import HelpSearch
from copilot.logs import log_event
from copilot.store import Store
from copilot.tickets import (
    TicketDesk,
    approve_refund_ticket,
    detect_handover,
    reject_refund_ticket,
)

LOGIN_WINDOW_SECONDS = 600
MAX_WRONG_LOGINS = 5
MESSAGE_WINDOW_SECONDS = 600
WRONG_LOGIN_DETAIL = "Wrong customer ID or digits."
ORDER_ID_IN_TEXT_RE = re.compile(r"(?<![A-Za-z0-9])#?\s*qb[\s-]*(\d{4})(?!\d)", re.IGNORECASE)


class LoginRequest(BaseModel):
    customer_id: str
    last4: str


class ChatRequest(BaseModel):
    chat_id: str
    message: str


class StaffLoginRequest(BaseModel):
    username: str
    password: str


class StaffReplyRequest(BaseModel):
    text: str


class StaffStageRequest(BaseModel):
    status: str


class StaffRefundRequest(BaseModel):
    action: str
    reason: str = ""


def _recent(times: list[float], now: float, window: int) -> list[float]:
    return [stamp for stamp in times if now - stamp < window]


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    return token or None


def _message_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return str(content)


def _tool_messages_after_last_human(messages: list[Any]) -> list[Any]:
    start = 0
    for index, message in enumerate(messages):
        if isinstance(message, HumanMessage) or getattr(message, "type", None) == "human":
            start = index + 1
    return list(messages[start:])


def _tool_failed(agent: Any, customer_id: str, chat_id: str) -> bool:
    """Return True when this message's tool results show an error (A11)."""
    try:
        state = agent.get_state(
            {"configurable": {"thread_id": f"{customer_id}:{chat_id}"}}
        )
        values = getattr(state, "values", {}) or {}
        messages = values.get("messages", []) if isinstance(values, dict) else []
    except Exception:  # noqa: BLE001 - inspection must never break the request
        return False

    for message in _tool_messages_after_last_human(messages):
        if not (
            isinstance(message, ToolMessage) or getattr(message, "type", None) == "tool"
        ):
            continue
        if getattr(message, "status", None) == "error":
            return True
        content = _message_text(message).strip()
        if content.startswith("{"):
            try:
                parsed = json.loads(content)
            except (json.JSONDecodeError, ValueError):
                continue
            if isinstance(parsed, dict):
                if parsed.get("error"):
                    return True
                if parsed.get("ok") is False:
                    return True
    return False


def _mentioned_order_id(
    customers: dict[str, dict[str, Any]], customer_id: str, message: str
) -> str | None:
    match = ORDER_ID_IN_TEXT_RE.search(message)
    if match is None:
        return None
    candidate = f"QB-{match.group(1)}"
    return _owns_order(customers, customer_id, candidate)


def _ticket_line(ticket: dict[str, str]) -> str:
    return (
        f"\n\nTicket {ticket['ticket_id']} is {ticket['status']}. "
        f"{TICKET_REPLY_SUFFIX}"
    )


def _hydrate_agent(
    agent: Any, customer_id: str, chat_id: str, history_rows: list[dict[str, Any]]
) -> None:
    """Seed the agent thread from saved history after a restart or cold start."""
    if not history_rows:
        return
    config = {"configurable": {"thread_id": f"{customer_id}:{chat_id}"}}
    try:
        state = agent.get_state(config)
        values = getattr(state, "values", {}) or {}
        existing = values.get("messages", []) if isinstance(values, dict) else []
    except Exception:  # noqa: BLE001 - inspection must never break the chat
        existing = []
    if existing:
        return
    messages: list[Any] = []
    for row in history_rows:
        role = str(row.get("role", ""))
        text = str(row.get("text", ""))
        if not text:
            continue
        if role == "user":
            messages.append(HumanMessage(content=text))
        elif role == "assistant":
            messages.append(AIMessage(content=text))
    if not messages:
        return
    try:
        agent.update_state(config, {"messages": messages})
    except Exception:  # noqa: BLE001 - missing memory must never break the chat
        return


def create_app(
    model: Any = None,
    store: Any = None,
    desk: Any = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
    frontend_origin: str | None = None,
    max_messages: int | None = None,
    history_db_path: str | Path | None = None,
) -> FastAPI:
    """Create the customer assistant FastAPI app; None parts come from settings."""
    if str(log_path) == DEFAULT_LOG_PATH:
        log_path = settings_log_path()
    else:
        log_path = str(log_path)
    if customers is None:
        customers = load_customers()
    if model is None:
        model = get_model()
    if store is None:
        store = Store(db_path=settings_db_path())
    desk_was_none = desk is None
    if desk is None:
        desk = TicketDesk(
            db_path=settings_db_path(), model=model, log_path=log_path
        )
    if search is None:
        search = HelpSearch(
            get_vector_client(),
            get_embeddings(),
            collection=qdrant_collection(),
            min_score=min_score(),
        )
    if frontend_origin is None:
        frontend_origin = settings_frontend_origin()
    if max_messages is None:
        max_messages = max_messages_per_10_min()
    if history_db_path is None:
        if desk_was_none:
            history_db_path = settings_db_path()
        else:
            candidate = str(getattr(desk, "db_path", ":memory:"))
            history_db_path = (
                candidate if candidate and candidate != ":memory:" else ":memory:"
            )
    history = ChatHistory(db_path=history_db_path)

    app = FastAPI(title="QuickBasket Customer Assistant", version="0.1.0")
    origins = [part.strip() for part in str(frontend_origin).split(",") if part.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    agent = build_customer_agent(
        model,
        store,
        desk,
        search,
        customers,
        checkpointer=InMemorySaver(),
        log_path=log_path,
    )

    state = app.state
    state.model = model
    state.store = store
    state.desk = desk
    state.search = search
    state.customers = customers
    state.agent = agent
    state.log_path = log_path
    state.sessions = {}
    state.login_failures = {}
    state.staff_sessions = {}
    state.staff_login_failures = {}
    state.message_times = {}
    state.history = history
    state.max_messages = int(max_messages)
    state.frontend_origin = frontend_origin
    state.lock = threading.Lock()

    def current_customer(
        request: Request, authorization: str | None = Header(default=None)
    ) -> str:
        token = _bearer_token(authorization)
        app_state = request.app.state
        with app_state.lock:
            customer_id = app_state.sessions.get(token) if token else None
        if not customer_id and token:
            try:
                customer_id = app_state.history.get_session(token, "customer")
            except Exception:  # noqa: BLE001 - fall back to in-memory sessions
                customer_id = None
            if customer_id:
                with app_state.lock:
                    app_state.sessions[token] = customer_id
        if not customer_id:
            raise HTTPException(status_code=401, detail="Not logged in.")
        return str(customer_id)

    def current_staff(
        request: Request, authorization: str | None = Header(default=None)
    ) -> str:
        token = _bearer_token(authorization)
        app_state = request.app.state
        with app_state.lock:
            username = app_state.staff_sessions.get(token) if token else None
        if not username and token:
            try:
                username = app_state.history.get_session(token, "staff")
            except Exception:  # noqa: BLE001 - fall back to in-memory sessions
                username = None
            if username:
                with app_state.lock:
                    app_state.staff_sessions[token] = username
        if not username:
            raise HTTPException(status_code=401, detail="Staff login required.")
        return str(username)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/login")
    def login(body: LoginRequest, request: Request) -> dict[str, str]:
        app_state = request.app.state
        customers_map = app_state.customers
        canonical = _normalize_customer_id(customers_map, body.customer_id)
        key = canonical or str(body.customer_id or "").strip().upper() or "UNKNOWN"
        now = time.monotonic()

        with app_state.lock:
            failures = _recent(
                app_state.login_failures.get(key, []), now, LOGIN_WINDOW_SECONDS
            )
            app_state.login_failures[key] = failures
            if len(failures) >= MAX_WRONG_LOGINS:
                log_event(
                    app_state.log_path,
                    "rate_limited",
                    level="WARNING",
                    customer_id=key,
                )
                raise HTTPException(
                    status_code=429,
                    detail="Too many wrong login attempts. Try again in 10 minutes.",
                )

        ok = canonical is not None and check_login(
            customers_map, body.customer_id, body.last4
        )
        if not ok:
            with app_state.lock:
                app_state.login_failures.setdefault(key, []).append(now)
            log_event(
                app_state.log_path,
                "login",
                level="WARNING",
                customer_id=key,
                ok=False,
            )
            raise HTTPException(status_code=401, detail=WRONG_LOGIN_DETAIL)

        token = secrets.token_urlsafe(32)
        with app_state.lock:
            app_state.login_failures[key] = []
            app_state.sessions[token] = canonical
        try:
            app_state.history.save_session(token, "customer", canonical)
        except Exception:  # noqa: BLE001 - login still works without saved session
            pass
        log_event(
            app_state.log_path,
            "login",
            level="INFO",
            customer_id=canonical,
            ok=True,
        )
        return {
            "token": token,
            "customer_id": canonical,
            "name": str(customers_map[canonical].get("name", "")),
        }

    @app.post("/api/logout")
    def logout(
        request: Request, authorization: str | None = Header(default=None)
    ) -> dict[str, bool]:
        token = _bearer_token(authorization)
        known = False
        if token:
            try:
                known = bool(request.app.state.history.get_session(token, "customer"))
            except Exception:  # noqa: BLE001
                known = False
        with request.app.state.lock:
            if token and token in request.app.state.sessions:
                known = True
            if not token or not known:
                raise HTTPException(status_code=401, detail="Not logged in.")
            request.app.state.sessions.pop(token, None)
        try:
            request.app.state.history.delete_session(token)
        except Exception:  # noqa: BLE001 - logout still succeeds
            pass
        return {"ok": True}

    @app.post("/api/chat")
    def chat(
        body: ChatRequest,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        customer_id = current_customer(request, authorization)
        app_state = request.app.state
        chat_id = str(body.chat_id or "").strip()
        if not chat_id:
            raise HTTPException(status_code=400, detail="chat_id is required.")
        message = body.message if isinstance(body.message, str) else str(body.message)
        now = time.monotonic()

        with app_state.lock:
            stamps = _recent(
                app_state.message_times.get(customer_id, []),
                now,
                MESSAGE_WINDOW_SECONDS,
            )
            if len(stamps) >= app_state.max_messages:
                log_event(
                    app_state.log_path,
                    "rate_limited",
                    level="WARNING",
                    customer_id=customer_id,
                )
                raise HTTPException(
                    status_code=429,
                    detail="You have sent too many messages. Please wait a few minutes and try again.",
                )
            stamps.append(now)
            app_state.message_times[customer_id] = stamps

        desk = app_state.desk
        log_path = app_state.log_path
        handover_ticket: dict[str, str] | None = None
        reason = detect_handover(message)
        if reason:
            summary = " ".join(message.split()).strip()[:200] or "Customer asked for help."
            try:
                created = desk.create(
                    customer_id=customer_id,
                    reason=reason,
                    summary=summary,
                    order_id=_mentioned_order_id(
                        app_state.customers, customer_id, message
                    ),
                    chat_summary=message,
                )
            except Exception as exc:  # noqa: BLE001 - never crash the chat
                log_event(
                    log_path,
                    "error",
                    level="ERROR",
                    customer_id=customer_id,
                    where="handover",
                    error=f"{type(exc).__name__}: {exc}",
                )
                created = {"ok": False}
            if isinstance(created, dict) and created.get("ok"):
                ticket_id = str(created["ticket_id"])
                stored = desk.get(ticket_id)
                status = (
                    str(stored["status"])
                    if stored
                    else str(created.get("status", "open"))
                )
                handover_ticket = {"ticket_id": ticket_id, "status": status}
                log_event(
                    log_path,
                    "escalated",
                    customer_id=customer_id,
                    reason=reason,
                    ticket_id=ticket_id,
                )

        try:
            prior = app_state.history.messages(customer_id, chat_id)
        except Exception:  # noqa: BLE001 - history is optional
            prior = []
        if prior:
            _hydrate_agent(app_state.agent, customer_id, chat_id, prior)
        try:
            result = chat_once(app_state.agent, customer_id, chat_id, message)
            reply = str(result.get("reply", ""))
            sources = list(result.get("sources", []))
            agent_ticket = result.get("ticket")
        except Exception as exc:  # noqa: BLE001 - A11: apology + ticket, no crash
            log_event(
                log_path,
                "error",
                level="ERROR",
                customer_id=customer_id,
                where="chat",
                error=f"{type(exc).__name__}: {exc}",
            )
            reply = ""
            sources = []
            agent_ticket = None
            try:
                created = desk.create(
                    customer_id=customer_id,
                    reason="tool_error",
                    summary="A tool failed while helping the customer.",
                    chat_summary=message,
                )
                if isinstance(created, dict) and created.get("ok"):
                    ticket_id = str(created["ticket_id"])
                    stored = desk.get(ticket_id)
                    agent_ticket = {
                        "ticket_id": ticket_id,
                        "status": str(stored["status"]) if stored else "open",
                    }
            except Exception:  # noqa: BLE001
                pass
            reply = (
                "Sorry, something went wrong on our side. "
                "I have asked our team to help you."
            )

        ticket: dict[str, str] | None = handover_ticket
        if ticket is None and isinstance(agent_ticket, dict):
            ticket = {
                "ticket_id": str(agent_ticket.get("ticket_id", "")),
                "status": str(agent_ticket.get("status", "open")),
            }
            if not ticket["ticket_id"]:
                ticket = None

        if ticket is None and _tool_failed(app_state.agent, customer_id, chat_id):
            try:
                created = desk.create(
                    customer_id=customer_id,
                    reason="tool_error",
                    summary="A tool failed while helping the customer.",
                    chat_summary=message,
                )
            except Exception:  # noqa: BLE001
                created = {"ok": False}
            if isinstance(created, dict) and created.get("ok"):
                ticket_id = str(created["ticket_id"])
                stored = desk.get(ticket_id)
                ticket = {
                    "ticket_id": ticket_id,
                    "status": str(stored["status"]) if stored else "open",
                }
            if not reply:
                reply = (
                    "Sorry, something went wrong on our side. "
                    "I have asked our team to help you."
                )

        if ticket is not None:
            reply = reply.rstrip() + _ticket_line(ticket)

        try:
            app_state.history.add_message(customer_id, chat_id, "user", message)
            app_state.history.add_message(
                customer_id,
                chat_id,
                "assistant",
                reply,
                sources=sources,
                ticket=ticket,
            )
        except Exception as exc:  # noqa: BLE001 - history must never break the chat
            log_event(
                log_path,
                "error",
                level="ERROR",
                customer_id=customer_id,
                where="history",
                error=f"{type(exc).__name__}: {exc}",
            )

        return {
            "chat_id": chat_id,
            "reply": reply,
            "sources": sources,
            "ticket": ticket,
        }

    @app.get("/api/chat/history")
    def chat_history(
        request: Request,
        chat_id: str = "",
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        customer_id = current_customer(request, authorization)
        history = request.app.state.history
        try:
            resolved_chat_id = str(chat_id or "").strip() or (
                history.latest_chat_id(customer_id) or ""
            )
            rows = (
                history.messages(customer_id, resolved_chat_id)
                if resolved_chat_id
                else []
            )
        except Exception as exc:  # noqa: BLE001 - never crash
            log_event(
                request.app.state.log_path,
                "error",
                level="ERROR",
                customer_id=customer_id,
                where="history",
                error=f"{type(exc).__name__}: {exc}",
            )
            resolved_chat_id = ""
            rows = []
        return {"chat_id": resolved_chat_id or None, "messages": rows}

    @app.get("/api/tickets")
    def my_tickets(
        request: Request, authorization: str | None = Header(default=None)
    ) -> dict[str, Any]:
        customer_id = current_customer(request, authorization)
        try:
            tickets = request.app.state.desk.for_customer(customer_id)
        except Exception as exc:  # noqa: BLE001 - never crash
            log_event(
                request.app.state.log_path,
                "error",
                level="ERROR",
                customer_id=customer_id,
                where="tickets",
                error=f"{type(exc).__name__}: {exc}",
            )
            tickets = []
        return {"tickets": tickets}

    @app.post("/api/staff/login")
    def staff_login(
        body: StaffLoginRequest, request: Request
    ) -> dict[str, str]:
        app_state = request.app.state
        now = time.monotonic()
        with app_state.lock:
            failures = _recent(
                app_state.staff_login_failures.get("staff", []),
                now,
                LOGIN_WINDOW_SECONDS,
            )
            app_state.staff_login_failures["staff"] = failures
            if len(failures) >= MAX_WRONG_LOGINS:
                log_event(
                    app_state.log_path,
                    "rate_limited",
                    level="WARNING",
                    customer_id="STAFF",
                )
                raise HTTPException(
                    status_code=429,
                    detail="Too many wrong login attempts. Try again in 10 minutes.",
                )

        username = str(body.username or "").strip()
        password = str(body.password or "")
        if (
            username != settings_staff_username()
            or password != settings_staff_password()
        ):
            with app_state.lock:
                app_state.staff_login_failures.setdefault("staff", []).append(now)
            log_event(
                app_state.log_path,
                "staff_login",
                level="WARNING",
                customer_id="STAFF",
                ok=False,
            )
            raise HTTPException(status_code=401, detail="Wrong staff username or password.")

        token = secrets.token_urlsafe(32)
        with app_state.lock:
            app_state.staff_login_failures["staff"] = []
            app_state.staff_sessions[token] = username
        try:
            app_state.history.save_session(token, "staff", username)
        except Exception:  # noqa: BLE001 - login still works without saved session
            pass
        log_event(
            app_state.log_path,
            "staff_login",
            level="INFO",
            customer_id="STAFF",
            ok=True,
        )
        return {"token": token, "username": username, "role": "staff"}

    @app.post("/api/staff/logout")
    def staff_logout(
        request: Request, authorization: str | None = Header(default=None)
    ) -> dict[str, bool]:
        token = _bearer_token(authorization)
        known = False
        if token:
            try:
                known = bool(request.app.state.history.get_session(token, "staff"))
            except Exception:  # noqa: BLE001
                known = False
        with request.app.state.lock:
            if token and token in request.app.state.staff_sessions:
                known = True
            if not token or not known:
                raise HTTPException(status_code=401, detail="Staff login required.")
            request.app.state.staff_sessions.pop(token, None)
        try:
            request.app.state.history.delete_session(token)
        except Exception:  # noqa: BLE001 - logout still succeeds
            pass
        return {"ok": True}

    @app.get("/api/staff/tickets")
    def staff_tickets(
        request: Request,
        scope: str = "open",
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        current_staff(request, authorization)
        desk = request.app.state.desk
        try:
            tickets = desk.all_tickets() if scope == "all" else desk.open_tickets()
        except Exception as exc:  # noqa: BLE001
            log_event(
                request.app.state.log_path,
                "error",
                level="ERROR",
                customer_id="STAFF",
                where="staff_tickets",
                error=f"{type(exc).__name__}: {exc}",
            )
            tickets = []
        return {"tickets": tickets}

    @app.get("/api/staff/tickets/{ticket_id}")
    def staff_ticket(
        ticket_id: str,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        current_staff(request, authorization)
        ticket = request.app.state.desk.get(ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket not found.")
        return {"ticket": ticket}

    @app.post("/api/staff/tickets/{ticket_id}/reply")
    def staff_reply(
        ticket_id: str,
        body: StaffReplyRequest,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        current_staff(request, authorization)
        text = str(body.text or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Reply text is required.")
        result = request.app.state.desk.reply(ticket_id, text)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error")))
        return {"ok": True, "ticket": request.app.state.desk.get(ticket_id)}

    @app.post("/api/staff/tickets/{ticket_id}/stage")
    def staff_stage(
        ticket_id: str,
        body: StaffStageRequest,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        current_staff(request, authorization)
        result = request.app.state.desk.set_status(ticket_id, body.status)
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error")))
        return {"ok": True, "ticket": request.app.state.desk.get(ticket_id)}

    @app.post("/api/staff/tickets/{ticket_id}/refund")
    def staff_refund(
        ticket_id: str,
        body: StaffRefundRequest,
        request: Request,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        current_staff(request, authorization)
        action = str(body.action or "").strip().lower()
        if action == "approve":
            result = approve_refund_ticket(
                request.app.state.desk, request.app.state.store, ticket_id
            )
        elif action == "reject":
            result = reject_refund_ticket(
                request.app.state.desk, ticket_id, body.reason
            )
        else:
            raise HTTPException(status_code=400, detail="Action must be approve or reject.")
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=str(result.get("error")))
        return {**result, "ticket": request.app.state.desk.get(ticket_id)}

    web_dir = Path(__file__).resolve().parent.parent / "web"
    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app
