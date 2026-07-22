/**
 * SettingsPage — workspace configuration and health check.
 */
import { useState, useEffect } from 'react';
import { Settings, Plus, Activity, CheckCircle, XCircle } from 'lucide-react';
import useAppStore from '../store/useAppStore';
import { createWorkspace, checkHealth } from '../api/client';

export default function SettingsPage() {
  const workspaceId = useAppStore((s) => s.workspaceId);
  const workspaceName = useAppStore((s) => s.workspaceName);
  const setWorkspace = useAppStore((s) => s.setWorkspace);

  const [name, setName] = useState('');
  const [industry, setIndustry] = useState('');
  const [creating, setCreating] = useState(false);
  const [health, setHealth] = useState(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  // Check health on mount
  useEffect(() => {
    checkHealth()
      .then(() => setHealth('ok'))
      .catch(() => setHealth('down'));
  }, []);

  const handleCreate = async () => {
    if (!name.trim()) return;
    setCreating(true);
    setError('');
    try {
      const res = await createWorkspace(name, industry || null);
      setWorkspace(res.workspace_id, res.name);
      setSuccess(`Workspace "${res.name}" created!`);
      setName('');
      setIndustry('');
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-2xl mx-auto p-8 space-y-8">
        {/* Header */}
        <div>
          <h1 className="text-xl font-semibold text-text-primary flex items-center gap-2">
            <Settings className="w-5 h-5 text-text-muted" /> Settings
          </h1>
          <p className="text-sm text-text-secondary mt-1">Workspace configuration and system status</p>
        </div>

        {/* API Health */}
        <div className="rounded-xl bg-bg-card border border-border p-5">
          <h2 className="text-sm font-medium text-text-primary flex items-center gap-2 mb-3">
            <Activity className="w-4 h-4 text-text-muted" /> API Status
          </h2>
          <div className="flex items-center gap-2">
            {health === 'ok' ? (
              <>
                <CheckCircle className="w-5 h-5 text-accent-green" />
                <span className="text-sm text-accent-green font-medium">Backend connected</span>
                <span className="text-xs text-text-muted ml-2">http://127.0.0.1:8000</span>
              </>
            ) : health === 'down' ? (
              <>
                <XCircle className="w-5 h-5 text-accent-red" />
                <span className="text-sm text-accent-red font-medium">Backend unreachable</span>
              </>
            ) : (
              <span className="text-sm text-text-muted">Checking...</span>
            )}
          </div>
        </div>

        {/* Current Workspace */}
        {workspaceId && (
          <div className="rounded-xl bg-bg-card border border-border p-5 animate-fade-in">
            <h2 className="text-sm font-medium text-text-primary mb-3">Active Workspace</h2>
            <div className="space-y-2">
              <div className="flex items-center gap-3">
                <span className="text-xs text-text-muted w-20">Name</span>
                <span className="text-sm text-text-primary font-medium">{workspaceName}</span>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-xs text-text-muted w-20">ID</span>
                <code className="text-xs text-accent-cyan bg-bg-input px-2 py-1 rounded font-mono">{workspaceId}</code>
              </div>
            </div>
          </div>
        )}

        {/* Create Workspace */}
        <div className="rounded-xl bg-bg-card border border-border p-5">
          <h2 className="text-sm font-medium text-text-primary flex items-center gap-2 mb-4">
            <Plus className="w-4 h-4 text-text-muted" /> Create New Workspace
          </h2>

          {error && (
            <div className="px-3 py-2 rounded-lg bg-accent-red/10 border border-accent-red/20 text-xs text-accent-red mb-4">
              {error}
            </div>
          )}
          {success && (
            <div className="px-3 py-2 rounded-lg bg-accent-green/10 border border-accent-green/20 text-xs text-accent-green mb-4 animate-fade-in">
              {success}
            </div>
          )}

          <div className="space-y-4">
            <div>
              <label className="block text-xs text-text-muted mb-1.5">Plant / Workspace Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Refinery Unit 5"
                className="w-full px-4 py-2.5 rounded-lg bg-bg-input border border-border
                           text-sm text-text-primary placeholder:text-text-muted
                           focus:outline-none focus:border-accent-blue focus:ring-1 focus:ring-accent-blue/30
                           transition-all"
              />
            </div>
            <div>
              <label className="block text-xs text-text-muted mb-1.5">Industry Type (optional)</label>
              <input
                type="text"
                value={industry}
                onChange={(e) => setIndustry(e.target.value)}
                placeholder="e.g. Oil & Gas, Chemical, Power"
                className="w-full px-4 py-2.5 rounded-lg bg-bg-input border border-border
                           text-sm text-text-primary placeholder:text-text-muted
                           focus:outline-none focus:border-accent-blue focus:ring-1 focus:ring-accent-blue/30
                           transition-all"
              />
            </div>
            <button
              onClick={handleCreate}
              disabled={creating || !name.trim()}
              className="w-full py-2.5 rounded-lg bg-accent-blue text-white text-sm font-medium
                         hover:bg-accent-blue-hover transition-colors disabled:opacity-40
                         shadow-[0_0_15px_rgba(59,130,246,0.2)]"
            >
              {creating ? 'Creating...' : 'Create Workspace'}
            </button>
          </div>
        </div>

        {/* Quick Set Workspace */}
        <div className="rounded-xl bg-bg-card border border-border p-5">
          <h2 className="text-sm font-medium text-text-primary mb-4">Quick Set Workspace ID</h2>
          <p className="text-xs text-text-muted mb-3">
            If you already have a workspace ID from earlier, paste it here:
          </p>
          <div className="flex gap-2">
            <input
              type="text"
              placeholder="Paste workspace UUID"
              className="flex-1 px-4 py-2.5 rounded-lg bg-bg-input border border-border
                         text-sm text-text-primary placeholder:text-text-muted font-mono
                         focus:outline-none focus:border-accent-blue focus:ring-1 focus:ring-accent-blue/30
                         transition-all"
              onKeyDown={(e) => {
                if (e.key === 'Enter' && e.target.value.trim()) {
                  setWorkspace(e.target.value.trim(), 'Custom Workspace');
                  setSuccess('Workspace ID set!');
                }
              }}
            />
            <button
              onClick={(e) => {
                const input = e.target.closest('div').querySelector('input');
                if (input.value.trim()) {
                  setWorkspace(input.value.trim(), 'Custom Workspace');
                  setSuccess('Workspace ID set!');
                }
              }}
              className="px-4 py-2.5 rounded-lg bg-bg-hover border border-border text-sm text-text-secondary
                         hover:text-text-primary transition-colors"
            >
              Set
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
