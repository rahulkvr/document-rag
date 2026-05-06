from pydantic import BaseModel, Field


class DocumentSummary(BaseModel):
    id: str
    filename: str
    status: str
    error: str | None
    pageCount: int
    chunkCount: int
    createdAt: str


class Citation(BaseModel):
    chunkId: str
    documentId: str
    documentName: str
    pageStart: int
    pageEnd: int
    excerpt: str
    rationale: str


class AnswerResult(BaseModel):
    answer: str
    citations: list[Citation]
    retrievedCount: int


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1)
    documentIds: list[str]


class AppState(BaseModel):
    documents: list[DocumentSummary]
    apiConfigured: bool


class UploadResult(BaseModel):
    uploaded: list[DocumentSummary]
