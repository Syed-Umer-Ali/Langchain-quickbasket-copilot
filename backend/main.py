"""FastAPI app for QuickBasket Support Copilot (Bonus 3: backend API)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field, field_validator

from backend.auth import get_current_user
from backend.config import PROJECT_ROOT, BackendSettings, get_settings
from backend.persistence import PersistentStore
from backend.repository import InMemoryRepository, NeonRepository, Repository
from copilot.agent import build_agent
from copilot.config import get_model
from copilot.logs import summarize_logs

FRONTEND_DIR = PROJECT_ROOT / "frontend"


class ChatRequest(BaseModel):
    """POST /chat input."""

    thread_id: str = Field(min_length=1)
    message: str = Field(min_length=1)

    @field_validator("thread_id")
    @classmethod
    def _thread_id_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("thread_id must not be blank")
        return value


class ApproveRequest(BaseModel):
    """POST /approve input."""

    thread_id: str = Field(min_length=1)
    decision: Literal["approve", "reject"]
    reason: str = ""

    @field_validator("thread_id")
    @classmethod
    def _thread_id_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("thread_id must not be blank")
        return value


def _reply_text(message: Any) -> str:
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


def _last_ai_text(messages: list[Any]) -> str:
    for message in reversed(messages):
        if getattr(message, "type", None) == "ai" and not getattr(
            message, "tool_calls", None
        ):
            text = _reply_text(message)
            if text:
                return text
    return ""


def _build_checkpointer(database_url: str) -> tuple[Any, Any]:
    """Use Postgres checkpointer when DATABASE_URL is set, else in-memory."""
    if not database_url:
        return InMemorySaver(), None
    import psycopg
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row

    conn = psycopg.connect(
        database_url,
        autocommit=True,
        row_factory=dict_row,
        prepare_threshold=0,
    )
    saver = PostgresSaver(conn)
    saver.setup()
    return saver, conn


def _make_model(app: FastAPI) -> Any:
    try:
        return app.state.model_factory()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Model configuration error: {exc}",
        ) from exc


def _thread_owner(app: FastAPI, thread_id: str) -> str | None:
    repository: Repository = app.state.repository
    return repository.get_thread_owner(thread_id)


def _get_or_create_store(
    app: FastAPI, user_id: str, thread_id: str, *, create: bool
) -> PersistentStore:
    repository: Repository = app.state.repository
    owner = repository.get_thread_owner(thread_id)
    if owner is None and create:
        repository.create_thread(thread_id, user_id)
        owner = repository.get_thread_owner(thread_id)
    if owner is None or owner != user_id:
        raise HTTPException(status_code=404, detail="Thread not found")
    stores: dict[str, PersistentStore] = app.state.stores
    store = stores.get(thread_id)
    if store is None:
        store = PersistentStore(
            repository=repository,
            user_id=user_id,
            thread_id=thread_id,
        )
        stores[thread_id] = store
    return store


def _format_result(
    app: FastAPI, store: PersistentStore, thread_id: str, result: dict[str, Any]
) -> dict[str, Any]:
    interrupts = result.get("__interrupt__")
    if interrupts:
        interrupt = interrupts[0]
        value = getattr(interrupt, "value", {}) or {}
        action_requests = list(value.get("action_requests", []))
        actions: list[dict[str, Any]] = []
        for action in action_requests:
            name = str(action.get("name", ""))
            args = action.get("args") or {}
            item: dict[str, Any] = {"name": name, "args": args}
            if name == "issue_refund":
                checked = store.check_refund(
                    str(args.get("order_id", "")),
                    str(args.get("sku", "")),
                    str(args.get("reason", "")),
                )
                item["amount"] = int(checked.get("amount", 0))
            actions.append(item)
        app.state.pending[thread_id] = action_requests
        return {
            "status": "approval_required",
            "thread_id": thread_id,
            "action_requests": actions,
        }
    app.state.pending.pop(thread_id, None)
    return {
        "status": "reply",
        "thread_id": thread_id,
        "reply": _last_ai_text(list(result.get("messages") or [])),
    }


def create_app(
    *,
    model_factory: Callable[[], Any] | None = None,
    repository: Repository | None = None,
    checkpointer: Any = None,
    settings: BackendSettings | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
) -> FastAPI:
    """Build the FastAPI app with injectable dependencies for tests."""
    settings = settings or get_settings()
    if repository is None:
        if settings.database_url:
            repository = NeonRepository(settings.database_url)
        else:
            repository = InMemoryRepository()
    checkpointer_conn: Any = None
    if checkpointer is None:
        checkpointer, checkpointer_conn = _build_checkpointer(settings.database_url)

    app = FastAPI(title="QuickBasket Support Copilot API")
    app.state.settings = settings
    app.state.repository = repository
    app.state.checkpointer = checkpointer
    app.state.checkpointer_conn = checkpointer_conn
    app.state.model_factory = model_factory or get_model
    app.state.log_path = str(log_path)
    app.state.stores = {}
    app.state.pending = {}

    @app.get("/api/config")
    def public_config(request: Request) -> dict[str, str]:
        current: BackendSettings = request.app.state.settings
        return {
            "clerk_publishable_key": current.clerk_publishable_key,
            "api_base_url": current.api_base_url,
        }

    @app.post("/chat")
    def chat(
        payload: ChatRequest,
        request: Request,
        user_id: str = Depends(get_current_user),
    ) -> dict[str, Any]:
        store = _get_or_create_store(
            request.app, user_id, payload.thread_id, create=True
        )
        model = _make_model(request.app)
        agent = build_agent(
            model,
            store,
            checkpointer=request.app.state.checkpointer,
            log_path=request.app.state.log_path,
        )
        config = {"configurable": {"thread_id": payload.thread_id}}
        try:
            result = agent.invoke(
                {"messages": [{"role": "user", "content": payload.message}]},
                config=config,
            )
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - never crash the server
            raise HTTPException(status_code=500, detail="Chat request failed") from exc
        return _format_result(request.app, store, payload.thread_id, result)

    @app.post("/approve")
    def approve(
        payload: ApproveRequest,
        request: Request,
        user_id: str = Depends(get_current_user),
    ) -> dict[str, Any]:
        owner = _thread_owner(request.app, payload.thread_id)
        if owner is None or owner != user_id:
            raise HTTPException(status_code=404, detail="Thread not found")
        pending = request.app.state.pending.get(payload.thread_id)
        if not pending:
            raise HTTPException(
                status_code=400, detail="No refund is waiting for approval"
            )
        store = _get_or_create_store(
            request.app, user_id, payload.thread_id, create=False
        )
        model = _make_model(request.app)
        agent = build_agent(
            model,
            store,
            checkpointer=request.app.state.checkpointer,
            log_path=request.app.state.log_path,
        )
        decisions = [
            {"type": payload.decision, "message": payload.reason}
            for _ in pending
        ]
        config = {"configurable": {"thread_id": payload.thread_id}}
        try:
            result = agent.invoke(
                Command(resume={"decisions": decisions}),
                config=config,
            )
        except Exception as exc:  # noqa: BLE001 - never crash the server
            raise HTTPException(status_code=500, detail="Approval failed") from exc
        return _format_result(request.app, store, payload.thread_id, result)

    @app.get("/tickets")
    def tickets(
        request: Request,
        user_id: str = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        return request.app.state.repository.list_tickets(user_id)

    @app.get("/refunds")
    def refunds(
        request: Request,
        user_id: str = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        return request.app.state.repository.list_refunds(user_id)

    @app.get("/logs/summary")
    def logs_summary(
        request: Request,
        user_id: str = Depends(get_current_user),
    ) -> dict[str, int]:
        return summarize_logs(request.app.state.log_path)

    if FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")

    return app


app = create_app()
