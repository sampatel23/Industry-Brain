/**
 * ChatPage — three-panel layout: chat history on left, chat in center, diagram viewer on right.
 *
 * The star of the demo. Sends queries to POST /query and renders
 * the full response with citations, highlights, and confidence.
 * Chat history persists per workspace with session management like ChatGPT.
 */
import { useRef, useEffect, useState } from 'react';
import {
  Sparkles, MessageSquare, Plus, Clock, Trash2, ChevronLeft,
  ChevronRight, Search, X
} from 'lucide-react';
import ChatMessage from '../components/ChatMessage';
import ChatInput from '../components/ChatInput';
import DiagramViewer from '../components/DiagramViewer';
import useAppStore from '../store/useAppStore';
import { postQuery } from '../api/client';

const DEMO_SUGGESTIONS = [
  'Why is PMP-101 shaking, and can I legally dismantle it right now?',
  'What is the maintenance history for PMP-101?',
  'Show me the SOP for centrifugal pump maintenance',
  'What does the Factories Act say about pump isolation?',
];

export default function ChatPage() {
  const messages = useAppStore((s) => s.messages);
  const isQuerying = useAppStore((s) => s.isQuerying);
  const addMessage = useAppStore((s) => s.addMessage);
  const setIsQuerying = useAppStore((s) => s.setIsQuerying);
  const setHighlights = useAppStore((s) => s.setActiveHighlights);
  const workspaceId = useAppStore((s) => s.workspaceId);
  const chatSessions = useAppStore((s) => s.chatSessions);
  const activeChatSessionId = useAppStore((s) => s.activeChatSessionId);
  const setActiveChatSessionId = useAppStore((s) => s.setActiveChatSessionId);
  const fetchChatSessions = useAppStore((s) => s.fetchChatSessions);
  const loadChatSession = useAppStore((s) => s.loadChatSession);
  const startNewChat = useAppStore((s) => s.startNewChat);
  const deleteChatSession = useAppStore((s) => s.deleteChatSession);

  const scrollRef = useRef(null);
  const diagramSrc = useAppStore((s) => s.activeDiagramUrl);
  const setDiagramSrc = useAppStore((s) => s.setActiveDiagramUrl);
  const [historyCollapsed, setHistoryCollapsed] = useState(false);
  const [searchHistory, setSearchHistory] = useState('');

  // Fetch chat sessions on mount and workspace change
  useEffect(() => {
    if (workspaceId) {
      fetchChatSessions();
    }
  }, [workspaceId, fetchChatSessions]);

  // Auto-scroll on new messages
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  const handleSend = async (text) => {
    if (!workspaceId) {
      addMessage('assistant', 'Please set up a workspace first in Settings.', {});
      return;
    }

    addMessage('user', text);
    setIsQuerying(true);

    try {
      const res = await postQuery(workspaceId, text, activeChatSessionId);

      // Update session ID if auto-created
      if (res.session_id && !activeChatSessionId) {
        setActiveChatSessionId(res.session_id);
        // Refresh sessions list to show the new session
        fetchChatSessions();
      }

      // Set highlights on the diagram
      if (res.highlights?.length) {
        setHighlights(res.highlights);
        if (res.highlights[0].image_url) {
          setDiagramSrc(res.highlights[0].image_url);
        }
      } else if (res.pid_image_url) {
        // Fallback: show the workspace's P&ID even without specific highlights
        setHighlights([]);
        setDiagramSrc(res.pid_image_url);
      }

      addMessage('assistant', res.answer, {
        citations: res.citations,
        highlights: res.highlights,
        flagged_claims: res.flagged_claims,
        confidence: res.confidence,
        asset_tags: res.asset_tags,
        intents: res.intents,
      });
    } catch (err) {
      addMessage('assistant', `Error: ${err.message}. Make sure the backend is running.`);
    } finally {
      setIsQuerying(false);
    }
  };

  const handleNewChat = () => {
    startNewChat();
    setDiagramSrc('');
  };

  const handleSelectSession = async (sessionId) => {
    if (sessionId === activeChatSessionId) return;
    const loadedMessages = await loadChatSession(sessionId);
    
    // Find the latest image in the session history to display
    let latestImage = '';
    let latestHighlights = [];
    
    for (let i = loadedMessages.length - 1; i >= 0; i--) {
      const msg = loadedMessages[i];
      if (msg.highlights?.length && msg.highlights[0].image_url) {
        latestImage = msg.highlights[0].image_url;
        latestHighlights = msg.highlights;
        break;
      } else if (msg.pid_image_url) {
        latestImage = msg.pid_image_url;
        latestHighlights = [];
        break;
      }
    }
    
    setDiagramSrc(latestImage);
    setHighlights(latestHighlights);
  };

  // Filter sessions by search
  const filteredSessions = searchHistory.trim()
    ? chatSessions.filter(s =>
        s.title?.toLowerCase().includes(searchHistory.toLowerCase())
      )
    : chatSessions;

  // Group sessions by date
  const groupedSessions = groupSessionsByDate(filteredSessions);

  return (
    <div className="flex h-full">
      {/* ── Left: Chat History Panel ── */}
      <div
        className={`flex flex-col border-r border-border bg-bg-secondary transition-all duration-300 ease-in-out shrink-0 ${
          historyCollapsed ? 'w-0 overflow-hidden' : 'w-[260px]'
        }`}
      >
        {/* History Header */}
        <div className="flex items-center justify-between px-3 py-3 border-b border-border shrink-0">
          <h2 className="text-xs font-semibold text-text-primary flex items-center gap-1.5 uppercase tracking-wider">
            <Clock className="w-3.5 h-3.5 text-accent-cyan" />
            History
          </h2>
          <div className="flex items-center gap-1">
            <button
              onClick={handleNewChat}
              className="w-7 h-7 rounded-lg flex items-center justify-center text-text-secondary hover:text-accent-cyan hover:bg-accent-cyan/10 transition-all"
              title="New Chat"
            >
              <Plus className="w-4 h-4" />
            </button>
            <button
              onClick={() => setHistoryCollapsed(true)}
              className="w-7 h-7 rounded-lg flex items-center justify-center text-text-muted hover:text-text-primary hover:bg-bg-hover transition-all"
              title="Collapse"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Search */}
        <div className="px-3 py-2 border-b border-border">
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-bg-primary border border-border">
            <Search className="w-3.5 h-3.5 text-text-muted shrink-0" />
            <input
              type="text"
              value={searchHistory}
              onChange={(e) => setSearchHistory(e.target.value)}
              placeholder="Search chats..."
              className="flex-1 bg-transparent text-xs text-text-primary placeholder:text-text-muted focus:outline-none min-w-0"
            />
            {searchHistory && (
              <button onClick={() => setSearchHistory('')} className="text-text-muted hover:text-text-primary">
                <X className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>

        {/* Sessions List */}
        <div className="flex-1 overflow-y-auto scrollbar-custom">
          {filteredSessions.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full px-4 text-center">
              <MessageSquare className="w-8 h-8 text-text-muted opacity-30 mb-2" />
              <p className="text-xs text-text-muted">
                {chatSessions.length === 0 ? 'No conversations yet' : 'No matching chats'}
              </p>
              <p className="text-[10px] text-text-muted mt-1">
                Start a new chat to begin
              </p>
            </div>
          ) : (
            Object.entries(groupedSessions).map(([group, sessions]) => (
              <div key={group}>
                <div className="px-3 py-1.5 mt-2">
                  <p className="text-[10px] font-semibold text-text-muted uppercase tracking-wider">
                    {group}
                  </p>
                </div>
                {sessions.map((session) => (
                  <div key={session.id} className="relative group/session">
                    <button
                      onClick={() => handleSelectSession(session.id)}
                      className={`flex items-center gap-2.5 w-full px-3 py-2.5 text-left transition-all duration-200 ${
                        activeChatSessionId === session.id
                          ? 'bg-accent-blue/10 border-l-2 border-l-accent-blue'
                          : 'hover:bg-bg-hover border-l-2 border-l-transparent'
                      }`}
                    >
                      <MessageSquare className={`w-3.5 h-3.5 shrink-0 ${
                        activeChatSessionId === session.id
                          ? 'text-accent-blue'
                          : 'text-text-muted group-hover/session:text-text-secondary'
                      }`} />
                      <div className="flex-1 min-w-0 pr-6">
                        <p className={`text-xs truncate ${
                          activeChatSessionId === session.id
                            ? 'text-accent-blue font-medium'
                            : 'text-text-secondary group-hover/session:text-text-primary'
                        }`}>
                          {session.title || 'Untitled conversation'}
                        </p>
                        <p className="text-[10px] text-text-muted mt-0.5">
                          {formatRelativeTime(session.created_at)}
                        </p>
                      </div>
                    </button>
                    {/* Delete button (shows on hover) */}
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        deleteChatSession(session.id);
                      }}
                      className="absolute right-2 top-1/2 -translate-y-1/2 w-6 h-6 rounded-md flex items-center justify-center opacity-0 group-hover/session:opacity-100 text-text-muted hover:text-red-400 hover:bg-red-400/10 transition-all"
                      title="Delete chat"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Collapse toggle (shown when collapsed) */}
      {historyCollapsed && (
        <button
          onClick={() => setHistoryCollapsed(false)}
          className="absolute left-[68px] top-1/2 -translate-y-1/2 z-30 w-6 h-12 rounded-r-lg bg-bg-secondary border border-l-0 border-border flex items-center justify-center text-text-muted hover:text-text-primary hover:bg-bg-hover transition-all"
          title="Show history"
        >
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      )}

      {/* ── Center: Chat Panel ── */}
      <div className="flex flex-col flex-1 min-w-[360px] border-r border-border">
        {/* Header */}
        <div className="flex items-center gap-2 px-6 h-14 border-b border-border shrink-0">
          {historyCollapsed && (
            <button
              onClick={() => setHistoryCollapsed(false)}
              className="w-8 h-8 rounded-lg flex items-center justify-center text-text-muted hover:text-text-primary hover:bg-bg-hover transition-all mr-1"
              title="Show history"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          )}
          <Sparkles className="w-5 h-5 text-accent-cyan" />
          <h1 className="text-base font-semibold text-text-primary">AI Assistant</h1>
          <span className="flex items-center gap-1.5 text-xs px-2 py-0.5 rounded-full bg-accent-green/15 text-accent-green font-medium">
            <span className="w-1.5 h-1.5 rounded-full bg-accent-green status-pulse" />
            Online
          </span>
          <div className="flex-1" />
          <button
            onClick={handleNewChat}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs text-text-secondary hover:text-accent-cyan hover:bg-accent-cyan/10 transition-all font-medium"
          >
            <Plus className="w-3.5 h-3.5" />
            New Chat
          </button>
        </div>

        {/* Messages area */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto px-6 py-6 space-y-6">
          {messages.length === 0 ? (
            <EmptyState onSuggestionClick={handleSend} />
          ) : (
            messages.map((msg) => <ChatMessage key={msg.id} message={msg} />)
          )}

          {/* Typing indicator */}
          {isQuerying && (
            <div className="flex gap-3 animate-fade-in">
              <div className="w-8 h-8 rounded-full bg-accent-cyan/15 flex items-center justify-center shrink-0 animate-pulse-glow">
                <Sparkles className="w-4 h-4 text-accent-cyan" />
              </div>
              <div className="px-4 py-3 rounded-2xl rounded-bl-sm bg-bg-card border border-border">
                <div className="flex gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-text-muted typing-dot" />
                  <span className="w-2 h-2 rounded-full bg-text-muted typing-dot" />
                  <span className="w-2 h-2 rounded-full bg-text-muted typing-dot" />
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Input */}
        <ChatInput onSend={handleSend} disabled={isQuerying} />
      </div>

      {/* ── Right: Diagram Viewer ── */}
      <div className="flex-1 p-4 min-w-[300px]">
        <DiagramViewer imageSrc={diagramSrc} />
      </div>
    </div>
  );
}

/** Empty state with suggestion chips */
function EmptyState({ onSuggestionClick }) {
  return (
    <div className="flex flex-col items-center justify-center h-full text-center animate-fade-in mesh-gradient">
      <div className="w-20 h-20 rounded-2xl bg-accent-blue/10 flex items-center justify-center mb-5">
        <Sparkles className="w-10 h-10 text-accent-blue" />
      </div>
      <h2 className="text-xl font-semibold gradient-text mb-2">Industry Brain</h2>
      <p className="text-base text-text-secondary max-w-sm mb-8">
        Ask questions about your plant assets, maintenance procedures, safety regulations, or P&ID diagrams.
      </p>
      <div className="flex flex-col gap-3 w-full max-w-lg">
        {DEMO_SUGGESTIONS.map((s) => (
          <button
            key={s}
            onClick={() => onSuggestionClick(s)}
            className="text-left px-5 py-4 rounded-xl border border-border bg-bg-card
                       text-base text-text-secondary hover:text-text-primary hover:border-accent-blue/30
                       hover:bg-bg-hover transition-all duration-200"
          >
            {s}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Group sessions by relative date labels */
function groupSessionsByDate(sessions) {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const yesterday = new Date(today);
  yesterday.setDate(yesterday.getDate() - 1);
  const weekAgo = new Date(today);
  weekAgo.setDate(weekAgo.getDate() - 7);

  const groups = {};

  for (const session of sessions) {
    const date = new Date(session.created_at);
    let group;
    if (date >= today) {
      group = 'Today';
    } else if (date >= yesterday) {
      group = 'Yesterday';
    } else if (date >= weekAgo) {
      group = 'This Week';
    } else {
      group = 'Older';
    }
    if (!groups[group]) groups[group] = [];
    groups[group].push(session);
  }

  return groups;
}

/** Format relative time string */
function formatRelativeTime(dateStr) {
  if (!dateStr) return '';
  const date = new Date(dateStr);
  const now = new Date();
  const diff = now - date;
  const minutes = Math.floor(diff / 60000);
  const hours = Math.floor(diff / 3600000);
  const days = Math.floor(diff / 86400000);

  if (minutes < 1) return 'Just now';
  if (minutes < 60) return `${minutes}m ago`;
  if (hours < 24) return `${hours}h ago`;
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}
