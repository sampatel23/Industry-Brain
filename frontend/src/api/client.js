/**
 * API client — thin wrapper around fetch for all backend calls.
 *
 * All requests go through the Vite proxy (/api → http://127.0.0.1:8000)
 * so we don't deal with CORS in development.
 */

const BASE = '/api';

async function request(path, options = {}) {
  const url = `${BASE}${path}`;
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  });

  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }

  return res.json();
}

// ── Query ────────────────────────────────────────────────────
export async function postQuery(workspaceId, query, sessionId = null) {
  return request('/query', {
    method: 'POST',
    body: JSON.stringify({
      workspace_id: workspaceId,
      query,
      session_id: sessionId,
    }),
  });
}

// ── Workspace ────────────────────────────────────────────────
export async function createWorkspace(name, industryType = null) {
  return request('/workspace', {
    method: 'POST',
    body: JSON.stringify({ name, industry_type: industryType }),
  });
}

export async function listAssets(workspaceId) {
  return request(`/workspace/${workspaceId}/assets`);
}

export async function listDocuments(workspaceId) {
  return request(`/workspace/${workspaceId}/documents`);
}

export async function listChatSessions(workspaceId) {
  return request(`/workspace/${workspaceId}/chat-sessions`);
}

export async function fetchSessionMessages(workspaceId, sessionId) {
  return request(`/workspace/${workspaceId}/chat-sessions/${sessionId}/messages`);
}

export async function updateSessionTitle(workspaceId, sessionId, title) {
  return request(`/workspace/${workspaceId}/chat-sessions/${sessionId}`, {
    method: 'PATCH',
    body: JSON.stringify({ title }),
  });
}

export async function deleteChatSession(workspaceId, sessionId) {
  return request(`/workspace/${workspaceId}/chat-sessions/${sessionId}`, {
    method: 'DELETE',
  });
}

// ── Ingest ───────────────────────────────────────────────────
export async function ingestPDF(workspaceId, documentType, file) {
  const form = new FormData();
  form.append('workspace_id', workspaceId);
  form.append('document_type', documentType);
  form.append('file', file);

  const res = await fetch(`${BASE}/ingest/pdf`, {
    method: 'POST',
    body: form,
  });

  if (!res.ok) throw new Error(`Ingest PDF failed: ${res.status}`);
  return res.json();
}

export async function ingestCSV(workspaceId, file) {
  const form = new FormData();
  form.append('workspace_id', workspaceId);
  form.append('file', file);

  const res = await fetch(`${BASE}/ingest/csv`, {
    method: 'POST',
    body: form,
  });

  if (!res.ok) throw new Error(`Ingest CSV failed: ${res.status}`);
  return res.json();
}

export async function syncGraph(workspaceId) {
  return request('/ingest/sync-graph', {
    method: 'POST',
    body: JSON.stringify({ workspace_id: workspaceId }),
  });
}

// ── Detect ───────────────────────────────────────────────────
export async function detectPID(workspaceId, file) {
  const form = new FormData();
  form.append('workspace_id', workspaceId);
  form.append('file', file);

  const res = await fetch(`${BASE}/detect/pid`, {
    method: 'POST',
    body: form,
  });

  if (!res.ok) throw new Error(`Detect PID failed: ${res.status}`);
  return res.json();
}

// ── Health ───────────────────────────────────────────────────
export async function checkHealth() {
  return request('/health');
}
