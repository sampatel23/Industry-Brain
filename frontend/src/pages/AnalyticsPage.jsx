/**
 * AnalyticsPage — workspace intelligence dashboard.
 *
 * Shows query stats, document coverage, top assets, recent activity,
 * and response time metrics. All data from existing query_logs table.
 */
import { useState, useEffect, useRef } from 'react';
import {
  BarChart3, Activity, FileText, Cpu, Clock, TrendingUp,
  Shield, Zap, Search, ChevronRight
} from 'lucide-react';
import useAppStore from '../store/useAppStore';

export default function AnalyticsPage() {
  const workspaceId = useAppStore((s) => s.workspaceId);
  const [summary, setSummary] = useState(null);
  const [recent, setRecent] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!workspaceId) return;
    setLoading(true);

    Promise.all([
      fetch(`/api/analytics/${workspaceId}/summary`).then(r => r.json()),
      fetch(`/api/analytics/${workspaceId}/recent`).then(r => r.json()),
    ])
      .then(([summaryData, recentData]) => {
        setSummary(summaryData);
        setRecent(recentData.queries || []);
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [workspaceId]);

  if (!workspaceId) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="text-center text-text-muted p-8">
          <BarChart3 className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p className="text-base">Select a workspace to view analytics</p>
        </div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="flex items-center gap-3 text-text-secondary">
          <div className="w-5 h-5 border-2 border-accent-blue border-t-transparent rounded-full animate-spin" />
          Loading analytics...
        </div>
      </div>
    );
  }

  const s = summary || {};

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto p-8 space-y-8">
        {/* Header */}
        <div>
          <h1 className="text-2xl font-bold text-text-primary flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-accent-purple/15 flex items-center justify-center">
              <BarChart3 className="w-5 h-5 text-accent-purple" />
            </div>
            Workspace Analytics
          </h1>
          <p className="text-base text-text-secondary mt-2">
            Intelligence overview and query performance metrics
          </p>
        </div>

        {/* Stats Grid */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard
            icon={Search}
            label="Total Queries"
            value={s.total_queries || 0}
            color="blue"
          />
          <StatCard
            icon={Shield}
            label="Avg Confidence"
            value={`${Math.round((s.avg_confidence || 0) * 100)}%`}
            color="green"
          />
          <StatCard
            icon={Zap}
            label="Avg Response"
            value={`${s.avg_total_ms || 0}ms`}
            color="amber"
          />
          <StatCard
            icon={FileText}
            label="Documents"
            value={s.total_documents || 0}
            color="purple"
          />
        </div>

        {/* Second Row */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Document Coverage */}
          <div className="rounded-xl bg-bg-card border border-border p-6 premium-card">
            <h2 className="text-base font-semibold text-text-primary mb-4 flex items-center gap-2">
              <FileText className="w-4 h-4 text-accent-cyan" />
              Document Coverage
            </h2>
            <DonutChart data={s.document_types || {}} />
          </div>

          {/* Intent Breakdown */}
          <div className="rounded-xl bg-bg-card border border-border p-6 premium-card">
            <h2 className="text-base font-semibold text-text-primary mb-4 flex items-center gap-2">
              <Activity className="w-4 h-4 text-accent-blue" />
              Query Intents
            </h2>
            <IntentBars data={s.intent_breakdown || {}} total={s.total_queries || 1} />
          </div>

          {/* Top Assets */}
          <div className="rounded-xl bg-bg-card border border-border p-6 premium-card">
            <h2 className="text-base font-semibold text-text-primary mb-4 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-accent-amber" />
              Most Queried Assets
            </h2>
            {(s.top_assets || []).length === 0 ? (
              <p className="text-sm text-text-muted italic">No asset queries yet</p>
            ) : (
              <div className="space-y-2">
                {(s.top_assets || []).slice(0, 6).map((a, i) => (
                  <div key={a.tag} className="flex items-center justify-between py-1.5">
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-text-muted w-4">{i + 1}</span>
                      <span className="text-sm font-mono font-medium text-accent-amber">{a.tag}</span>
                    </div>
                    <span className="text-xs text-text-muted">{a.queries} queries</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Performance Metrics */}
        <div className="rounded-xl bg-bg-card border border-border p-6 premium-card">
          <h2 className="text-base font-semibold text-text-primary mb-4 flex items-center gap-2">
            <Clock className="w-4 h-4 text-accent-green" />
            Response Time Breakdown
          </h2>
          <div className="grid grid-cols-3 gap-6">
            <TimeMetric label="Retrieval" value={s.avg_retrieval_ms || 0} max={Math.max(s.avg_retrieval_ms || 0, s.avg_generation_ms || 0, 1)} color="accent-blue" />
            <TimeMetric label="Generation" value={s.avg_generation_ms || 0} max={Math.max(s.avg_retrieval_ms || 0, s.avg_generation_ms || 0, 1)} color="accent-cyan" />
            <TimeMetric label="Total" value={s.avg_total_ms || 0} max={(s.avg_total_ms || 0) * 1.2 || 1} color="accent-green" />
          </div>
        </div>

        {/* Recent Activity */}
        <div className="rounded-xl bg-bg-card border border-border overflow-hidden premium-card">
          <div className="px-6 py-4 border-b border-border">
            <h2 className="text-base font-semibold text-text-primary flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-accent-blue" />
              Recent Activity
            </h2>
          </div>
          {recent.length === 0 ? (
            <div className="p-8 text-center text-text-muted text-sm">No queries recorded yet</div>
          ) : (
            <div className="divide-y divide-border">
              {recent.slice(0, 10).map((q, i) => (
                <div key={i} className="px-6 py-3 flex items-center gap-4 hover:bg-bg-hover transition-colors">
                  <div className="flex-1 min-w-0">
                    <p className="text-sm text-text-primary truncate">{q.query_text}</p>
                    <div className="flex items-center gap-3 mt-1">
                      {q.intent && (
                        <span className="text-[10px] px-2 py-0.5 rounded-full bg-accent-purple/15 text-accent-purple uppercase tracking-wider">
                          {q.intent.replace(/_/g, ' ')}
                        </span>
                      )}
                      {q.asset_tag && (
                        <span className="text-[11px] font-mono text-accent-amber">{q.asset_tag}</span>
                      )}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <ConfidenceDot score={q.response_confidence} />
                    <p className="text-[10px] text-text-muted mt-0.5">
                      {q.retrieval_time_ms + q.generation_time_ms}ms
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/* ── Sub-components ────────────────────────────────────────────── */

function StatCard({ icon: Icon, label, value, color }) {
  const colorMap = {
    blue: 'bg-accent-blue/10 text-accent-blue border-accent-blue/20',
    green: 'bg-accent-green/10 text-accent-green border-accent-green/20',
    amber: 'bg-accent-amber/10 text-accent-amber border-accent-amber/20',
    purple: 'bg-accent-purple/10 text-accent-purple border-accent-purple/20',
  };
  const iconBg = {
    blue: 'bg-accent-blue/15 text-accent-blue',
    green: 'bg-accent-green/15 text-accent-green',
    amber: 'bg-accent-amber/15 text-accent-amber',
    purple: 'bg-accent-purple/15 text-accent-purple',
  };

  return (
    <div className={`rounded-xl border p-5 premium-card ${colorMap[color]}`}>
      <div className="flex items-center justify-between mb-3">
        <div className={`w-9 h-9 rounded-lg flex items-center justify-center ${iconBg[color]}`}>
          <Icon className="w-4.5 h-4.5" />
        </div>
      </div>
      <p className="text-2xl font-bold text-text-primary">{value}</p>
      <p className="text-xs text-text-secondary mt-1">{label}</p>
    </div>
  );
}

function DonutChart({ data }) {
  const entries = Object.entries(data);
  if (entries.length === 0) {
    return <p className="text-sm text-text-muted italic text-center py-4">No documents yet</p>;
  }

  const total = entries.reduce((sum, [, v]) => sum + v, 0);
  const colors = ['#3b82f6', '#06b6d4', '#f59e0b', '#10b981', '#8b5cf6', '#ef4444'];

  let cumulative = 0;
  const segments = entries.map(([label, value], i) => {
    const pct = (value / total) * 100;
    const start = cumulative;
    cumulative += pct;
    return { label, value, pct, start, color: colors[i % colors.length] };
  });

  // Build conic gradient
  const gradientStops = segments.map(seg =>
    `${seg.color} ${seg.start}% ${seg.start + seg.pct}%`
  ).join(', ');

  return (
    <div className="flex items-center gap-6">
      <div
        className="w-28 h-28 rounded-full shrink-0"
        style={{
          background: `conic-gradient(${gradientStops})`,
          mask: 'radial-gradient(circle at center, transparent 40%, black 41%)',
          WebkitMask: 'radial-gradient(circle at center, transparent 40%, black 41%)',
        }}
      />
      <div className="space-y-2">
        {segments.map(seg => (
          <div key={seg.label} className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ backgroundColor: seg.color }} />
            <span className="text-xs text-text-secondary">{seg.label}</span>
            <span className="text-xs text-text-muted ml-auto">{seg.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function IntentBars({ data, total }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) {
    return <p className="text-sm text-text-muted italic text-center py-4">No queries yet</p>;
  }

  const intentColors = {
    fault_diagnosis: '#ef4444',
    maintenance: '#f59e0b',
    sop_lookup: '#3b82f6',
    regulation: '#8b5cf6',
    navigation: '#06b6d4',
    general: '#6b7280',
  };

  return (
    <div className="space-y-3">
      {entries.map(([intent, count]) => {
        const pct = Math.round((count / total) * 100);
        const color = intentColors[intent] || '#6b7280';
        return (
          <div key={intent}>
            <div className="flex justify-between text-xs mb-1">
              <span className="text-text-secondary capitalize">{intent.replace(/_/g, ' ')}</span>
              <span className="text-text-muted">{pct}%</span>
            </div>
            <div className="h-2 rounded-full bg-bg-primary overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-700"
                style={{ width: `${pct}%`, backgroundColor: color }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function TimeMetric({ label, value, max, color }) {
  const pct = Math.min((value / max) * 100, 100);
  return (
    <div>
      <p className="text-xs text-text-muted mb-1">{label}</p>
      <p className={`text-xl font-bold text-${color}`}>{value}<span className="text-xs font-normal text-text-muted">ms</span></p>
      <div className="h-1.5 rounded-full bg-bg-primary mt-2 overflow-hidden">
        <div
          className={`h-full rounded-full bg-${color} transition-all duration-700`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function ConfidenceDot({ score }) {
  if (score == null) return null;
  const pct = Math.round(score * 100);
  let color = 'bg-accent-red';
  if (pct >= 80) color = 'bg-accent-green';
  else if (pct >= 50) color = 'bg-accent-amber';

  return (
    <div className="flex items-center gap-1.5 justify-end">
      <span className={`w-2 h-2 rounded-full ${color}`} />
      <span className="text-xs text-text-secondary">{pct}%</span>
    </div>
  );
}
