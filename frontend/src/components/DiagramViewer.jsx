/**
 * DiagramViewer — renders a P&ID image with highlight overlays
 * at the bounding box coordinates returned by the RAG pipeline.
 *
 * Features:
 * - Auto-pans and zooms directly onto highlighted components
 * - Fit-to-panel reset and clickable highlight chips for multi-asset focus
 * - Expand to fullscreen modal with bounding boxes and focus controls
 * - Color-coded overlays by symbol class
 */
import { useRef, useEffect, useState, useCallback } from 'react';
import { TransformWrapper, TransformComponent } from 'react-zoom-pan-pinch';
import { ZoomIn, ZoomOut, Maximize, Minimize2, Layers, Crosshair, X } from 'lucide-react';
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

/** Compute TransformWrapper coordinates to focus on a normalized highlight bbox. */
function computeFocusTransform(highlight, imgW, imgH, wrapW, wrapH) {
  if (!highlight || !imgW || !imgH || !wrapW || !wrapH) return null;

  const fitScale = Math.min(wrapW / imgW, wrapH / imgH) * 0.96;
  const boxW = Math.max((highlight.bbox_width || 0.02) * imgW, 24);
  const boxH = Math.max((highlight.bbox_height || 0.02) * imgH, 24);
  const cx = ((highlight.bbox_x || 0) + (highlight.bbox_width || 0) / 2) * imgW;
  const cy = ((highlight.bbox_y || 0) + (highlight.bbox_height || 0) / 2) * imgH;

  // Target ~22% of the viewport so the symbol + tag + surrounding piping are crisp
  const idealScale = Math.min((wrapW * 0.22) / boxW, (wrapH * 0.22) / boxH);
  const scale = Math.max(Math.max(0.08, fitScale), Math.min(idealScale, 2.5));

  const posX = wrapW / 2 - cx * scale;
  const posY = wrapH / 2 - cy * scale;
  return { posX, posY, scale };
}

