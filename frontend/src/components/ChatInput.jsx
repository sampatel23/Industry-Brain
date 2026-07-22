/**
 * ChatInput — message input bar with send button.
 */
import { useState, useRef } from 'react';
import { Send } from 'lucide-react';

export default function ChatInput({ onSend, disabled }) {
  const [text, setText] = useState('');
  const inputRef = useRef(null);

  const handleSend = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setText('');
    inputRef.current?.focus();
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="flex items-center gap-3 p-4 border-t border-border bg-bg-secondary/50">
      <input
        ref={inputRef}
        type="text"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Ask about your plant assets, procedures, or regulations..."
        disabled={disabled}
        className="flex-1 px-4 py-3 rounded-xl bg-bg-input border border-border
                   text-sm text-text-primary placeholder:text-text-muted
                   focus:outline-none focus:border-accent-blue focus:ring-1 focus:ring-accent-blue/30
                   transition-all duration-200 disabled:opacity-50"
      />
      <button
        onClick={handleSend}
        disabled={disabled || !text.trim()}
        className="w-10 h-10 rounded-xl bg-accent-blue flex items-center justify-center
                   hover:bg-accent-blue-hover transition-colors disabled:opacity-30 disabled:cursor-not-allowed
                   shadow-[0_0_12px_rgba(59,130,246,0.3)] hover:shadow-[0_0_20px_rgba(59,130,246,0.5)]"
        aria-label="Send message"
      >
        <Send className="w-4 h-4 text-white" />
      </button>
    </div>
  );
}
