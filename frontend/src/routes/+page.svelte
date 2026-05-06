<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { env } from '$env/dynamic/public';
  import {
    AlertCircle,
    Check,
    FileText,
    Loader2,
    Plus,
    Send,
    Shield,
    Trash2,
    UserRound
  } from 'lucide-svelte';
  import type { AnswerResult, AppState, Citation, DocumentSummary, UploadResult } from '$lib/types';

  const apiBase = (env.PUBLIC_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '');

  type ChatMessage = {
    id: string;
    role: 'user' | 'assistant';
    content: string;
    citations?: Citation[];
    retrievedCount?: number;
    error?: boolean;
  };

  let documents: DocumentSummary[] = [];
  let selectedIds: string[] = [];
  let messages: ChatMessage[] = [];
  let question = '';
  let setupError: string | null = null;
  let uploadError: string | null = null;
  let askError: string | null = null;
  let apiConfigured = false;
  let uploading = false;
  let asking = false;
  let loadingState = true;
  let deletingId: string | null = null;
  let fileInput: HTMLInputElement;
  let askForm: HTMLFormElement;
  let chatBody: HTMLDivElement;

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
  async function uploadDocuments() {
    uploadError = null;
    clearConversation();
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
      await loadState();
    } catch (error) {
      uploadError = messageFromError(error);
    } finally {
      fileInput.value = '';
      uploading = false;
    }
  }

  /**
   * Removes an indexed document and refreshes source selection.
   */
  async function deleteDocument(document: DocumentSummary) {
    uploadError = null;
    setupError = null;
    deletingId = document.id;

    try {
      const state = await apiJson<AppState>(`/documents/${document.id}`, { method: 'DELETE' });
      const readyIds = state.documents
        .filter((nextDocument) => nextDocument.status === 'ready')
        .map((nextDocument) => nextDocument.id);
      documents = state.documents;
      apiConfigured = state.apiConfigured;
      selectedIds = selectedIds.filter((id) => id !== document.id && readyIds.includes(id));
      clearConversation();
    } catch (error) {
      uploadError = messageFromError(error);
    } finally {
      deletingId = null;
    }
  }

  /**
   * Sends the current question and appends the user/assistant turn to the transcript.
   */
  async function askQuestion(event: SubmitEvent) {
    event.preventDefault();
    askError = null;
    const prompt = question.trim();

    if (!prompt) {
      askError = 'Enter a question.';
      return;
    }

    if (selectedIds.length === 0) {
      askError = 'Select at least one ready document.';
      return;
    }

    messages = [...messages, { id: messageId(), role: 'user', content: prompt }];
    question = '';
    void scrollChatToBottom();

    asking = true;
    try {
      const result = await apiJson<AnswerResult>('/questions', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ question: prompt, documentIds: selectedIds })
      });
      messages = [
        ...messages,
        {
          id: messageId(),
          role: 'assistant',
          content: result.answer,
          citations: result.citations,
          retrievedCount: result.retrievedCount
        }
      ];
    } catch (error) {
      messages = [
        ...messages,
        { id: messageId(), role: 'assistant', content: messageFromError(error), error: true }
      ];
    } finally {
      asking = false;
      void scrollChatToBottom();
    }
  }

  function submitQuestionOnEnter(event: KeyboardEvent) {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) {
      return;
    }

    event.preventDefault();
    askForm.requestSubmit();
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
    clearConversation();
  }

  function pageLabel(pageStart: number, pageEnd: number) {
    return pageStart === pageEnd ? `Page ${pageStart}` : `Pages ${pageStart}-${pageEnd}`;
  }

  function messageId() {
    return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;
  }

  async function scrollChatToBottom() {
    await tick();
    chatBody?.scrollTo({ top: chatBody.scrollHeight, behavior: 'smooth' });
  }

  function clearConversation() {
    messages = [];
    askError = null;
  }

  function messageFromError(error: unknown) {
    return error instanceof Error ? error.message : 'Something went wrong.';
  }
</script>

<svelte:head>
  <title>Document RAG</title>
</svelte:head>

