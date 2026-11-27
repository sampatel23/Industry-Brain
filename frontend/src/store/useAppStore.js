/**
 * Global app state — Zustand store.
 *
 * Manages workspace context, chat messages, chat sessions, and UI state.
 */

import { create } from 'zustand';
import {
  listChatSessions,
  fetchSessionMessages,
  deleteChatSession as deleteChatSessionApi,
  fetchLatestPID as fetchLatestPIDApi,
} from '../api/client';

const useAppStore = create((set, get) => ({
  // ── Workspace ──────────────────────────────────────────────
  workspaceId: localStorage.getItem('workspaceId') || '',
  workspaceName: localStorage.getItem('workspaceName') || '',

  workspaces: [],
  
  fetchWorkspaces: async () => {
    try {
      const res = await fetch('/api/workspace');
      if (res.ok) {
        const data = await res.json();
        const list = data.workspaces || [];
        set({ workspaces: list });

        const currentId = get().workspaceId;
        const exists = list.some((w) => w.id === currentId);
        if (!exists) {
          if (list.length > 0) {
            get().setWorkspace(list[0].id, list[0].name);
          } else {
            get().setWorkspace('', '');
          }
        }
      }
    } catch (e) {
      console.error("Failed to fetch workspaces:", e);
    }
  },

  setWorkspace: (id, name) => {
    localStorage.setItem('workspaceId', id);
    localStorage.setItem('workspaceName', name);
    // When switching workspaces, clear chat and diagram to guarantee isolation
    set({ 
      workspaceId: id, 
      workspaceName: name,
      messages: [],
      activeHighlights: [],
      activeDiagramUrl: '',
      chatSessions: [],
      activeChatSessionId: null,
      detectResult: null,
      detectLoadedWorkspace: '',
    });
    // Auto-fetch chat sessions for the new workspace
    if (id) {
      get().fetchChatSessions();
    }
  },

  // ── Chat Sessions ──────────────────────────────────────────
  chatSessions: [],
  activeChatSessionId: null,
  sessionsLoading: false,

  fetchChatSessions: async () => {
    const { workspaceId } = get();
    if (!workspaceId) return;
    set({ sessionsLoading: true });
    try {
      const data = await listChatSessions(workspaceId);
      set({ chatSessions: data.sessions || [] });
    } catch (e) {
      console.error("Failed to fetch chat sessions:", e);
    } finally {
      set({ sessionsLoading: false });
    }
  },

  loadChatSession: async (sessionId) => {
    const { workspaceId } = get();
    if (!workspaceId || !sessionId) return [];
    set({ activeChatSessionId: sessionId, messages: [], activeHighlights: [] });
    try {
      const data = await fetchSessionMessages(workspaceId, sessionId);
      const messages = (data.messages || []).map(msg => ({
        id: msg.id,
        role: msg.role,
        content: msg.content,
        timestamp: msg.timestamp,
        confidence: msg.confidence,
        citations: msg.citations,
        highlights: msg.highlights,
        flagged_claims: msg.flagged_claims,
        asset_tags: msg.asset_tags,
        intents: msg.intents,
        pid_image_url: msg.pid_image_url,
      }));
      set({ messages });
      return messages;
    } catch (e) {
      console.error("Failed to load chat session:", e);
      return [];
    }
  },

  startNewChat: () => {
    set({
      activeChatSessionId: null,
      messages: [],
      activeHighlights: [],
      activeDiagramUrl: '',
    });
  },

  setActiveChatSessionId: (id) => set({ activeChatSessionId: id }),

  deleteChatSession: async (sessionId) => {
    const { workspaceId, activeChatSessionId } = get();
    if (!workspaceId || !sessionId) return;
    try {
      await deleteChatSessionApi(workspaceId, sessionId);
      set((state) => ({
        chatSessions: state.chatSessions.filter((s) => s.id !== sessionId),
        // If we deleted the active session, clear the chat view
        ...(activeChatSessionId === sessionId && {
          activeChatSessionId: null,
          messages: [],
          activeHighlights: [],
        })
      }));
    } catch (e) {
      console.error("Failed to delete chat session:", e);
    }
  },

  // ── Chat ───────────────────────────────────────────────────
  messages: [],
  isQuerying: false,
  activeHighlights: [],
  activeDiagramUrl: '',

  addMessage: (role, content, metadata = {}) => {
    set((state) => ({
      messages: [
        ...state.messages,
        {
          id: Date.now() + Math.random(),
          role,
          content,
          timestamp: new Date().toISOString(),
          ...metadata,
        },
      ],
    }));
  },

  setIsQuerying: (val) => set({ isQuerying: val }),

  setActiveHighlights: (highlights) => set({ activeHighlights: highlights }),

  setActiveDiagramUrl: (url) => set({ activeDiagramUrl: url }),

  clearChat: () => set({ messages: [], activeHighlights: [], activeDiagramUrl: '' }),

  // ── P&ID Detection State (persisted across tab navigation) ──
  detectResult: null,
  detectLoadedWorkspace: '',
  detectLoading: false,

  setDetectResult: (wsId, result) =>
    set({
      detectResult: result,
      detectLoadedWorkspace: wsId,
    }),

  fetchLatestPID: async (wsId, { force = false } = {}) => {
    if (!wsId) return null;
    if (!force && get().detectLoadedWorkspace === wsId && get().detectResult !== null) {
      return get().detectResult;
    }
    set({ detectLoading: true });
    try {
      const data = await fetchLatestPIDApi(wsId);
      set({
        detectResult: data?.document_id ? data : null,
        detectLoadedWorkspace: wsId,
      });
      return data;
    } catch (e) {
      console.error('Failed to load latest P&ID detections:', e);
      return null;
    } finally {
      set({ detectLoading: false });
    }
  },

  // ── Sidebar ────────────────────────────────────────────────
  sidebarCollapsed: false,
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
}));

export default useAppStore;
