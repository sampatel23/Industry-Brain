/**
 * DiagramViewer — renders a P&ID image with highlight overlays
 * at the bounding box coordinates returned by the RAG pipeline.
 *
 * Features:
 * - Full resolution rendering with zoom/pan
 * - Expand to fullscreen modal with bounding boxes
 * - Color-coded overlays by symbol class
 */
import { useRef, useEffect, useState } from 'react';
import { TransformWrapper, TransformComponent } from 'react-zoom-pan-pinch';
import { ZoomIn, ZoomOut, Maximize, Minimize2, Layers, X } from 'lucide-react';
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

/** Fullscreen modal for viewing the P&ID at native resolution */
function FullscreenModal({ imageSrc, highlights, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 bg-black/85 flex items-center justify-center animate-fade-in"
      onClick={onClose}
    >
      <div
        className="relative w-[95vw] h-[92vh] bg-bg-primary rounded-xl border border-border overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Close button */}
        <button
          onClick={onClose}
          className="absolute top-3 right-3 z-30 w-9 h-9 rounded-lg bg-bg-secondary/90 border border-border flex items-center justify-center text-text-secondary hover:text-white hover:bg-red-500/80 transition-all"
        >
          <X className="w-5 h-5" />
        </button>

        {/* Highlight count */}
        {highlights.length > 0 && (
          <div className="absolute top-3 left-3 z-30 px-3 py-1.5 rounded-lg bg-bg-secondary/90 border border-border text-xs text-accent-cyan font-medium">
            {highlights.length} component{highlights.length !== 1 ? 's' : ''} highlighted
          </div>
        )}

        <TransformWrapper initialScale={1} minScale={0.2} maxScale={8} centerOnInit>
          {({ zoomIn, zoomOut, resetTransform }) => (
            <>
              {/* Toolbar */}
              <div className="absolute bottom-4 left-1/2 -translate-x-1/2 z-30 flex gap-2 px-4 py-2 rounded-xl bg-bg-secondary/90 border border-border backdrop-blur-sm">
                <button
                  onClick={() => zoomIn()}
                  className="w-9 h-9 rounded-lg flex items-center justify-center text-text-secondary hover:text-white hover:bg-accent-blue/20 transition-colors"
                >
                  <ZoomIn className="w-4.5 h-4.5" />
                </button>
                <button
                  onClick={() => zoomOut()}
                  className="w-9 h-9 rounded-lg flex items-center justify-center text-text-secondary hover:text-white hover:bg-accent-blue/20 transition-colors"
                >
                  <ZoomOut className="w-4.5 h-4.5" />
                </button>
                <button
                  onClick={() => resetTransform()}
                  className="w-9 h-9 rounded-lg flex items-center justify-center text-text-secondary hover:text-white hover:bg-accent-blue/20 transition-colors"
                >
                  <Minimize2 className="w-4.5 h-4.5" />
                </button>
              </div>

              <TransformComponent
                wrapperStyle={{ width: '100%', height: '100%' }}
                contentStyle={{ width: '100%', height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center' }}
              >
                <div className="relative inline-block">
                  <img
                    src={imageSrc}
                    alt="P&ID Diagram — Full Resolution"
                    style={{ maxWidth: 'none', maxHeight: '88vh' }}
                    draggable={false}
                  />
                  {/* Bounding box overlays */}
                  {highlights.map((h, i) => {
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
                          border: `3px solid ${color}`,
                          backgroundColor: `${color}20`,
                          borderRadius: '4px',
                          pointerEvents: 'none',
                          boxShadow: `0 0 12px ${color}66, 0 0 4px ${color}44`,
                        }}
                      >
                        <span
                          className="absolute -top-6 left-0 px-2 py-0.5 rounded text-[10px] font-mono font-bold whitespace-nowrap shadow-lg"
                          style={{ backgroundColor: color, color: '#fff' }}
                        >
                          {h.asset_tag}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </TransformComponent>
            </>
          )}
        </TransformWrapper>
      </div>
    </div>
  );
}

export default function DiagramViewer({ imageSrc }) {
  const highlights = useAppStore((s) => s.activeHighlights);
  const containerRef = useRef(null);
  const [imgDims, setImgDims] = useState({ w: 0, h: 0 });
  const [showLegend, setShowLegend] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);

  // Get unique classes for legend
  const uniqueClasses = [...new Set(highlights.map((h) => h.symbol_class || h.asset_tag))];

  if (!imageSrc) {
    return (
      <div className="flex items-center justify-center h-full bg-bg-secondary rounded-xl border border-border">
        <div className="text-center text-text-muted p-8">
          <Layers className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p className="text-sm">No P&ID diagram loaded</p>
          <p className="text-xs mt-1">Upload a diagram in the Detect page</p>
        </div>
      </div>
    );
  }

  return (
    <>
      {/* Fullscreen modal */}
      {fullscreen && (
        <FullscreenModal
          imageSrc={imageSrc}
          highlights={highlights}
          onClose={() => setFullscreen(false)}
        />
      )}

      <div className="relative h-full bg-bg-secondary rounded-xl border border-border overflow-hidden" ref={containerRef}>
        <TransformWrapper
          initialScale={1}
          minScale={0.3}
          maxScale={5}
          centerOnInit
        >
          {({ zoomIn, zoomOut, resetTransform }) => (
            <>
              {/* Toolbar */}
              <div className="absolute top-3 right-3 z-20 flex gap-1.5">
                <button
                  onClick={() => zoomIn()}
                  className="w-8 h-8 rounded-lg glass flex items-center justify-center
                             text-text-secondary hover:text-text-primary transition-colors"
                  aria-label="Zoom in"
                >
                  <ZoomIn className="w-4 h-4" />
                </button>
                <button
                  onClick={() => zoomOut()}
                  className="w-8 h-8 rounded-lg glass flex items-center justify-center
                             text-text-secondary hover:text-text-primary transition-colors"
                  aria-label="Zoom out"
                >
                  <ZoomOut className="w-4 h-4" />
                </button>
                <button
                  onClick={() => resetTransform()}
                  className="w-8 h-8 rounded-lg glass flex items-center justify-center
                             text-text-secondary hover:text-text-primary transition-colors"
                  aria-label="Reset zoom"
                >
                  <Minimize2 className="w-4 h-4" />
                </button>
                <button
                  onClick={() => setFullscreen(true)}
                  className="w-8 h-8 rounded-lg glass flex items-center justify-center
                             text-accent-cyan hover:text-white hover:bg-accent-cyan/20 transition-colors"
                  aria-label="Expand fullscreen"
                  title="View full resolution with highlights"
                >
                  <Maximize className="w-4 h-4" />
                </button>
                {highlights.length > 0 && (
                  <button
                    onClick={() => setShowLegend(!showLegend)}
                    className={`w-8 h-8 rounded-lg glass flex items-center justify-center transition-colors
                      ${showLegend ? 'text-accent-blue' : 'text-text-secondary hover:text-text-primary'}`}
                    aria-label="Toggle legend"
                  >
                    <Layers className="w-4 h-4" />
                  </button>
                )}
              </div>

              {/* Legend */}
              {showLegend && uniqueClasses.length > 0 && (
                <div className="absolute top-14 right-3 z-20 p-3 rounded-lg glass animate-fade-in min-w-[160px]">
                  <p className="text-[10px] uppercase tracking-wider text-text-muted mb-2">Legend</p>
                  {uniqueClasses.map((cls) => (
                    <div key={cls} className="flex items-center gap-2 py-0.5">
                      <span
                        className="w-3 h-3 rounded-sm shrink-0"
                        style={{ backgroundColor: getColor(cls) }}
                      />
                      <span className="text-[11px] text-text-secondary">{cls.replace(/_/g, ' ')}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* Image + Overlays */}
              <TransformComponent wrapperClass="!w-full !h-full" contentClass="!w-full !h-full">
                <div className="relative inline-block">
                  <img
                    src={imageSrc}
                    alt="P&ID Diagram"
                    className="max-w-none"
                    style={{ imageRendering: 'auto' }}
                    onLoad={(e) => setImgDims({ w: e.target.naturalWidth, h: e.target.naturalHeight })}
                    draggable={false}
                  />

                  {/* Highlight overlays */}
                  {highlights.map((h, i) => {
                    const color = getColor(h.symbol_class);
                    const imgW = h.image_width || imgDims.w;
                    const imgH = h.image_height || imgDims.h;
                    if (!imgW || !imgH) return null;

                    const style = {
                      position: 'absolute',
                      left: `${h.bbox_x * 100}%`,
                      top: `${h.bbox_y * 100}%`,
                      width: `${h.bbox_width * 100}%`,
                      height: `${h.bbox_height * 100}%`,
                      border: `2.5px solid ${color}`,
                      backgroundColor: `${color}22`,
                      borderRadius: '4px',
                      pointerEvents: 'none',
                      boxShadow: `0 0 10px ${color}55`,
                    };

                    return (
                      <div key={i} style={style} className="animate-highlight">
                        <span
                          className="absolute -top-5 left-0 px-1.5 py-0.5 rounded text-[9px]
                                     font-mono font-bold whitespace-nowrap"
                          style={{ backgroundColor: color, color: '#fff' }}
                        >
                          {h.asset_tag}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </TransformComponent>
            </>
          )}
        </TransformWrapper>

        {/* Highlight count badge */}
        {highlights.length > 0 && (
          <div className="absolute bottom-3 left-3 z-20 px-3 py-1.5 rounded-lg glass text-xs text-text-secondary animate-fade-in">
            {highlights.length} component{highlights.length !== 1 ? 's' : ''} highlighted
          </div>
        )}
      </div>
    </>
  );
}
