/**
 * GraphPage — Knowledge Graph Explorer (v3)
 *
 * Redesigned for clarity at scale. Key features:
 *  - Document-based filtering (explore one P&ID at a time)
 *  - Hide UNKNOWN-* nodes by default
 *  - Symbol class toggles
 *  - Summary stats panel
 *  - Clean force layout tuned per-subset
 */
import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import {
  Network, Search, ZoomIn, ZoomOut, Maximize, Info, X,
  FileText, Filter, Eye, EyeOff, Layers, ChevronDown
} from 'lucide-react';
import useAppStore from '../store/useAppStore';

/* ── Color system ────────────────────────────────────────────── */
const CLASS_META = {
  generic_isolation_valve:  { color: '#3b82f6', label: 'Isolation Valve' },
  control_valve:            { color: '#f59e0b', label: 'Control Valve' },
  motor_operated_valve:     { color: '#ef4444', label: 'Motor-Op Valve' },
  field_instrument_bubble:  { color: '#8b5cf6', label: 'Instrument' },
  check_valve_alt:          { color: '#06b6d4', label: 'Check Valve' },
  orifice_plate:            { color: '#10b981', label: 'Orifice Plate' },
  equipment_tag_box:        { color: '#ec4899', label: 'Equipment Tag' },
  unknown:                  { color: '#64748b', label: 'Unknown' },
};

const EDGE_STYLES = {
  SAME_PID:    { color: 'rgba(148,163,184,0.55)', width: 1.5, dash: [] },
  LOCATED_ON:  { color: 'rgba(34,211,238,0.85)',  width: 2.5, dash: [] },
  MAINTAINS:   { color: 'rgba(251,191,36,0.85)',  width: 2.5, dash: [4, 4] },
  GOVERNED_BY: { color: 'rgba(167,139,250,0.85)', width: 2.5, dash: [6, 3] },
  RELATED_TO:  { color: 'rgba(148,163,184,0.50)', width: 1.5, dash: [2, 2] },
};