<main class="shell">
  <section class="workspace">
    <aside class="sources-panel">
      <div class="panel-header">
        <h2>Sources</h2>
      </div>

      <div class="upload-form">
        <label class:disabled={uploading} class="add-source">
          <input
            bind:this={fileInput}
            name="files"
            type="file"
            accept="application/pdf,.pdf"
            multiple
            disabled={uploading}
            onchange={uploadDocuments}
          />
          {#if uploading}
            <Loader2 class="spin" size={17} />
            Indexing...
          {:else}
            <Plus size={17} />
            Add sources
          {/if}
        </label>
      </div>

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
            <div class:disabled={document.status !== 'ready'} class="source-item">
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
                aria-label={`Select ${document.filename}`}
                onchange={clearConversation}
              />
              <button
                type="button"
                class="source-delete"
                aria-label={`Delete ${document.filename}`}
                title="Delete document"
                disabled={deletingId === document.id}
                onclick={() => deleteDocument(document)}
              >
                {#if deletingId === document.id}
                  <Loader2 class="spin" size={16} />
                {:else}
                  <Trash2 size={16} />
                {/if}
              </button>
            </div>
          {/each}
        {/if}
      </div>
    </aside>

    <section class="chat-panel">
      <div class="panel-header chat-header">
        <h2>Chat</h2>
        <span>{selectedCount} {selectedCount === 1 ? 'source' : 'sources'} selected</span>
      </div>

      <div class="chat-body" bind:this={chatBody}>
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

        {#if messages.length === 0}
          <div class="chat-empty">
            <Shield size={34} />
            <p>No messages yet.</p>
          </div>
        {/if}

        <div class="message-list">
          {#each messages as message}
            <article class:from-user={message.role === 'user'} class="message-row">
              {#if message.role === 'assistant'}
                <div class="message-avatar assistant-avatar">
                  <Shield size={18} />
                </div>
              {/if}

              <div class:error={message.error} class="message-bubble">
                <div class="message-role">{message.role === 'user' ? 'You' : 'Answer'}</div>
                <p>{message.content}</p>

                {#if message.role === 'assistant' && !message.error && message.citations}
                  <div class="answer-meta">
                    <span>{message.citations.length} {message.citations.length === 1 ? 'citation' : 'citations'}</span>
                    <span>{message.retrievedCount} chunks checked</span>
                  </div>

                  <div class="citations" aria-label="Sources">
                    <div class="sources-title">Sources</div>
                    {#each message.citations as citation, index}
                      <details class="citation-item">
                        <summary>
                          <span class="citation-marker">{index + 1}</span>
                          <span class="citation-copy">
                            <span class="citation-doc">{citation.documentName}</span>
                            <span class="citation-reason">
                              <Check size={14} />
                              {citation.rationale}
                            </span>
                          </span>
                          <strong>{pageLabel(citation.pageStart, citation.pageEnd)}</strong>
                        </summary>
                        <blockquote>{citation.excerpt}</blockquote>
                      </details>
                    {/each}
                  </div>
                {/if}
              </div>

              {#if message.role === 'user'}
                <div class="message-avatar user-avatar">
                  <UserRound size={18} />
                </div>
              {/if}
            </article>
          {/each}

          {#if asking}
            <article class="message-row">
              <div class="message-avatar assistant-avatar">
                <Shield size={18} />
              </div>
              <div class="message-bubble pending">
                <Loader2 class="spin" size={16} />
                Thinking...
              </div>
            </article>
          {/if}
        </div>
      </div>

      <div class="composer-wrap">
        <form bind:this={askForm} id="ask-form" class="composer" onsubmit={askQuestion}>
          <textarea
            bind:value={question}
            name="question"
            rows="1"
            placeholder="Ask a follow-up..."
            aria-label="Question"
            disabled={asking || selectedCount === 0 || !apiConfigured}
            onkeydown={submitQuestionOnEnter}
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
        {#if selectedCount === 0 || !apiConfigured}
          <div class="composer-status">
            {#if !apiConfigured}
              Gemini API is not configured.
            {:else}
              Select a ready source to chat.
            {/if}
          </div>
        {/if}
      </div>
    </section>
  </section>
</main>
