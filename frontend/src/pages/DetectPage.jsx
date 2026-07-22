/**
 * DetectPage — upload a P&ID image, run YOLO detection,
 * and display the image with bounding box overlays.
 */
import { useState } from 'react';
import { ScanLine, Loader2 } from 'lucide-react';
import FileUpload from '../components/FileUpload';
import useAppStore from '../store/useAppStore';
import { detectPID } from '../api/client';

// Same color map as DiagramViewer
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

export default function DetectPage() {
  const workspaceId = useAppStore((s) => s.workspaceId);
  const [detections, setDetections] = useState([]);
  const [imageUrl, setImageUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleUpload = async (file) => {
    if (!workspaceId) { setError('Set a workspace first in Settings'); return; }
    setLoading(true);
    setError('');
    setDetections([]);

    // Create a local preview URL
    const url = URL.createObjectURL(file);
    setImageUrl(url);

    try {
      const res = await detectPID(workspaceId, file);
      setDetections(res.detections || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-6xl mx-auto p-8 space-y-6">
        {/* Header */}
        <div>
          <h1 className="text-xl font-semibold text-text-primary">P&ID Symbol Detection</h1>
          <p className="text-sm text-text-secondary mt-1">
            Upload a P&ID diagram to detect and classify symbols using the YOLO model
          </p>
        </div>

        {/* Upload */}
        <FileUpload
          accept=".jpg,.jpeg,.png"
          label="Drop a P&ID diagram image here"
          onFile={handleUpload}
        />

        {error && (
          <div className="px-4 py-3 rounded-lg bg-accent-red/10 border border-accent-red/20 text-sm text-accent-red">
            {error}
          </div>
        )}

        {loading && (
          <div className="flex items-center justify-center gap-3 py-8 text-accent-blue">
            <Loader2 className="w-5 h-5 animate-spin" />
            <span className="text-sm">Running YOLO detection + OCR tag reading...</span>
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
              <StatCard
                label="Tags Found"
                value={detections.filter((d) => !d.asset_tag.startsWith('UNKNOWN')).length}
                color="text-accent-green"
              />
            </div>

            {/* Image with overlays */}
            <div className="relative rounded-xl border border-border overflow-hidden bg-bg-secondary">
              <img src={imageUrl} alt="P&ID with detections" className="w-full" draggable={false} />
              {detections.map((d, i) => {
                const color = CLASS_COLORS[d.symbol_class] || CLASS_COLORS.default;
                return (
                  <div
                    key={i}
                    className="absolute border-2 rounded"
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
                      style={{ backgroundColor: color, color: '#fff' }}
                    >
                      {d.asset_tag}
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
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Symbol Class</th>
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Raw Class</th>
                    <th className="text-left px-4 py-3 text-text-secondary font-medium">Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {detections.map((d, i) => (
                    <tr key={i} className="border-b border-border/50 hover:bg-bg-hover/30 transition-colors">
                      <td className="px-4 py-2.5 text-accent-amber font-mono text-xs">{d.asset_tag}</td>
                      <td className="px-4 py-2.5 text-text-primary">{d.symbol_class?.replace(/_/g, ' ')}</td>
                      <td className="px-4 py-2.5 text-text-muted text-xs">{d.raw_class}</td>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2">
                          <div className="w-16 h-1.5 rounded-full bg-bg-tertiary overflow-hidden">
                            <div
                              className="h-full rounded-full bg-accent-green"
                              style={{ width: `${(d.confidence * 100)}%` }}
                            />
                          </div>
                          <span className="text-text-secondary text-xs">{Math.round(d.confidence * 100)}%</span>
                        </div>
                      </td>
                    </tr>
                  ))}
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
