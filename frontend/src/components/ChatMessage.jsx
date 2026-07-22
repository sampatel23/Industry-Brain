/**
 * ChatMessage — renders a single chat bubble (user or assistant).
 *
 * Assistant messages include: citations, confidence badge,
 * intent tags, asset tag pills, and flagged claim warnings.
 */
import { User, Bot, AlertTriangle } from 'lucide-react';
import ConfidenceBadge from './ConfidenceBadge';
import CitationChip from './CitationChip';
import useAppStore from '../store/useAppStore';

export default function ChatMessage({ message }) {
  const isUser = message.role === 'user';
  const setHighlights = useAppStore((s) => s.setActiveHighlights);

  if (isUser) {
    return (
      <div className="flex gap-3 justify-end animate-fade-in">
        <div className="max-w-[70%] px-4 py-3 rounded-2xl rounded-br-sm
                        bg-accent-blue text-white text-sm leading-relaxed">
          {message.content}
        </div>
        <div className="w-8 h-8 rounded-full bg-accent-blue/20 flex items-center justify-center shrink-0">
          <User className="w-4 h-4 text-accent-blue" />
        </div>
      </div>
    );
  }

  // Assistant message
  return (
    <div className="flex gap-3 animate-fade-in">
      <div className="w-8 h-8 rounded-full bg-accent-cyan/15 flex items-center justify-center shrink-0 mt-1">
        <Bot className="w-4 h-4 text-accent-cyan" />
      </div>
      <div className="flex-1 max-w-[85%] space-y-3">
        {/* Answer text */}
        <div className="px-4 py-3 rounded-2xl rounded-bl-sm bg-bg-card border border-border text-sm leading-relaxed text-text-primary">
          {message.content}
        </div>

        {/* Metadata row */}
        <div className="flex flex-wrap items-center gap-2 px-1">
          {/* Confidence */}
          {message.confidence != null && (
            <ConfidenceBadge score={message.confidence} />
          )}

          {/* Intents */}
          {message.intents?.map((intent) => (
            <span
              key={intent}
              className="px-2 py-0.5 rounded-full text-[10px] font-medium uppercase tracking-wider
                         bg-accent-purple/15 text-accent-purple"
            >
              {intent.replace(/_/g, ' ')}
            </span>
          ))}

          {/* Asset tags */}
          {message.asset_tags?.map((tag) => (
            <button
              key={tag}
              onClick={() => {
                // Highlight this asset on the diagram
                if (message.highlights) {
                  const match = message.highlights.filter((h) => h.asset_tag === tag);
                  if (match.length) setHighlights(match);
                }
              }}
              className="px-2 py-0.5 rounded-md text-[11px] font-mono font-medium
                         bg-accent-amber/15 text-accent-amber border border-accent-amber/20
                         hover:bg-accent-amber/25 transition-colors cursor-pointer"
            >
              {tag}
            </button>
          ))}
        </div>

        {/* Citations */}
        {message.citations?.length > 0 && (
          <div className="flex flex-wrap gap-1.5 px-1">
            {message.citations.map((c, i) => (
              <CitationChip
                key={i}
                sourceFile={c.source_file}
                pageNumber={c.page_number}
              />
            ))}
          </div>
        )}

        {/* Flagged claims */}
        {message.flagged_claims?.length > 0 && (
          <div className="px-3 py-2 rounded-lg bg-accent-amber/10 border border-accent-amber/20">
            <div className="flex items-center gap-1.5 text-accent-amber text-xs font-medium mb-1">
              <AlertTriangle className="w-3.5 h-3.5" />
              Unverified Claims
            </div>
            {message.flagged_claims.map((f, i) => (
              <p key={i} className="text-[11px] text-text-secondary leading-relaxed">
                &ldquo;{f.claim}&rdquo; — <span className="text-text-muted">{f.reason}</span>
              </p>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