export default function GraphPage() {
  const workspaceId = useAppStore((s) => s.workspaceId);

  /* ── Data state ── */
  const [rawData, setRawData] = useState(null);
  const [loading, setLoading] = useState(true);

  /* ── Filter state ── */
  const [selectedDoc, setSelectedDoc] = useState('__all__');
  const [showUnknown, setShowUnknown] = useState(false);
  const [enabledClasses, setEnabledClasses] = useState(new Set(Object.keys(CLASS_META)));
  const [search, setSearch] = useState('');
  const [selectedNode, setSelectedNode] = useState(null);
  const [hoveredNode, setHoveredNode] = useState(null);
  const [showFilters, setShowFilters] = useState(true);

  /* ── Canvas refs ── */
  const canvasRef = useRef(null);
  const animRef = useRef(null);
  const nodesRef = useRef([]);
  const edgesRef = useRef([]);
  const transformRef = useRef({ x: 0, y: 0, scale: 1 });
  const dragRef = useRef({ active: false, node: null, panX: 0, panY: 0 });
  const iterRef = useRef(0);

  /* ── Fetch once ── */
  useEffect(() => {
    if (!workspaceId) return;
    setLoading(true);
    fetch(`/api/graph/${workspaceId}/nodes`)
      .then(r => r.json())
      .then(data => setRawData(data))
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [workspaceId]);

  /* ── Derived: document list ── */
  const documents = useMemo(() => {
    if (!rawData) return [];
    const docMap = rawData.documents || {};
    const docAssetCount = {};
    for (const n of rawData.nodes) {
      const d = n.document_id || '__none__';
      docAssetCount[d] = (docAssetCount[d] || 0) + 1;
    }
    return Object.entries(docAssetCount)
      .map(([id, count]) => ({
        id,
        name: docMap[id]?.file_name || 'Unlinked Assets',
        type: docMap[id]?.document_type || '',
        count,
      }))
      .sort((a, b) => b.count - a.count);
  }, [rawData]);

  /* ── Derived: class distribution ── */
  const classDistribution = useMemo(() => {
    if (!rawData) return {};
    const dist = {};
    for (const n of rawData.nodes) {
      const cls = n.type || 'unknown';
      dist[cls] = (dist[cls] || 0) + 1;
    }
    return dist;
  }, [rawData]);

  /* ── Filtered nodes/edges ── */
  const filteredData = useMemo(() => {
    if (!rawData) return { nodes: [], edges: [] };

    let nodes = rawData.nodes.filter(n => {
      // Document filter
      if (selectedDoc !== '__all__' && (n.document_id || '__none__') !== selectedDoc) return false;
      // Unknown filter
      if (!showUnknown && n.id.startsWith('UNKNOWN-')) return false;
      // Class filter
      const cls = n.type || 'unknown';
      if (!enabledClasses.has(cls)) return false;
      return true;
    });

    // Search filter (additive — always show search matches)
    if (search.trim()) {
      const q = search.toLowerCase();
      const matchIds = new Set(rawData.nodes.filter(n => n.id.toLowerCase().includes(q)).map(n => n.id));
      const filteredIds = new Set(nodes.map(n => n.id));
      // Add search matches that weren't already included
      for (const n of rawData.nodes) {
        if (matchIds.has(n.id) && !filteredIds.has(n.id)) {
          nodes.push(n);
        }
      }
    }

    const nodeIds = new Set(nodes.map(n => n.id));
    const edges = rawData.edges.filter(e => nodeIds.has(e.source) && nodeIds.has(e.target));

    return { nodes, edges };
  }, [rawData, selectedDoc, showUnknown, enabledClasses, search]);

  /* ── Build graph layout when filter changes ── */
  useEffect(() => {
    if (filteredData.nodes.length === 0) {
      nodesRef.current = [];
      edgesRef.current = [];
      return;
    }

    const { nodes, edges } = filteredData;
    const N = nodes.length;

    // Initial layout: concentric circles by class
    const classBuckets = {};
    nodes.forEach(n => {
      const cls = n.type || 'unknown';
      (classBuckets[cls] ??= []).push(n);
    });

    const bucketKeys = Object.keys(classBuckets);
    const cxBase = 500, cyBase = 400;

    nodesRef.current = [];
    bucketKeys.forEach((cls, bi) => {
      const bucket = classBuckets[cls];
      const ringRadius = 120 + bi * (60 + bucket.length * 3);

      bucket.forEach((n, ni) => {
        const angle = (ni / bucket.length) * Math.PI * 2 + bi * 0.5;
        const jitter = (Math.random() - 0.5) * 30;
        nodesRef.current.push({
          ...n,
          x: cxBase + (ringRadius + jitter) * Math.cos(angle),
          y: cyBase + (ringRadius + jitter) * Math.sin(angle),
          vx: 0, vy: 0,
          color: (CLASS_META[n.type] || CLASS_META.unknown).color,
        });
      });
    });

    edgesRef.current = edges.map(e => ({
      ...e,
      ...(EDGE_STYLES[e.type] || EDGE_STYLES.RELATED_TO),
    }));

    iterRef.current = 0;
    setSelectedNode(null);

    // Auto-fit after layout settles
    setTimeout(() => autoFit(), 100);
  }, [filteredData]);

  /* ── Force simulation ── */
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || nodesRef.current.length === 0) return;
    const ctx = canvas.getContext('2d');

    const resize = () => {
      const p = canvas.parentElement;
      const dpr = window.devicePixelRatio || 1;
      canvas.width = p.clientWidth * dpr;
      canvas.height = p.clientHeight * dpr;
      canvas.style.width = p.clientWidth + 'px';
      canvas.style.height = p.clientHeight + 'px';
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener('resize', resize);

    const nodeMap = {};
    nodesRef.current.forEach(n => { nodeMap[n.id] = n; });

    const N = nodesRef.current.length;
    const maxIter = Math.min(500, 150 + N * 2);
    // Scale repulsion with node count
    const baseRepulsion = N > 100 ? 1200 : (N > 50 ? 900 : 600);

    const tick = () => {
      const nodes = nodesRef.current;
      const edges = edgesRef.current;
      const iter = iterRef.current;
      const cooling = Math.max(0.001, 1 - iter / maxIter);

      if (iter < maxIter) {
        // Repulsion
        const rep = baseRepulsion * cooling;
        for (let i = 0; i < nodes.length; i++) {
          for (let j = i + 1; j < nodes.length; j++) {
            const dx = nodes[j].x - nodes[i].x;
            const dy = nodes[j].y - nodes[i].y;
            const d2 = dx * dx + dy * dy || 1;
            const dist = Math.sqrt(d2);
            const f = rep / d2;
            const fx = (dx / dist) * f;
            const fy = (dy / dist) * f;
            nodes[i].vx -= fx; nodes[i].vy -= fy;
            nodes[j].vx += fx; nodes[j].vy += fy;
          }
        }

        // Attraction
        for (const e of edges) {
          const s = nodeMap[e.source], t = nodeMap[e.target];
          if (!s || !t) continue;
          const dx = t.x - s.x, dy = t.y - s.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          const ideal = e.type === 'SAME_PID' ? 80 : 140;
          const f = (dist - ideal) * 0.003 * cooling;
          s.vx += (dx / dist) * f; s.vy += (dy / dist) * f;
          t.vx -= (dx / dist) * f; t.vy -= (dy / dist) * f;
        }

        // Center gravity
        for (const n of nodes) {
          n.vx += (500 - n.x) * 0.0003 * cooling;
          n.vy += (400 - n.y) * 0.0003 * cooling;
        }

        // Apply
        for (const n of nodes) {
          if (dragRef.current.node === n) continue;
          n.vx *= 0.72; n.vy *= 0.72;
          const spd = Math.sqrt(n.vx * n.vx + n.vy * n.vy);
          if (spd > 12) { n.vx = (n.vx / spd) * 12; n.vy = (n.vy / spd) * 12; }
          n.x += n.vx; n.y += n.vy;
        }
        iterRef.current++;
      }

      render(ctx, canvas);
      animRef.current = requestAnimationFrame(tick);
    };

    tick();
    return () => {
      cancelAnimationFrame(animRef.current);
      window.removeEventListener('resize', resize);
    };
  }, [filteredData]);

  /* ── Auto-fit view ── */
  const autoFit = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || nodesRef.current.length === 0) return;
    const nodes = nodesRef.current;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const n of nodes) {
      if (n.x < minX) minX = n.x; if (n.y < minY) minY = n.y;
      if (n.x > maxX) maxX = n.x; if (n.y > maxY) maxY = n.y;
    }
    const pad = 80;
    const gw = (maxX - minX) + pad * 2;
    const gh = (maxY - minY) + pad * 2;
    const cw = canvas.parentElement.clientWidth;
    const ch = canvas.parentElement.clientHeight;
    const scale = Math.min(cw / gw, ch / gh, 1.5);
    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    transformRef.current = {
      x: cw / 2 - cx * scale,
      y: ch / 2 - cy * scale,
      scale,
    };
  }, []);

  /* ── Render ── */
  const render = useCallback((ctx, canvas) => {
    const { x: tx, y: ty, scale } = transformRef.current;
    const w = canvas.parentElement.clientWidth;
    const h = canvas.parentElement.clientHeight;
    ctx.clearRect(0, 0, w, h);

    // Background
    const grad = ctx.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w * 0.7);
    grad.addColorStop(0, 'rgba(30, 40, 64, 0.4)');
    grad.addColorStop(1, 'rgba(10, 14, 26, 0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.translate(tx, ty);
    ctx.scale(scale, scale);

    const nodes = nodesRef.current;
    const edges = edgesRef.current;
    if (nodes.length === 0) { ctx.restore(); return; }

    const nodeMap = {};
    nodes.forEach(n => { nodeMap[n.id] = n; });

    const searchLower = search.toLowerCase();
    const matchedIds = searchLower
      ? new Set(nodes.filter(n => n.id.toLowerCase().includes(searchLower)).map(n => n.id))
      : null;

    // ── Edges ──
    for (const e of edges) {
      const s = nodeMap[e.source], t = nodeMap[e.target];
      if (!s || !t) continue;
      const relevant = !matchedIds || matchedIds.has(e.source) || matchedIds.has(e.target);
      ctx.globalAlpha = relevant ? 1 : 0.15;
      ctx.beginPath();
      ctx.setLineDash(e.dash || []);

      if (e.type !== 'SAME_PID') {
        const mx = (s.x + t.x) / 2, my = (s.y + t.y) / 2;
        const dx = t.x - s.x, dy = t.y - s.y;
        const len = Math.sqrt(dx * dx + dy * dy) || 1;
        const off = Math.min(25, len * 0.12);
        ctx.moveTo(s.x, s.y);
        ctx.quadraticCurveTo(mx - (dy / len) * off, my + (dx / len) * off, t.x, t.y);
      } else {
        ctx.moveTo(s.x, s.y);
        ctx.lineTo(t.x, t.y);
      }
      ctx.strokeStyle = e.color;
      ctx.lineWidth = e.width || 1;
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.globalAlpha = 1;

    // ── Nodes ──
    const nodeRadius = Math.max(6, Math.min(12, 200 / Math.sqrt(nodes.length)));
    for (const n of nodes) {
      const isMatch = !matchedIds || matchedIds.has(n.id);
      const isSel = selectedNode === n.id;
      const isHov = hoveredNode === n.id;
      const alpha = isMatch ? 1 : 0.08;

      // Glow
      if (isSel || isHov) {
        ctx.beginPath();
        ctx.arc(n.x, n.y, nodeRadius + 10, 0, Math.PI * 2);
        const g = ctx.createRadialGradient(n.x, n.y, nodeRadius, n.x, n.y, nodeRadius + 10);
        g.addColorStop(0, n.color + '55');
        g.addColorStop(1, n.color + '00');
        ctx.fillStyle = g;
        ctx.fill();
      }

      // Body
      ctx.beginPath();
      ctx.arc(n.x, n.y, nodeRadius, 0, Math.PI * 2);
      ctx.globalAlpha = alpha;
      ctx.fillStyle = n.color;
      ctx.fill();
      ctx.strokeStyle = isSel ? '#fff' : (isHov ? n.color : 'rgba(255,255,255,0.12)');
      ctx.lineWidth = isSel ? 2.5 : (isHov ? 2 : 0.5);
      ctx.stroke();
      ctx.globalAlpha = 1;

      // Label
      const showLabel = (scale > 0.4 && nodes.length < 80) || isMatch || isHov || isSel || scale > 0.9;
      if (showLabel && alpha > 0.5) {
        const fontSize = Math.max(8, Math.min(11, 10 / Math.sqrt(scale)));
        ctx.font = `${isSel || isHov ? 'bold ' : ''}${fontSize}px Inter, system-ui, sans-serif`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';

        const label = n.id;
        const tw = ctx.measureText(label).width;
        const px = 4, py = 2;
        const lx = n.x - tw / 2 - px;
        const ly = n.y + nodeRadius + 4;

        ctx.fillStyle = 'rgba(10, 14, 26, 0.88)';
        roundRect(ctx, lx, ly, tw + px * 2, fontSize + py * 2 + 1, 3);
        ctx.fill();

        ctx.fillStyle = isSel ? '#ffffff' : (isHov ? n.color : '#c8d0e0');
        ctx.fillText(label, n.x, ly + py + 1);
      }
    }

    ctx.restore();
  }, [search, selectedNode, hoveredNode]);

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.arcTo(x + w, y, x + w, y + r, r);
    ctx.lineTo(x + w, y + h - r);
    ctx.arcTo(x + w, y + h, x + w - r, y + h, r);
    ctx.lineTo(x + r, y + h);
    ctx.arcTo(x, y + h, x, y + h - r, r);
    ctx.lineTo(x, y + r);
    ctx.arcTo(x, y, x + r, y, r);
    ctx.closePath();
  }

  /* ── Canvas interactions ── */
  const canvasToWorld = (cx, cy) => {
    const rect = canvasRef.current.getBoundingClientRect();
    const { x: tx, y: ty, scale } = transformRef.current;
    return { x: (cx - rect.left - tx) / scale, y: (cy - rect.top - ty) / scale };
  };

  const findNode = (wx, wy) => {
    const r = 16;
    return nodesRef.current.find(n => (n.x - wx) ** 2 + (n.y - wy) ** 2 < r * r);
  };

  const handleMouseDown = (e) => {
    const { x, y } = canvasToWorld(e.clientX, e.clientY);
    const hit = findNode(x, y);
    if (hit) {
      dragRef.current = { active: true, node: hit, panX: 0, panY: 0 };
      setSelectedNode(hit.id);
    } else {
      dragRef.current = { active: true, node: null, panX: e.clientX, panY: e.clientY };
    }
  };

  const handleMouseMove = (e) => {
    const { x, y } = canvasToWorld(e.clientX, e.clientY);
    const hov = findNode(x, y);
    setHoveredNode(hov?.id || null);
    canvasRef.current.style.cursor = hov ? 'pointer' : (dragRef.current.active ? 'grabbing' : 'grab');

    if (!dragRef.current.active) return;
    if (dragRef.current.node) {
      dragRef.current.node.x = x;
      dragRef.current.node.y = y;
      dragRef.current.node.vx = 0;
      dragRef.current.node.vy = 0;
    } else {
      transformRef.current.x += e.clientX - dragRef.current.panX;
      transformRef.current.y += e.clientY - dragRef.current.panY;
      dragRef.current.panX = e.clientX;
      dragRef.current.panY = e.clientY;
    }
  };

  const handleMouseUp = () => {
    dragRef.current = { active: false, node: null, panX: 0, panY: 0 };
  };

  const handleWheel = (e) => {
    e.preventDefault();
    const factor = e.deltaY > 0 ? 0.92 : 1.08;
    const newScale = Math.min(Math.max(transformRef.current.scale * factor, 0.1), 5);
    const rect = canvasRef.current.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    const { x: tx, y: ty, scale: os } = transformRef.current;
    transformRef.current = {
      x: mx - (mx - tx) * (newScale / os),
      y: my - (my - ty) * (newScale / os),
      scale: newScale,
    };
  };

  const zoomBy = (f) => {
    const cw = canvasRef.current?.parentElement.clientWidth / 2;
    const ch = canvasRef.current?.parentElement.clientHeight / 2;
    const { x: tx, y: ty, scale: s } = transformRef.current;
    const ns = Math.min(Math.max(s * f, 0.1), 5);
    transformRef.current = { x: cw - (cw - tx) * (ns / s), y: ch - (ch - ty) * (ns / s), scale: ns };
  };

  const toggleClass = (cls) => {
    setEnabledClasses(prev => {
      const next = new Set(prev);
      next.has(cls) ? next.delete(cls) : next.add(cls);
      return next;
    });
  };

  /* ── Empty / loading ── */
  if (!workspaceId) {
    return (
      <div className="flex items-center justify-center h-full mesh-gradient">
        <div className="text-center text-text-muted p-8">
          <Network className="w-16 h-16 mx-auto mb-4 opacity-20" />
          <p className="text-lg font-medium text-text-secondary">Knowledge Graph</p>
          <p className="text-sm mt-1">Select a workspace to explore</p>
        </div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full mesh-gradient">
        <div className="text-center">
          <div className="w-10 h-10 border-2 border-accent-cyan border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <p className="text-base text-text-secondary">Building knowledge graph...</p>
        </div>
      </div>
    );
  }

  const selData = selectedNode ? nodesRef.current.find(n => n.id === selectedNode) : null;
  const selEdges = selectedNode
    ? edgesRef.current.filter(e => e.source === selectedNode || e.target === selectedNode)
    : [];

  return (
    <div className="flex h-full">
      {/* ── Left: Filter Panel ── */}
      {showFilters && (
        <div className="w-72 border-r border-border bg-bg-secondary flex flex-col overflow-hidden animate-fade-in">
          {/* Header */}
          <div className="px-4 py-3 border-b border-border flex items-center justify-between shrink-0">
            <h2 className="text-sm font-semibold text-text-primary flex items-center gap-2">
              <Filter className="w-4 h-4 text-accent-cyan" />
              Filters
            </h2>
            <button onClick={() => setShowFilters(false)} className="text-text-muted hover:text-text-primary transition-colors">
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto scrollbar-custom p-4 space-y-5">
            {/* Summary */}
            <div className="grid grid-cols-2 gap-2">
              <div className="p-3 rounded-lg bg-bg-card border border-border text-center">
                <p className="text-lg font-bold text-accent-cyan">{filteredData.nodes.length}</p>
                <p className="text-[10px] text-text-muted uppercase">Visible Nodes</p>
              </div>
              <div className="p-3 rounded-lg bg-bg-card border border-border text-center">
                <p className="text-lg font-bold text-accent-blue">{filteredData.edges.length}</p>
                <p className="text-[10px] text-text-muted uppercase">Connections</p>
              </div>
            </div>

            {/* Document Filter */}
            <div>
              <p className="text-[10px] uppercase tracking-wider text-text-muted mb-2 font-semibold flex items-center gap-1.5">
                <FileText className="w-3 h-3" /> Document / P&ID
              </p>
              <select
                value={selectedDoc}
                onChange={(e) => setSelectedDoc(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-bg-card border border-border text-sm text-text-primary
                           focus:outline-none focus:border-accent-blue/50 appearance-none cursor-pointer"
                style={{ backgroundImage: 'none' }}
              >
                <option value="__all__">All Documents ({rawData?.total_nodes || 0} assets)</option>
                {documents.map(d => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.count} assets)
                  </option>
                ))}
              </select>
            </div>

            {/* Show Unknown Toggle */}
            <div>
              <button
                onClick={() => setShowUnknown(!showUnknown)}
                className={`flex items-center gap-2.5 w-full px-3 py-2.5 rounded-lg border text-sm transition-all
                  ${showUnknown
                    ? 'bg-accent-amber/10 border-accent-amber/30 text-accent-amber'
                    : 'bg-bg-card border-border text-text-secondary hover:border-border'
                  }`}
              >
                {showUnknown ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4" />}
                <span>{showUnknown ? 'Showing' : 'Hiding'} untagged assets</span>
              </button>
              <p className="text-[10px] text-text-muted mt-1.5 px-1">
                {showUnknown ? 'All UNKNOWN-* nodes visible' : 'UNKNOWN-* nodes hidden for clarity'}
              </p>
            </div>

            {/* Symbol Class Toggles */}
            <div>
              <p className="text-[10px] uppercase tracking-wider text-text-muted mb-2 font-semibold flex items-center gap-1.5">
                <Layers className="w-3 h-3" /> Symbol Classes
              </p>
              <div className="space-y-1">
                {Object.entries(CLASS_META).filter(([k]) => k !== 'unknown').map(([cls, meta]) => {
                  const count = classDistribution[cls] || 0;
                  const on = enabledClasses.has(cls);
                  return (
                    <button
                      key={cls}
                      onClick={() => toggleClass(cls)}
                      className={`flex items-center justify-between w-full px-3 py-2 rounded-lg text-xs transition-all
                        ${on
                          ? 'bg-bg-card border border-border text-text-primary'
                          : 'bg-transparent border border-transparent text-text-muted opacity-50'
                        }`}
                    >
                      <div className="flex items-center gap-2">
                        <span
                          className="w-3 h-3 rounded-full shrink-0 transition-opacity"
                          style={{
                            backgroundColor: meta.color,
                            opacity: on ? 1 : 0.3,
                            boxShadow: on ? `0 0 6px ${meta.color}44` : 'none',
                          }}
                        />
                        <span>{meta.label}</span>
                      </div>
                      <span className="text-text-muted">{count}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── Center: Canvas ── */}
      <div className="flex-1 relative overflow-hidden bg-bg-primary">
        {/* Toolbar */}
        <div className="absolute top-4 left-4 right-4 z-10 flex items-center justify-between pointer-events-none">
          <div className="flex items-center gap-2 pointer-events-auto">
            {!showFilters && (
              <button
                onClick={() => setShowFilters(true)}
                className="w-9 h-9 rounded-xl glass flex items-center justify-center text-text-secondary hover:text-text-primary transition-colors"
                aria-label="Show filters"
              >
                <Filter className="w-4 h-4" />
              </button>
            )}
            <div className="flex items-center gap-2 px-4 py-2.5 rounded-xl glass">
              <Search className="w-4 h-4 text-text-muted" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search assets..."
                className="bg-transparent text-sm text-text-primary placeholder:text-text-muted focus:outline-none w-48"
              />
              {search && (
                <button onClick={() => setSearch('')} className="text-text-muted hover:text-text-primary">
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            <div className="px-4 py-2.5 rounded-xl glass text-sm text-text-secondary">
              <span className="text-accent-cyan font-medium">{filteredData.nodes.length}</span>
              <span className="text-text-muted mx-1">of</span>
              <span>{rawData?.total_nodes || 0}</span>
              <span className="text-text-muted ml-1">nodes</span>
            </div>
          </div>

          <div className="flex gap-1.5 pointer-events-auto">
            {[
              { icon: ZoomIn, action: () => zoomBy(1.4), label: 'Zoom in' },
              { icon: ZoomOut, action: () => zoomBy(0.7), label: 'Zoom out' },
              { icon: Maximize, action: () => { autoFit(); }, label: 'Fit view' },
            ].map(({ icon: Ic, action, label }) => (
              <button
                key={label}
                onClick={action}
                className="w-9 h-9 rounded-xl glass flex items-center justify-center text-text-secondary hover:text-text-primary transition-colors"
                aria-label={label}
              >
                <Ic className="w-4 h-4" />
              </button>
            ))}
          </div>
        </div>

        {/* Empty state */}
        {filteredData.nodes.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center z-5">
            <div className="text-center p-8">
              <Network className="w-12 h-12 text-text-muted mx-auto mb-3 opacity-30" />
              <p className="text-base text-text-secondary">No assets match your filters</p>
              <p className="text-sm text-text-muted mt-1">Try selecting a different document or enabling more symbol classes</p>
              <button
                onClick={() => { setSelectedDoc('__all__'); setShowUnknown(true); setEnabledClasses(new Set(Object.keys(CLASS_META))); }}
                className="mt-3 px-4 py-2 rounded-lg bg-accent-blue/15 text-accent-blue text-sm hover:bg-accent-blue/25 transition-colors"
              >
                Reset all filters
              </button>
            </div>
          </div>
        )}

        {/* Canvas */}
        <canvas
          ref={canvasRef}
          style={{ cursor: 'grab' }}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onMouseLeave={handleMouseUp}
          onWheel={handleWheel}
        />

        {/* Legend (compact) */}
        <div className="absolute bottom-4 left-4 px-3 py-2.5 rounded-xl glass text-xs">
          <div className="flex items-center gap-4 flex-wrap">
            {Object.entries(CLASS_META).filter(([k]) => k !== 'unknown' && enabledClasses.has(k)).map(([cls, meta]) => (
              <div key={cls} className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: meta.color, boxShadow: `0 0 4px ${meta.color}44` }} />
                <span className="text-text-secondary">{meta.label}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Hint */}
        {!selectedNode && filteredData.nodes.length > 0 && (
          <div className="absolute bottom-4 right-4 px-4 py-2 rounded-xl glass text-xs text-text-muted">
            Click a node to inspect · Scroll to zoom · Drag to pan
          </div>
        )}
      </div>

      {/* ── Right: Detail Panel ── */}
      {selData && (
        <div className="w-80 border-l border-border bg-bg-secondary overflow-y-auto animate-fade-in">
          <div className="sticky top-0 bg-bg-secondary/95 backdrop-blur-sm border-b border-border px-5 py-4 flex items-center justify-between z-10">
            <h2 className="text-sm font-semibold text-text-primary flex items-center gap-2">
              <Info className="w-4 h-4 text-accent-cyan" />
              Asset Details
            </h2>
            <button onClick={() => setSelectedNode(null)} className="w-7 h-7 rounded-lg hover:bg-bg-hover flex items-center justify-center text-text-muted hover:text-text-primary transition-colors">
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="p-5 space-y-4">
            <div className="p-4 rounded-xl bg-bg-card border border-border">
              <p className="text-[10px] uppercase tracking-wider text-text-muted mb-2">Asset Tag</p>
              <p className="text-xl font-mono font-bold" style={{ color: selData.color }}>{selData.id}</p>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="p-3 rounded-xl bg-bg-card border border-border">
                <p className="text-[10px] uppercase tracking-wider text-text-muted mb-1.5">Type</p>
                <div className="flex items-center gap-2">
                  <span className="w-3 h-3 rounded-full" style={{ backgroundColor: selData.color }} />
                  <span className="text-xs text-text-primary">{(CLASS_META[selData.type] || CLASS_META.unknown).label}</span>
                </div>
              </div>
              <div className="p-3 rounded-xl bg-bg-card border border-border">
                <p className="text-[10px] uppercase tracking-wider text-text-muted mb-1.5">Confidence</p>
                <p className="text-lg font-bold text-accent-green">{Math.round((selData.confidence || 0) * 100)}%</p>
              </div>
            </div>

            <div>
              <p className="text-[10px] uppercase tracking-wider text-text-muted mb-2 font-semibold">
                Connections ({selEdges.length})
              </p>
              {selEdges.length === 0 ? (
                <p className="text-xs text-text-muted italic">No connections</p>
              ) : (
                <div className="space-y-1.5 max-h-[45vh] overflow-y-auto scrollbar-custom">
                  {selEdges.map((e, i) => {
                    const other = e.source === selData.id ? e.target : e.source;
                    const otherNode = nodesRef.current.find(n => n.id === other);
                    return (
                      <button
                        key={i}
                        onClick={() => setSelectedNode(other)}
                        className="flex items-center justify-between w-full px-3 py-2 rounded-lg text-xs
                                   bg-bg-card border border-border hover:border-accent-blue/30
                                   hover:bg-bg-hover transition-all duration-200 group"
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: otherNode?.color || '#64748b' }} />
                          <span className="font-mono text-text-primary truncate group-hover:text-accent-cyan transition-colors">{other}</span>
                        </div>
                        <span className="text-[9px] px-1.5 py-0.5 rounded bg-bg-primary text-text-muted uppercase tracking-wider shrink-0 ml-2">
                          {e.type.replace(/_/g, ' ')}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
