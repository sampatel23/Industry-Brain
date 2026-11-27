/**
 * DocumentsPage — document management with upload and status tracking.
 */
import { useState, useEffect } from 'react';
import { FileText, RefreshCw, Upload } from 'lucide-react';
import FileUpload from '../components/FileUpload';
import StatusChip from '../components/StatusChip';
import useAppStore from '../store/useAppStore';
import { listDocuments, ingestPDF, ingestCSV, syncGraph } from '../api/client';

const DOC_TYPES = ['OEM', 'SOP', 'PID', 'FACTORIES_ACT', 'MAINTENANCE'];

export default function DocumentsPage() {
  const workspaceId = useAppStore((s) => s.workspaceId);
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [selectedType, setSelectedType] = useState('SOP');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const fetchDocs = async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await listDocuments(workspaceId);
      setDocuments(res.documents || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchDocs(); }, [workspaceId]);

  const hasCompletedPID = documents.some(
    (d) => d.document_type === 'PID' && d.processing_status === 'completed'
  );

  useEffect(() => {
    if (hasCompletedPID && selectedType === 'PID') {
      setSelectedType('SOP');
    }
  }, [hasCompletedPID, selectedType]);

  const handlePDFUpload = async (file) => {
    if (!workspaceId) { setError('Set a workspace first'); return; }
    setUploading(true);
    setError('');
    setSuccess('');
    try {
      const res = await ingestPDF(workspaceId, selectedType, file);
      if (res?.status === 'reused_global') {
        setSuccess(`${file.name} matches the shared global Factories Act already stored in the system — enabled instantly for all workspaces.`);
      } else if (res?.status === 'skipped_duplicate') {
        setSuccess(`${file.name} is already ingested in this workspace (identical content) — skipped duplicate indexing.`);
      } else if (res?.is_global) {
        setSuccess(`${file.name} ingested globally and automatically shared across all workspaces!`);
      } else {
        setSuccess(`${file.name} ingested successfully!`);
      }
      fetchDocs();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleCSVUpload = async (file) => {
    if (!workspaceId) { setError('Set a workspace first'); return; }
    setUploading(true);
    setError('');
    setSuccess('');
    try {
      const res = await ingestCSV(workspaceId, file);
      if (res?.status === 'skipped_duplicate') {
        setSuccess(`${file.name} is already ingested in this workspace (identical content) — skipped duplicate indexing.`);
      } else {
        setSuccess(`${file.name} ingested successfully!`);
      }
      fetchDocs();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleSync = async () => {
    if (!workspaceId) return;
    setSyncing(true);
    setError('');
    try {
      await syncGraph(workspaceId);
      setSuccess('Graph sync completed!');
    } catch (err) {
      setError(err.message);
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto p-8 space-y-8">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-semibold text-text-primary">Documents</h1>
            <p className="text-base text-text-secondary mt-1">Manage ingested knowledge base documents</p>
          </div>
          <button
            onClick={handleSync}
            disabled={syncing || !workspaceId}
            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-accent-blue text-white text-sm font-medium
                       hover:bg-accent-blue-hover transition-colors disabled:opacity-40"
          >
            <RefreshCw className={`w-4 h-4 ${syncing ? 'animate-spin' : ''}`} />
            Sync to Graph
          </button>
        </div>

        {/* Alerts */}
        {error && (
          <div className="px-4 py-3 rounded-lg bg-accent-red/10 border border-accent-red/20 text-sm text-accent-red animate-fade-in">
            {error}
          </div>
        )}
        {success && (
          <div className="px-4 py-3 rounded-lg bg-accent-green/10 border border-accent-green/20 text-sm text-accent-green animate-fade-in">
            {success}
          </div>
        )}

        {/* Upload Section */}
        <div className="grid grid-cols-2 gap-6 items-stretch">
          <div className="flex flex-col">
            <h2 className="text-base font-semibold text-text-primary mb-2">Upload PDF</h2>
            <div className="flex flex-wrap gap-2 mb-3">
              {DOC_TYPES.map((t) => {
                const disabledPid = t === 'PID' && hasCompletedPID;
                return (
                  <button
                    key={t}
                    disabled={disabledPid}
                    onClick={() => setSelectedType(t)}
                    title={disabledPid ? 'Only 1 P&ID per workspace is allowed right now' : undefined}
                    className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors
                      ${disabledPid
                        ? 'bg-bg-tertiary text-text-muted border border-border opacity-50 cursor-not-allowed'
                        : selectedType === t
                          ? 'bg-accent-blue/20 text-accent-blue border border-accent-blue/30'
                          : 'bg-bg-card text-text-secondary border border-border hover:border-border-light'
                      }`}
                  >
                    {disabledPid ? 'PID (1/1)' : t === 'FACTORIES_ACT' ? 'FACTORIES_ACT (Global)' : t}
                  </button>
                );
              })}
            </div>
            {selectedType === 'FACTORIES_ACT' && (
              <p className="text-xs text-accent-cyan mb-2">
                {documents.some((d) => d.document_type === 'FACTORIES_ACT' && d.processing_status === 'completed')
                  ? 'A shared Factories Act is already stored globally for all workspaces — no re-upload needed unless adding a new edition.'
                  : 'Uploaded once globally and automatically shared across all plant workspaces.'}
              </p>
            )}
            <div className="mt-auto">
              <FileUpload
                accept=".pdf"
                label="Drop a PDF here to ingest"
                onFile={handlePDFUpload}
              />
            </div>
          </div>

          <div className="flex flex-col">
            <h2 className="text-base font-semibold text-text-primary mb-2">Upload CSV</h2>
            <p className="text-sm text-text-muted mb-3">Maintenance logs with asset_tag, event_date, description columns</p>
            <div className="mt-auto">
              <FileUpload
                accept=".csv"
                label="Drop a CSV here to ingest"
                onFile={handleCSVUpload}
              />
            </div>
          </div>
        </div>

        {uploading && (
          <div className="text-sm text-accent-blue animate-pulse flex items-center gap-2">
            <Upload className="w-4 h-4 animate-bounce" /> Ingesting document...
          </div>
        )}

        {/* Documents Table */}
        <div className="rounded-xl border border-border overflow-hidden">
          <table className="w-full text-base">
            <thead>
              <tr className="bg-bg-tertiary border-b border-border">
                <th className="text-left px-4 py-3 text-text-secondary font-medium">File Name</th>
                <th className="text-left px-4 py-3 text-text-secondary font-medium">Type</th>
                <th className="text-left px-4 py-3 text-text-secondary font-medium">Status</th>
                <th className="text-left px-4 py-3 text-text-secondary font-medium">Pages</th>
                <th className="text-left px-4 py-3 text-text-secondary font-medium">Date</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={5} className="px-4 py-8 text-center text-text-muted">Loading...</td></tr>
              ) : documents.length === 0 ? (
                <tr><td colSpan={5} className="px-4 py-8 text-center text-text-muted">No documents ingested yet</td></tr>
              ) : (
                documents.map((doc) => (
                  <tr key={doc.id} className="border-b border-border/50 hover:bg-bg-hover/30 transition-colors">
                    <td className="px-4 py-3 text-text-primary flex items-center gap-2">
                      <FileText className="w-4 h-4 text-text-muted shrink-0" />
                      {doc.file_name}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1.5">
                        <span className="px-2 py-0.5 rounded text-[10px] font-medium uppercase bg-accent-purple/15 text-accent-purple">
                          {doc.document_type}
                        </span>
                        {doc.is_global && (
                          <span className="px-1.5 py-0.5 rounded text-[9px] font-medium uppercase bg-accent-cyan/15 text-accent-cyan">
                            Global
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3"><StatusChip status={doc.processing_status} /></td>
                    <td className="px-4 py-3 text-text-secondary">{doc.page_count || '—'}</td>
                    <td className="px-4 py-3 text-text-muted text-xs">
                      {doc.created_at ? new Date(doc.created_at).toLocaleDateString() : '—'}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