/** Fullscreen modal for viewing the P&ID at native resolution */
function FullscreenModal({ imageSrc, highlights, onClose }) {
  const modalContainerRef = useRef(null);
  const modalTransformRef = useRef(null);
  const [renderedDims, setRenderedDims] = useState({ w: 0, h: 0 });

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const focusModalHighlight = useCallback((h, animMs = 350) => {
    const api = modalTransformRef.current;
    const el = modalContainerRef.current;
    if (!api || !el || !renderedDims.w || !renderedDims.h || !h) return;

    const wrapW = el.clientWidth;
    const wrapH = el.clientHeight;
    const cx = ((h.bbox_x || 0) + (h.bbox_width || 0) / 2) * renderedDims.w;
    const cy = ((h.bbox_y || 0) + (h.bbox_height || 0) / 2) * renderedDims.h;
    const boxW = Math.max((h.bbox_width || 0.02) * renderedDims.w, 16);
    const boxH = Math.max((h.bbox_height || 0.02) * renderedDims.h, 16);
    const scale = Math.max(1.2, Math.min((wrapW * 0.24) / boxW, (wrapH * 0.24) / boxH, 5));
    const posX = wrapW / 2 - cx * scale;
    const posY = wrapH / 2 - cy * scale;
    api.setTransform(posX, posY, scale, animMs, 'easeOut');
  }, [renderedDims]);

  useEffect(() => {
    if (highlights.length > 0 && renderedDims.w > 0 && modalTransformRef.current) {
      const id = requestAnimationFrame(() => focusModalHighlight(highlights[0], 300));
      return () => cancelAnimationFrame(id);
    }
  }, [highlights, renderedDims, focusModalHighlight]);

  return (
    <div
      className="fixed inset-0 z-50 bg-black/85 flex items-center justify-center animate-fade-in"
      onClick={onClose}
    >
      <div
        ref={modalContainerRef}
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

        {/* Highlight chips */}
        {highlights.length > 0 && (
          <div className="absolute top-3 left-3 z-30 flex flex-wrap items-center gap-1.5 max-w-[75%]">
            <div className="px-3 py-1.5 rounded-lg bg-bg-secondary/90 border border-border text-xs text-accent-cyan font-medium">
              {highlights.length} component{highlights.length !== 1 ? 's' : ''} highlighted
            </div>
            {highlights.map((h, i) => (
              <button
                key={`${h.asset_tag}-${i}`}
                onClick={() => focusModalHighlight(h)}
                className="px-2.5 py-1 rounded-lg bg-bg-secondary/90 border border-border text-[11px] font-mono text-accent-amber hover:border-accent-cyan/50 transition-colors"
                title={`Jump to ${h.asset_tag}`}
              >
                {h.asset_tag}
              </button>
            ))}
          </div>
        )}

        <TransformWrapper
          ref={modalTransformRef}
          initialScale={1}
          minScale={0.2}
          maxScale={8}
          limitToBounds={false}
          centerOnInit
        >
          {({ zoomIn, zoomOut, resetTransform }) => (
            <>
              {/* Toolbar */}
              <div className="absolute bottom-4 left-1/2 -translate-x-1/2 z-30 flex gap-2 px-4 py-2 rounded-xl bg-bg-secondary/90 border border-border backdrop-blur-sm">
                <button
                  onClick={() => zoomIn()}
                  className="w-9 h-9 rounded-lg flex items-center justify-center text-text-secondary hover:text-white hover:bg-accent-blue/20 transition-colors"
                  title="Zoom in"
                >
                  <ZoomIn className="w-4.5 h-4.5" />
                </button>
                <button
                  onClick={() => zoomOut()}
                  className="w-9 h-9 rounded-lg flex items-center justify-center text-text-secondary hover:text-white hover:bg-accent-blue/20 transition-colors"
                  title="Zoom out"
                >
                  <ZoomOut className="w-4.5 h-4.5" />
                </button>
                {highlights.length > 0 && (
                  <button
                    onClick={() => focusModalHighlight(highlights[0])}
                    className="w-9 h-9 rounded-lg flex items-center justify-center text-accent-cyan hover:text-white hover:bg-accent-cyan/20 transition-colors"
                    title="Focus on highlighted component"
                  >
                    <Crosshair className="w-4.5 h-4.5" />
                  </button>
                )}
                <button
                  onClick={() => resetTransform()}
                  className="w-9 h-9 rounded-lg flex items-center justify-center text-text-secondary hover:text-white hover:bg-accent-blue/20 transition-colors"
                  title="Fit full drawing"
                >
                  <Minimize2 className="w-4.5 h-4.5" />
                </button>
              </div>

              <TransformComponent
                wrapperStyle={{ width: '100%', height: '100%' }}
                contentStyle={{ width: 'fit-content', height: 'fit-content' }}
              >
                <div className="relative inline-block">
                  <img
                    src={imageSrc}
                    alt="P&ID Diagram — Full Resolution"
                    style={{ maxWidth: 'none', maxHeight: '88vh', display: 'block' }}
                    onLoad={(e) => setRenderedDims({ w: e.target.clientWidth, h: e.target.clientHeight })}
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
  const setDiagramSrc = useAppStore((s) => s.setActiveDiagramUrl);
  const containerRef = useRef(null);
  const transformRef = useRef(null);
  const [imgDims, setImgDims] = useState({ w: 0, h: 0 });
  const [focusedIndex, setFocusedIndex] = useState(0);
  const [showLegend, setShowLegend] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);

  // Collect distinct pages/drawings present in active highlights
  const pages = [];
  const seenPages = new Set();
  for (const h of highlights) {
    const url = h.image_url || imageSrc;
    const key = `${url}::${h.page_number || 1}`;
    if (url && !seenPages.has(key)) {
      seenPages.add(key);
      pages.push({ url, pageNumber: h.page_number || 1 });
    }
  }

  // Only show highlights belonging to the currently displayed page image
  const visibleHighlights = highlights.filter(
    (h) => !h.image_url || !imageSrc || h.image_url === imageSrc
  );

  // Reset image dimensions when imageSrc changes so onLoad triggers a fresh focus
  useEffect(() => {
    setImgDims({ w: 0, h: 0 });
    setFocusedIndex(0);
  }, [imageSrc]);

  const fitFullDiagram = useCallback((animMs = 300) => {
    const api = transformRef.current;
    const el = containerRef.current;
    if (!api || !el || !imgDims.w || !imgDims.h) return;

    const wrapW = el.clientWidth;
    const wrapH = el.clientHeight;
    const fitScale = Math.max(0.05, Math.min(wrapW / imgDims.w, wrapH / imgDims.h) * 0.96);
    const posX = (wrapW - imgDims.w * fitScale) / 2;
    const posY = (wrapH - imgDims.h * fitScale) / 2;
    api.setTransform(posX, posY, fitScale, animMs, 'easeOut');
  }, [imgDims]);

  const focusOnHighlight = useCallback((index = 0, animMs = 350) => {
    const api = transformRef.current;
    const el = containerRef.current;
    const target = visibleHighlights[index];
    if (!api || !el || !imgDims.w || !imgDims.h || !target) return;

    const tf = computeFocusTransform(
      target,
      imgDims.w,
      imgDims.h,
      el.clientWidth,
      el.clientHeight,
    );
    if (!tf) return;
    setFocusedIndex(index);
    api.setTransform(tf.posX, tf.posY, tf.scale, animMs, 'easeOut');
  }, [visibleHighlights, imgDims]);

  // Automatically pan & zoom to the highlighted asset (or fit sheet if none)
  const highlightKey = visibleHighlights
    .map((h) => `${h.asset_tag}:${h.bbox_x}:${h.bbox_y}`)
    .join('|');

  useEffect(() => {
    if (!imgDims.w || !imgDims.h || !transformRef.current) return;

    const id = requestAnimationFrame(() => {
      if (visibleHighlights.length > 0) {
        focusOnHighlight(0, 350);
      } else {
        fitFullDiagram(250);
      }
    });
    return () => cancelAnimationFrame(id);
  }, [imageSrc, imgDims, highlightKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // Get unique classes for legend
  const uniqueClasses = [...new Set(visibleHighlights.map((h) => h.symbol_class || h.asset_tag))];

  if (!imageSrc) {
    return (
      <div className="flex items-center justify-center h-full bg-bg-secondary rounded-xl border border-border">
        <div className="text-center text-text-muted p-8">
          <Layers className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p className="text-sm">No P&amp;ID diagram loaded</p>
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
          highlights={visibleHighlights}
          onClose={() => setFullscreen(false)}
        />
      )}

      <div className="relative h-full bg-bg-secondary rounded-xl border border-border overflow-hidden" ref={containerRef}>
        {/* Page switcher when highlights span multiple P&ID pages/drawings */}
        {pages.length > 1 && (
          <div className="absolute top-3 left-3 z-20 flex items-center gap-1 px-2 py-1 rounded-lg glass">
            {pages.map((p, idx) => {
              const active = p.url === imageSrc;
              return (
                <button
                  key={`${p.url}-${idx}`}
                  onClick={() => setDiagramSrc(p.url)}
                  className={`px-2 py-0.5 rounded text-[11px] font-medium transition-colors ${
                    active
                      ? 'bg-accent-blue text-white'
                      : 'text-text-secondary hover:text-text-primary'
                  }`}
                >
                  Page {p.pageNumber}
                </button>
              );
            })}
          </div>
        )}

        <TransformWrapper
          ref={transformRef}
          initialScale={1}
          minScale={0.05}
          maxScale={5}
          limitToBounds={false}
          centerOnInit={false}
        >
          {({ zoomIn, zoomOut }) => (
            <>
              {/* Toolbar */}
              <div className="absolute top-3 right-3 z-20 flex gap-1.5">
                <button
                  onClick={() => zoomIn()}
                  className="w-8 h-8 rounded-lg glass flex items-center justify-center
                             text-text-secondary hover:text-text-primary transition-colors"
                  aria-label="Zoom in"
                  title="Zoom in"
                >
                  <ZoomIn className="w-4 h-4" />
                </button>
                <button
                  onClick={() => zoomOut()}
                  className="w-8 h-8 rounded-lg glass flex items-center justify-center
                             text-text-secondary hover:text-text-primary transition-colors"
                  aria-label="Zoom out"
                  title="Zoom out"
                >
                  <ZoomOut className="w-4 h-4" />
                </button>
                {visibleHighlights.length > 0 && (
                  <button
                    onClick={() => focusOnHighlight(focusedIndex)}
                    className="w-8 h-8 rounded-lg glass flex items-center justify-center
                               text-accent-cyan hover:text-white hover:bg-accent-cyan/20 transition-colors"
                    aria-label="Focus on highlighted component"
                    title="Focus on highlighted component"
                  >
                    <Crosshair className="w-4 h-4" />
                  </button>
                )}
                <button
                  onClick={() => fitFullDiagram()}
                  className="w-8 h-8 rounded-lg glass flex items-center justify-center
                             text-text-secondary hover:text-text-primary transition-colors"
                  aria-label="Fit full drawing"
                  title="Fit full P&ID sheet"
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
                {visibleHighlights.length > 0 && (
                  <button
                    onClick={() => setShowLegend(!showLegend)}
                    className={`w-8 h-8 rounded-lg glass flex items-center justify-center transition-colors
                      ${showLegend ? 'text-accent-blue' : 'text-text-secondary hover:text-text-primary'}`}
                    aria-label="Toggle legend"
                    title="Toggle symbol legend"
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
              <TransformComponent
                wrapperStyle={{ width: '100%', height: '100%' }}
                contentStyle={{ width: 'fit-content', height: 'fit-content' }}
              >
                <div
                  className="relative inline-block"
                  style={imgDims.w ? { width: imgDims.w, height: imgDims.h } : undefined}
                >
                  <img
                    src={imageSrc}
                    alt="P&ID Diagram"
                    className="block max-w-none"
                    style={{ imageRendering: 'auto' }}
                    onLoad={(e) => setImgDims({ w: e.target.naturalWidth, h: e.target.naturalHeight })}
                    draggable={false}
                  />

                  {/* Highlight overlays */}
                  {visibleHighlights.map((h, i) => {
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

        {/* Highlight status + clickable focus chips */}
        {visibleHighlights.length > 0 && (
          <div className="absolute bottom-3 left-3 right-3 z-20 flex flex-wrap items-center gap-1.5 animate-fade-in pointer-events-none">
            <div className="px-3 py-1.5 rounded-lg glass text-xs text-text-secondary pointer-events-auto">
              {visibleHighlights.length} component{visibleHighlights.length !== 1 ? 's' : ''} highlighted
              {visibleHighlights[0]?.page_number ? ` · Page ${visibleHighlights[0].page_number}` : ''}
            </div>
            {visibleHighlights.map((h, i) => {
              const active = i === focusedIndex;
              return (
                <button
                  key={`${h.asset_tag}-${i}`}
                  onClick={() => focusOnHighlight(i)}
                  className={`pointer-events-auto inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-mono font-semibold border transition-colors ${
                    active
                      ? 'bg-accent-cyan/20 text-accent-cyan border-accent-cyan/50'
                      : 'glass text-accent-amber border-border hover:border-accent-cyan/40'
                  }`}
                  title={`Focus on ${h.asset_tag}`}
                >
                  <Crosshair className="w-3 h-3" />
                  {h.asset_tag}
                </button>
              );
            })}
          </div>
        )}
      </div>
    </>
  );
}
