import logging
import os
import secrets
from contextlib import asynccontextmanager
from threading import Lock
from typing import Annotated
from urllib.parse import urlsplit
from uuid import uuid4

from deerflow.client import DeerFlowClient
from deerflow.runtime.checkpointer.provider import get_checkpointer, reset_checkpointer
from deerflow.utils.thread_id import ThreadId
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from langchain_core.messages import AIMessage
from openai import APIError, APITimeoutError
from pydantic import BaseModel, ConfigDict, StringConstraints


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64000)]
    thread_id: ThreadId | None = None


class ChatResponse(BaseModel):
    thread_id: str
    reply: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    for name in ("MODEL_BASE_URL", "MODEL_NAME", "MODEL_API_KEY", "AGENT_API_TOKEN"):
        if not os.getenv(name, "").strip():
            raise RuntimeError(f"缺少环境变量 {name}")
    url = urlsplit(os.environ["MODEL_BASE_URL"])
    if url.scheme not in ("http", "https") or not url.hostname:
        raise RuntimeError("MODEL_BASE_URL 需要填写完整的 HTTP(S) 地址")
    app.state.token = os.environ["AGENT_API_TOKEN"].encode()
    app.state.client = DeerFlowClient(thinking_enabled=False)
    get_checkpointer()  # 启动时打开 SQLite，尽早发现挂载或权限问题。
    app.state.chat_lock = Lock()
    try:
        yield
    finally:
        reset_checkpointer()


app = FastAPI(title="DeerFlow Agent", lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)
log = logging.getLogger(__name__)


def authenticate(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if credentials is None or not secrets.compare_digest(credentials.credentials.encode(), request.app.state.token):
        raise HTTPException(401, "Agent 访问令牌无效", headers={"WWW-Authenticate": "Bearer"})


@app.get("/healthz")
def health():
    return {"status": "ok"}


def run_turn(client: DeerFlowClient, message: str, thread_id: str) -> str:
    # 最终状态也包含 ask_clarification 的提问，调用方可以在原会话直接作答。
    last_message = {}
    for event in client.stream(message, thread_id=thread_id):
        if event.type == "values" and event.data.get("messages"):
            last_message = event.data["messages"][-1]
    metadata = last_message.get("additional_kwargs", {})
    if metadata.get("deerflow_error_fallback"):
        # DeerFlow 会将部分上游异常转换成普通 AI 消息。
        if metadata.get("error_type") == "APITimeoutError":
            raise HTTPException(504, "模型服务响应超时")
        raise HTTPException(502, "模型调用失败，请检查模型配置与服务日志")
    if last_message.get("type") == "tool" and last_message.get("name") == "ask_clarification":
        return last_message["content"]
    if last_message.get("type") == "ai":
        text = AIMessage(content=last_message["content"]).text
        if text.strip():
            return text
    raise HTTPException(502, "本轮未收到可显示的回复")


@app.post("/chat", dependencies=[Depends(authenticate)])
def chat(body: ChatRequest, request: Request) -> ChatResponse:
    state = request.app.state
    thread_id = body.thread_id or str(uuid4())
    if not state.chat_lock.acquire(blocking=False):
        raise HTTPException(429, "Agent 正在处理另一条消息，请稍后重试", headers={"Retry-After": "2"})
    try:
        reply = run_turn(state.client, body.message, thread_id)
        return ChatResponse(thread_id=thread_id, reply=reply)
    except APITimeoutError:
        raise HTTPException(504, "模型服务响应超时") from None
    except APIError as exc:
        log.warning("模型调用失败 thread_id=%s error=%s status=%s", thread_id, type(exc).__name__, getattr(exc, "status_code", None))
        raise HTTPException(502, "模型调用失败，请检查模型配置与服务日志") from None
    finally:
        state.chat_lock.release()
