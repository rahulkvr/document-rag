from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import ensure_schema
from .documents import answer_question, delete_document, ingest_pdf, list_documents
from .errors import UserError
from .models import AnswerResult, AppState, QuestionRequest, UploadResult


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_schema()
    yield


app = FastAPI(title="Document RAG API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/state", response_model=AppState)
def state() -> AppState:
    return AppState(documents=list_documents(), apiConfigured=is_api_configured())


@app.post("/documents", response_model=UploadResult)
async def upload_documents(files: list[UploadFile] = File(...)) -> UploadResult:
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one PDF.")

    uploaded = []
    for file in files:
        uploaded.append(await run_user_action(ingest_pdf(file)))

    return UploadResult(uploaded=uploaded)


@app.delete("/documents/{document_id}", response_model=AppState)
async def remove_document(document_id: str) -> AppState:
    await run_user_action(run_in_threadpool(delete_document, document_id))
    return AppState(documents=await run_in_threadpool(list_documents), apiConfigured=is_api_configured())


@app.post("/questions", response_model=AnswerResult)
async def ask_question(request: QuestionRequest) -> AnswerResult:
    return await run_user_action(answer_question(request.question, request.documentIds))


async def run_user_action(awaitable):
    """Translate expected user errors from service functions into HTTP 400 responses."""

    try:
        return await awaitable
    except UserError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def is_api_configured() -> bool:
    settings = get_settings()
    return bool(settings.gemini_api_key or settings.use_vertexai)
