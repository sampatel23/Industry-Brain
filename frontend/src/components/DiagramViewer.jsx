/**
 * DiagramViewer — renders a P&ID image with highlight overlays
 * at the bounding box coordinates returned by the RAG pipeline.
 *
 * Uses react-zoom-pan-pinch for zoom/pan controls.
 */
import { useRef, useEffect, useState } from 'react';
import { TransformWrapper, TransformComponent } from 'react-zoom-pan-pinch';
import { ZoomIn, ZoomOut, Maximize, Layers } from 'lucide-react';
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

export default function DiagramViewer({ imageSrc }) {
  const highlights = useAppStore((s) => s.activeHighlights);
  const containerRef = useRef(null);
  const [imgDims, setImgDims] = useState({ w: 0, h: 0 });
  const [showLegend, setShowLegend] = useState(false);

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
                    border: `2px solid ${color}`,
                    backgroundColor: `${color}22`,
                    borderRadius: '4px',
                    pointerEvents: 'none',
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
  );
}
