export type DocumentSummary = {
  id: string;
  filename: string;
  status: 'parsing' | 'ready' | 'failed';
  error: string | null;
  pageCount: number;
  chunkCount: number;
  createdAt: string;
};

export type Citation = {
  chunkId: string;
  documentId: string;
  documentName: string;
  pageStart: number;
  pageEnd: number;
  excerpt: string;
  rationale: string;
};

export type AnswerResult = {
  answer: string;
  citations: Citation[];
  retrievedCount: number;
};

export type UploadResult = {
  uploaded: DocumentSummary[];
};

export type AppState = {
  documents: DocumentSummary[];
  apiConfigured: boolean;
};
