/**
 * DetectPage — upload a P&ID image (1 per workspace), run symbol detection +
 * EasyOCR/PaddleOCR tag association, and persist results across navigation.
 */
import { useEffect, useState } from 'react';
import { Loader2, Lock } from 'lucide-react';
import FileUpload from '../components/FileUpload';
import useAppStore from '../store/useAppStore';
import { detectPID } from '../api/client';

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

const STATUS_BADGE = {
  matched: 'bg-accent-green/15 text-accent-green border-accent-green/30',
  ambiguous: 'bg-accent-amber/15 text-accent-amber border-accent-amber/30',
  unmatched: 'bg-bg-tertiary text-text-muted border-border',
};

export default function DetectPage() {
  const workspaceId = useAppStore((s) => s.workspaceId);
  const workspaceName = useAppStore((s) => s.workspaceName);
  const detectResult = useAppStore((s) => s.detectResult);
  const detectLoading = useAppStore((s) => s.detectLoading);
  const setDetectResult = useAppStore((s) => s.setDetectResult);
  const fetchLatestPID = useAppStore((s) => s.fetchLatestPID);

  const [uploading, setUploading] = useState(false);
  const [localPreviewUrl, setLocalPreviewUrl] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    setError('');
    setLocalPreviewUrl('');
    if (workspaceId) {
      fetchLatestPID(workspaceId);
    }
  }, [workspaceId, fetchLatestPID]);

  const handleUpload = async (file) => {
    if (!workspaceId) { setError('Set a workspace first in Settings'); return; }
    setUploading(true);
    setError('');

    const previewUrl = URL.createObjectURL(file);
    setLocalPreviewUrl(previewUrl);

    try {
      const res = await detectPID(workspaceId, file);
      setDetectResult(workspaceId, {
        ...res,
        file_name: res.file_name || file.name,
        image_url: res.image_url || previewUrl,
      });
    } catch (err) {
      setError(err.message);
      setLocalPreviewUrl('');
    } finally {
      setUploading(false);
    }
  };

  const detections = detectResult?.detections || [];
  const imageUrl = detectResult?.image_url || localPreviewUrl;
  const hasExistingPID = Boolean(detectResult?.document_id);
  const matchedCount = detectResult?.matched_count ??
    detections.filter((d) => d.association_status === 'matched' || Boolean(d.asset_tag)).length;

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto p-8 space-y-6">
        {/* Header */}
        <div>
          <h1 className="text-xl font-semibold text-text-primary">P&amp;ID Symbol Detection</h1>
          <p className="text-sm text-text-secondary mt-1">
            Upload 1 P&amp;ID diagram per workspace to detect symbols and associate instrument tags via OCR
          </p>
        </div>

        {/* Upload or 1-P&ID workspace lock notice */}
        {hasExistingPID ? (
          <div className="flex items-start gap-3 px-4 py-3.5 rounded-xl bg-bg-card border border-border">
            <Lock className="w-4 h-4 text-accent-cyan shrink-0 mt-0.5" />
            <div className="text-sm">
              <p className="text-text-primary font-medium">
                P&amp;ID loaded for <span className="text-accent-cyan">{workspaceName || 'this workspace'}</span>
                {detectResult?.file_name ? ` (${detectResult.file_name})` : ''}
              </p>
              <p className="text-xs text-text-secondary mt-0.5">
                Only 1 P&amp;ID diagram per workspace is allowed right now. Switch or create a new workspace in Settings to upload another P&amp;ID.
              </p>
            </div>
          </div>
        ) : (
          <FileUpload
            accept=".jpg,.jpeg,.png"
            label="Drop a P&ID diagram image here"
            onFile={handleUpload}
          />
        )}

        {error && (
          <div className="px-4 py-3 rounded-lg bg-accent-red/10 border border-accent-red/20 text-sm text-accent-red">
            {error}
          </div>
        )}

        {(uploading || detectLoading) && (
          <div className="flex items-center justify-center gap-3 py-8 text-accent-blue">
            <Loader2 className="w-5 h-5 animate-spin" />
            <span className="text-sm">
              {uploading
                ? 'Running symbol detection + OCR tag association...'
                : 'Loading saved P&ID detections...'}
            </span>
          </div>
        )}

        {/* Results */}
        {imageUrl && detections.length > 0 && (
          <div className="space-y-6 animate-fade-in">
            {/* Stats */}
            <div className="flex gap-4">
              <StatCard label="Symbols Detected" value={detections.length} color="text-accent-blue" />
              <StatCard
                label="Unique Classes"
                value={new Set(detections.map((d) => d.symbol_class)).size}
                color="text-accent-purple"
              />
              <StatCard label="Tags Matched" value={matchedCount} color="text-accent-green" />
              <StatCard
                label="Detector"
                value={(detectResult?.detector_model || 'fasterrcnn').toUpperCase()}
                color="text-accent-cyan"
              />
            </div>

            {/* Image with overlays */}
            <div className="relative rounded-xl border border-border overflow-hidden bg-bg-secondary">
              <img src={imageUrl} alt="P&ID with detections" className="w-full" draggable={false} />
              {detections.map((d, i) => {
                const color = CLASS_COLORS[d.symbol_class] || CLASS_COLORS.default;
                const isMatched = d.association_status === 'matched' && d.asset_tag;
                const isAmbiguous = d.association_status === 'ambiguous';
                const label = isMatched
                  ? d.asset_tag
                  : isAmbiguous && d.ocr_text
                    ? `? ${d.ocr_text}`
                    : d.symbol_class;

                return (
                  <div
                    key={i}
                    className={`absolute border-2 rounded ${!isMatched ? 'border-dashed' : ''}`}
                    style={{
                      left: `${d.bbox.x * 100}%`,
                      top: `${d.bbox.y * 100}%`,
                      width: `${d.bbox.width * 100}%`,
                      height: `${d.bbox.height * 100}%`,
                      borderColor: color,
                      backgroundColor: `${color}22`,
                    }}
                  >
                    <span
                      className="absolute -top-4 left-0 px-1 py-0.5 rounded text-[8px] font-mono font-bold whitespace-nowrap"
                      style={{ backgroundColor: color, color: '#fff', opacity: isMatched ? 1 : 0.8 }}
                    >
                      {label}
                    </span>
                  </div>
                );
              })}
            </div>

            {/* Detection table */}
            <div className="rounded-xl border border-border overflow-hidden">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-bg-tertiary border-b border-border">
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Tag</th>
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Association</th>
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Symbol Class</th>
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Raw Class</th>
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {detections.map((d, i) => {
                    const status = d.association_status || (d.asset_tag ? 'matched' : 'unmatched');
                    const badgeClass = STATUS_BADGE[status] || STATUS_BADGE.unmatched;
                    return (
                      <tr key={i} className="border-b border-border/50 hover:bg-bg-hover/30 transition-colors">
                        <td className="px-4 py-2.5 text-accent-amber font-mono text-xs">
                          {d.asset_tag || (d.ocr_text ? `${d.ocr_text} (candidate)` : '—')}
                        </td>
                        <td className="px-4 py-2.5">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-medium uppercase border ${badgeClass}`}>
                            {status}
                            {d.association_score ? ` (${Math.round(d.association_score * 100)}%)` : ''}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-text-primary">{d.symbol_class?.replace(/_/g, ' ')}</td>
                        <td className="px-4 py-2.5 text-text-muted text-xs">{d.raw_class}</td>
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-2">
                            <div className="w-16 h-1.5 rounded-full bg-bg-tertiary overflow-hidden">
                              <div
                                className="h-full rounded-full bg-accent-green"
                                style={{ width: `${d.confidence * 100}%` }}
                              />
                            </div>
                            <span className="text-text-secondary text-xs">{Math.round(d.confidence * 100)}%</span>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function StatCard({ label, value, color }) {
  return (
    <div className="flex-1 px-4 py-3 rounded-xl bg-bg-card border border-border">
      <p className="text-[10px] uppercase tracking-wider text-text-muted mb-1">{label}</p>
      <p className={`text-2xl font-bold ${color}`}>{value}</p>
    </div>
  );
}
