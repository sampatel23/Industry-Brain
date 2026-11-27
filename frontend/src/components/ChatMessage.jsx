/**
 * ChatMessage — renders a single chat bubble (user or assistant).
 *
 * Assistant messages include: citations, confidence badge,
 * intent tags, asset tag pills, flagged claim warnings,
 * and inline P&ID image previews with highlighted bounding boxes.
 */
import { useState } from 'react';
import { User, Bot, AlertTriangle, ZoomIn, ZoomOut, Maximize2, Image as ImageIcon } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import ConfidenceBadge from './ConfidenceBadge';
import CitationChip from './CitationChip';
import useAppStore from '../store/useAppStore';

// Color map for different symbol classes
const CLASS_COLORS = {
  generic_isolation_valve: '#3b82f6',
  control_valve: '#f59e0b',
  motor_operated_valve: '#ef4444',
  field_instrument_bubble: '#8b5cf6',
  check_valve_alt: '#06b6d4',
  orifice_plate: '#10b981',
  equipment_tag_box: '#ec4899',
  default: '#3b82f6',
};

function getColor(symbolClass) {
  return CLASS_COLORS[symbolClass] || CLASS_COLORS.default;
}

/** Inline P&ID image preview with bounding box overlays */
function PIDImagePreview({ highlights }) {
  const [expanded, setExpanded] = useState(false);
  const [imgLoaded, setImgLoaded] = useState(false);
  
  // Group highlights by image_url
  const imageGroups = {};
  for (const h of highlights) {
    const url = h.image_url;
    if (!url) continue;
    if (!imageGroups[url]) imageGroups[url] = [];
    imageGroups[url].push(h);
  }

  const imageEntries = Object.entries(imageGroups);
  if (imageEntries.length === 0) return null;

  return (
    <div className="space-y-2">
      {imageEntries.map(([url, hlList]) => (
        <div
          key={url}
          className={`relative rounded-xl overflow-hidden border border-border bg-bg-primary transition-all duration-300 ${
            expanded ? 'max-h-[600px]' : 'max-h-[280px]'
          }`}
        >
          {/* Header bar */}
          <div className="absolute top-0 left-0 right-0 z-10 flex items-center justify-between px-3 py-1.5 bg-gradient-to-b from-black/60 to-transparent">
            <div className="flex items-center gap-1.5">
              <ImageIcon className="w-3.5 h-3.5 text-accent-cyan" />
              <span className="text-[10px] font-medium text-white/90 uppercase tracking-wider">
                P&amp;ID{hlList[0]?.page_number ? ` Page ${hlList[0].page_number}` : ''} — {hlList.length} asset{hlList.length !== 1 ? 's' : ''} highlighted
              </span>
            </div>
            <button
              onClick={() => setExpanded(!expanded)}
              className="w-6 h-6 rounded-md flex items-center justify-center text-white/80 hover:text-white hover:bg-white/10 transition-colors"
              title={expanded ? 'Collapse' : 'Expand'}
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Image with overlays */}
          <div className="relative inline-block w-full">
            <img
              src={url}
              alt="P&ID Diagram"
              className={`w-full object-contain transition-opacity duration-300 ${
                imgLoaded ? 'opacity-100' : 'opacity-0'
              }`}
              onLoad={() => setImgLoaded(true)}
              draggable={false}
            />
            {!imgLoaded && (
              <div className="absolute inset-0 flex items-center justify-center">
                <div className="w-6 h-6 border-2 border-accent-cyan border-t-transparent rounded-full animate-spin" />
              </div>
            )}

            {/* Bounding box overlays */}
            {imgLoaded && hlList.map((h, i) => {
              const color = getColor(h.symbol_class);
              return (
                <div
                  key={i}
                  className="animate-highlight"
                  style={{
                    position: 'absolute',
                    left: `${(h.bbox_x || 0) * 100}%`,
                    top: `${(h.bbox_y || 0) * 100}%`,
                    width: `${(h.bbox_width || 0) * 100}%`,
                    height: `${(h.bbox_height || 0) * 100}%`,
                    border: `2.5px solid ${color}`,
                    backgroundColor: `${color}25`,
                    borderRadius: '3px',
                    pointerEvents: 'none',
                    boxShadow: `0 0 8px ${color}55`,
                  }}
                >
                  {/* Asset tag label */}
                  <span
                    className="absolute -top-5 left-0 px-1.5 py-0.5 rounded text-[8px] font-mono font-bold whitespace-nowrap shadow-lg"
                    style={{ backgroundColor: color, color: '#fff' }}
                  >
                    {h.asset_tag}
                  </span>
                  {/* Pointer line from label to box */}
                  <span
                    className="absolute -top-1 left-2 w-px h-1"
                    style={{ backgroundColor: color }}
                  />
                </div>
              );
            })}
          </div>

          {/* Bottom asset list */}
          {hlList.length > 0 && (
            <div className="px-3 py-2 bg-bg-secondary/90 border-t border-border flex flex-wrap gap-1.5">
              {hlList.map((h, i) => (
                <span
                  key={i}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-mono font-medium border"
                  style={{
                    backgroundColor: `${getColor(h.symbol_class)}15`,
                    borderColor: `${getColor(h.symbol_class)}30`,
                    color: getColor(h.symbol_class),
                  }}
                >
                  <span
                    className="w-2 h-2 rounded-full"
                    style={{ backgroundColor: getColor(h.symbol_class) }}
                  />
                  {h.asset_tag}
                </span>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

export default function ChatMessage({ message }) {
  const isUser = message.role === 'user';
  const setHighlights = useAppStore((s) => s.setActiveHighlights);
  const setDiagramSrc = useAppStore((s) => s.setActiveDiagramUrl);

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

  // Check if this message has PID highlights with image URLs
  const pidHighlights = (message.highlights || []).filter(h => h.image_url);

  // Assistant message
  return (
    <div className="flex gap-3 animate-fade-in">
      <div className="w-8 h-8 rounded-full bg-accent-cyan/15 flex items-center justify-center shrink-0 mt-1">
        <Bot className="w-4 h-4 text-accent-cyan" />
      </div>
      <div className="flex-1 max-w-[85%] space-y-3">
        {/* Answer text */}
        <div className="px-4 py-3 rounded-2xl rounded-bl-sm bg-bg-card border border-border text-sm leading-relaxed text-text-primary prose-dark">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              table: ({ children }) => (
                <div className="overflow-x-auto my-3">
                  <table>{children}</table>
                </div>
              ),
            }}
          >
            {message.content}
          </ReactMarkdown>
        </div>

        {/* Inline P&ID image preview */}
        {pidHighlights.length > 0 && (
          <PIDImagePreview highlights={pidHighlights} />
        )}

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
                // Highlight this asset on the diagram (and switch page if needed)
                if (message.highlights) {
                  const match = message.highlights.filter((h) => h.asset_tag === tag);
                  if (match.length) {
                    setHighlights(match);
                    if (match[0].image_url) {
                      setDiagramSrc(match[0].image_url);
                    }
                  }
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
