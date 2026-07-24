/**
 * Global app state — Zustand store.
 *
 * Manages workspace context, chat messages, chat sessions, and UI state.
 */

import { create } from 'zustand';
import { listChatSessions, fetchSessionMessages, deleteChatSession as deleteChatSessionApi } from '../api/client';

const useAppStore = create((set, get) => ({
  // ── Workspace ──────────────────────────────────────────────
  workspaceId: localStorage.getItem('workspaceId') || '',
  workspaceName: localStorage.getItem('workspaceName') || '',

  workspaces: [],
  
  fetchWorkspaces: async () => {
    try {
      const res = await fetch('http://localhost:8000/workspace');
      if (res.ok) {
        const data = await res.json();
        set({ workspaces: data.workspaces || [] });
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
      chatSessions: [],
      activeChatSessionId: null,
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

  clearChat: () => set({ messages: [], activeHighlights: [] }),

  // ── Sidebar ────────────────────────────────────────────────
  sidebarCollapsed: false,
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
}));

export default useAppStore;
