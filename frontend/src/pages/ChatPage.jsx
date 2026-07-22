/**
 * ChatPage — two-panel layout: chat on left, diagram viewer on right.
 *
 * The star of the demo. Sends queries to POST /query and renders
 * the full response with citations, highlights, and confidence.
 */
import { useRef, useEffect, useState } from 'react';
import { Sparkles } from 'lucide-react';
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
  const scrollRef = useRef(null);
  const [diagramSrc, setDiagramSrc] = useState('');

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
      const res = await postQuery(workspaceId, text);

      // Set highlights on the diagram
      if (res.highlights?.length) {
        setHighlights(res.highlights);
        if (res.highlights[0].image_url) {
          setDiagramSrc(res.highlights[0].image_url);
        }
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

  return (
    <div className="flex h-full">
      {/* Left: Chat Panel */}
      <div className="flex flex-col w-1/2 min-w-[400px] border-r border-border">
        {/* Header */}
        <div className="flex items-center gap-2 px-6 h-14 border-b border-border shrink-0">
          <Sparkles className="w-4 h-4 text-accent-cyan" />
          <h1 className="text-sm font-semibold text-text-primary">AI Assistant</h1>
          <span className="text-[10px] px-2 py-0.5 rounded-full bg-accent-green/15 text-accent-green font-medium">
            Online
          </span>
        </div>

        {/* Messages area */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto px-6 py-4 space-y-5">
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

      {/* Right: Diagram Viewer */}
      <div className="flex-1 p-4">
        <DiagramViewer imageSrc={diagramSrc} />
      </div>
    </div>
  );
}

/** Empty state with suggestion chips */
function EmptyState({ onSuggestionClick }) {
  return (
    <div className="flex flex-col items-center justify-center h-full text-center animate-fade-in">
      <div className="w-16 h-16 rounded-2xl bg-accent-blue/10 flex items-center justify-center mb-4">
        <Sparkles className="w-8 h-8 text-accent-blue" />
      </div>
      <h2 className="text-lg font-semibold gradient-text mb-2">Industry Brain</h2>
      <p className="text-sm text-text-secondary max-w-sm mb-6">
        Ask questions about your plant assets, maintenance procedures, safety regulations, or P&ID diagrams.
      </p>
      <div className="flex flex-col gap-2 w-full max-w-md">
        {DEMO_SUGGESTIONS.map((s) => (
          <button
            key={s}
            onClick={() => onSuggestionClick(s)}
            className="text-left px-4 py-3 rounded-xl border border-border bg-bg-card
                       text-sm text-text-secondary hover:text-text-primary hover:border-accent-blue/30
                       hover:bg-bg-hover transition-all duration-200"
          >
            {s}
          </button>
        ))}
      </div>
    </div>
  );
}
