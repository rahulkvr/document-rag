<script lang="ts">
  import { onMount } from 'svelte';
  import { env } from '$env/dynamic/public';
  import {
    AlertCircle,
    Check,
    FileText,
    Loader2,
    Plus,
    Search,
    Send,
    Shield,
    Upload
  } from 'lucide-svelte';
  import type { AnswerResult, AppState, DocumentSummary, UploadResult } from '$lib/types';

  const apiBase = (env.PUBLIC_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '');

  let documents: DocumentSummary[] = [];
  let selectedIds: string[] = [];
  let answer: AnswerResult | null = null;
  let question = '';
  let setupError: string | null = null;
  let uploadError: string | null = null;
  let askError: string | null = null;
  let apiConfigured = false;
  let uploading = false;
  let asking = false;
  let loadingState = true;
  let fileInput: HTMLInputElement;

  $: readyDocuments = documents.filter((document) => document.status === 'ready');
  $: selectedCount = selectedIds.length;
  $: allSelected = readyDocuments.length > 0 && selectedCount === readyDocuments.length;

  onMount(() => {
    void loadState();
  });

  /**
   * Loads document status and API readiness, then reconciles selected sources.
   */
  async function loadState() {
    loadingState = true;
    setupError = null;

    try {
      const state = await apiJson<AppState>('/state');
      documents = state.documents;
      apiConfigured = state.apiConfigured;
      syncSelectedDocuments(state.documents);
    } catch (error) {
      setupError = messageFromError(error);
      documents = [];
      apiConfigured = false;
    } finally {
      loadingState = false;
    }
  }

  /**
   * Uploads selected PDFs to the backend and refreshes indexed document state.
   */
  async function uploadDocuments(event: SubmitEvent) {
    event.preventDefault();
    uploadError = null;
    answer = null;
    const files = Array.from(fileInput?.files ?? []);

    if (files.length === 0) {
      uploadError = 'Choose at least one PDF.';
      return;
    }

    const body = new FormData();
    for (const file of files) {
      body.append('files', file);
    }

    uploading = true;
    try {
      await apiJson<UploadResult>('/documents', { method: 'POST', body });
      fileInput.value = '';
      await loadState();
    } catch (error) {
      uploadError = messageFromError(error);
    } finally {
      uploading = false;
    }
  }

  /**
   * Sends the current question with selected ready documents and stores the cited answer.
   */
  async function askQuestion(event: SubmitEvent) {
    event.preventDefault();
    askError = null;
    answer = null;

    if (!question.trim()) {
      askError = 'Enter a question.';
      return;
    }

    if (selectedIds.length === 0) {
      askError = 'Select at least one ready document.';
      return;
    }

    asking = true;
    try {
      answer = await apiJson<AnswerResult>('/questions', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ question, documentIds: selectedIds })
      });
    } catch (error) {
      askError = messageFromError(error);
    } finally {
      asking = false;
    }
  }

  /**
   * Calls the backend API and unwraps JSON responses with consistent error handling.
   */
  async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${apiBase}${path}`, init);
    if (!response.ok) {
      throw new Error(await responseError(response));
    }

    return response.json() as Promise<T>;
  }

  /**
   * Converts FastAPI validation and user errors into display-ready messages.
   */
  async function responseError(response: Response) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;

    if (typeof detail === 'string') {
      return detail;
    }

    if (Array.isArray(detail)) {
      return detail.map((item) => item.msg ?? JSON.stringify(item)).join('; ');
    }

    return `Request failed with status ${response.status}.`;
  }

  /**
   * Keeps all ready documents selected while dropping IDs that are no longer ready.
   */
  function syncSelectedDocuments(nextDocuments: DocumentSummary[]) {
    const readyIds = nextDocuments.filter((document) => document.status === 'ready').map((document) => document.id);
    selectedIds = [...new Set([...selectedIds.filter((id) => readyIds.includes(id)), ...readyIds])];
  }

  function toggleAll() {
    selectedIds = allSelected ? [] : readyDocuments.map((document) => document.id);
  }

  function pageLabel(pageStart: number, pageEnd: number) {
    return pageStart === pageEnd ? `Page ${pageStart}` : `Pages ${pageStart}-${pageEnd}`;
  }

  function messageFromError(error: unknown) {
    return error instanceof Error ? error.message : 'Something went wrong.';
  }
</script>

<svelte:head>
  <title>Document RAG</title>
</svelte:head>

<main class="shell">
  <header class="topbar">
    <div class="brand-mark">
      <Search size={20} />
    </div>
    <div>
      <p class="eyebrow">Document RAG</p>
      <h1>PDF Question Answering</h1>
    </div>
  </header>

  <section class="workspace">
    <aside class="sources-panel">
      <div class="panel-header">
        <h2>Sources</h2>
      </div>

      <form class="upload-form" onsubmit={uploadDocuments}>
        <label class="add-source">
          <input bind:this={fileInput} name="files" type="file" accept="application/pdf,.pdf" multiple />
          {#if uploading}
            <Loader2 class="spin" size={17} />
            Indexing...
          {:else}
            <Plus size={17} />
            Add sources
          {/if}
        </label>
        <button class="upload-button" type="submit" disabled={uploading}>
          <Upload size={16} />
          Index
        </button>
      </form>

      {#if uploadError}
        <div class="notice error">
          <AlertCircle size={16} />
          {uploadError}
        </div>
      {/if}

      {#if setupError}
        <div class="notice error">
          <AlertCircle size={16} />
          {setupError}
        </div>
      {/if}

      <div class="source-toolbar">
        <span>{readyDocuments.length} ready</span>
        <button type="button" onclick={toggleAll}>
          {allSelected ? 'Clear all' : 'Select all'}
        </button>
      </div>

      <div class="source-list">
        {#if loadingState}
          <p class="empty">Loading sources...</p>
        {:else if documents.length === 0}
          <p class="empty">Upload PDFs to start asking grounded questions.</p>
        {:else}
          {#each documents as document}
            <label class:disabled={document.status !== 'ready'} class="source-item">
              <span class="source-icon">
                <FileText size={18} />
              </span>
              <span class="source-copy">
                <span class="source-name">{document.filename}</span>
                <span class="source-meta">
                  {document.status}
                  {#if document.status === 'ready'}
                    - {document.pageCount} pages - {document.chunkCount} chunks
                  {:else if document.error}
                    - {document.error}
                  {/if}
                </span>
              </span>
              <input
                type="checkbox"
                value={document.id}
                bind:group={selectedIds}
                disabled={document.status !== 'ready'}
              />
            </label>
          {/each}
        {/if}
      </div>
    </aside>

    <section class="chat-panel">
      <div class="panel-header chat-header">
        <h2>Chat</h2>
      </div>

      <div class="chat-body">
        <div class="hero">
          <div class="shield">
            <Shield size={34} />
          </div>
          <div>
            <p class="eyebrow">
              {selectedCount} {selectedCount === 1 ? 'source' : 'sources'} selected
            </p>
            <h2>Ask questions with source-backed citations</h2>
          </div>
        </div>

        {#if !apiConfigured}
          <div class="notice warning">
            <AlertCircle size={17} />
            Set <code>GEMINI_API_KEY</code> before asking questions.
          </div>
        {/if}

        {#if askError}
          <div class="notice error">
            <AlertCircle size={17} />
            {askError}
          </div>
        {/if}

        {#if answer}
          <article class="answer-card">
            <p>{answer.answer}</p>
            <div class="answer-actions">
              <span>{answer.retrievedCount} retrieved chunks</span>
              <span>{answer.citations.length} citations</span>
            </div>
          </article>

          <div class="citations">
            {#each answer.citations as citation}
              <article class="citation-card">
                <div class="citation-head">
                  <span>{citation.documentName}</span>
                  <strong>{pageLabel(citation.pageStart, citation.pageEnd)}</strong>
                </div>
                <p>{citation.excerpt}</p>
                <div class="citation-foot">
                  <Check size={15} />
                  {citation.rationale}
                </div>
              </article>
            {/each}
          </div>
        {:else}
          <div class="placeholder">
            <p>
              Answers will appear here with citations validated against the retrieved chunks. Upload a PDF, select it,
              and ask a question from the composer below.
            </p>
          </div>
        {/if}
      </div>

      <form id="ask-form" class="composer" onsubmit={askQuestion}>
        <textarea
          bind:value={question}
          name="question"
          rows="1"
          placeholder="Start typing..."
          aria-label="Question"
          disabled={asking || selectedCount === 0 || !apiConfigured}
        ></textarea>
        <div class="composer-meta">{selectedCount} {selectedCount === 1 ? 'source' : 'sources'}</div>
        <button type="submit" class="send-button" disabled={asking || selectedCount === 0 || !apiConfigured}>
          {#if asking}
            <Loader2 class="spin" size={22} />
          {:else}
            <Send size={22} />
          {/if}
        </button>
      </form>
    </section>
  </section>
</main>
