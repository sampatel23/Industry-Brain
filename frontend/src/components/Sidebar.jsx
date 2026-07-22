import { NavLink, useNavigate } from 'react-router-dom';
import { MessageSquare, FileText, ScanLine, Settings, ChevronLeft, ChevronRight, Brain, ChevronDown, Plus, Check, BarChart3, Network } from 'lucide-react';
import { useState, useEffect, useRef } from 'react';
import useAppStore from '../store/useAppStore';

const NAV_ITEMS = [
  { to: '/chat', icon: MessageSquare, label: 'Chat' },
  { to: '/documents', icon: FileText, label: 'Documents' },
  { to: '/detect', icon: ScanLine, label: 'Detect' },
  { to: '/analytics', icon: BarChart3, label: 'Analytics' },
  { to: '/graph', icon: Network, label: 'Graph' },
  { to: '/settings', icon: Settings, label: 'Settings' },
];

export default function Sidebar() {
  const collapsed = useAppStore((s) => s.sidebarCollapsed);
  const toggle = useAppStore((s) => s.toggleSidebar);
  const workspaceName = useAppStore((s) => s.workspaceName);
  const workspaceId = useAppStore((s) => s.workspaceId);
  const setWorkspace = useAppStore((s) => s.setWorkspace);
  const workspaces = useAppStore((s) => s.workspaces);
  const fetchWorkspaces = useAppStore((s) => s.fetchWorkspaces);
  const navigate = useNavigate();

  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [isCreating, setIsCreating] = useState(false);
  const [newWsName, setNewWsName] = useState('');
  const dropdownRef = useRef(null);

  useEffect(() => {
    fetchWorkspaces();
  }, [fetchWorkspaces]);

  useEffect(() => {
    function handleClickOutside(event) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target)) {
        setDropdownOpen(false);
        setIsCreating(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleCreateWorkspace = async (e) => {
    e.preventDefault();
    if (!newWsName.trim()) return;
    
    try {
      const res = await fetch('http://localhost:8000/workspace', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: newWsName.trim() })
      });
      if (res.ok) {
        const data = await res.json();
        await fetchWorkspaces();
        setWorkspace(data.workspace_id, data.name);
        setDropdownOpen(false);
        setIsCreating(false);
        setNewWsName('');
        navigate('/chat');
      }
    } catch (err) {
      console.error(err);
    }
  };

  return (
    <aside
      className={`
        flex flex-col h-full border-r border-border bg-bg-secondary
        transition-all duration-300 ease-in-out relative z-50
        ${collapsed ? 'w-[68px]' : 'w-[240px]'}
      `}
    >
      {/* Workspace Switcher / Logo Area */}
      <div className="relative px-3 py-4 border-b border-border shrink-0" ref={dropdownRef}>
        <button 
          onClick={() => !collapsed && setDropdownOpen(!dropdownOpen)}
          className={`flex items-center gap-3 w-full p-2 rounded-lg transition-colors
            ${!collapsed ? 'hover:bg-bg-hover' : ''}
          `}
        >
          <div className="w-8 h-8 rounded-lg bg-accent-blue/15 flex items-center justify-center shrink-0">
            <Brain className="w-4 h-4 text-accent-blue" />
          </div>
          {!collapsed && (
            <div className="flex-1 text-left min-w-0">
              <p className="text-xs text-text-muted font-medium uppercase tracking-wider">Workspace</p>
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-text-primary truncate">
                  {workspaceName || 'Select Workspace'}
                </span>
                <ChevronDown className={`w-3.5 h-3.5 text-text-muted transition-transform duration-200 ${dropdownOpen ? 'rotate-180' : ''}`} />
              </div>
            </div>
          )}
        </button>

        {/* Dropdown Menu */}
        {dropdownOpen && !collapsed && (
          <div className="absolute top-[calc(100%-8px)] left-3 right-3 bg-bg-hover border border-border rounded-lg shadow-xl overflow-hidden animate-fade-in z-50">
            <div className="max-h-48 overflow-y-auto p-1 scrollbar-custom">
              {workspaces.map(ws => (
                <button
                  key={ws.id}
                  onClick={() => {
                    setWorkspace(ws.id, ws.name);
                    setDropdownOpen(false);
                  }}
                  className={`flex items-center justify-between w-full p-2 rounded-md text-sm transition-colors
                    ${workspaceId === ws.id ? 'bg-accent-blue/10 text-accent-blue' : 'text-text-secondary hover:bg-bg-secondary hover:text-text-primary'}
                  `}
                >
                  <span className="truncate pr-2">{ws.name}</span>
                  {workspaceId === ws.id && <Check className="w-3.5 h-3.5 shrink-0" />}
                </button>
              ))}
              {workspaces.length === 0 && (
                <div className="p-2 text-sm text-text-muted italic">No workspaces found</div>
              )}
            </div>
            <div className="p-1 border-t border-border bg-bg-primary">
              {!isCreating ? (
                <button 
                  onClick={() => setIsCreating(true)}
                  className="flex items-center gap-2 w-full p-2 rounded-md text-sm text-text-secondary hover:bg-bg-secondary hover:text-text-primary transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  New Workspace
                </button>
              ) : (
                <form onSubmit={handleCreateWorkspace} className="flex gap-2 p-1">
                  <input
                    type="text"
                    autoFocus
                    value={newWsName}
                    onChange={(e) => setNewWsName(e.target.value)}
                    placeholder="Workspace name..."
                    className="flex-1 bg-bg-secondary text-sm text-text-primary border border-border rounded px-2 py-1.5 focus:outline-none focus:border-accent-blue transition-colors placeholder:text-text-muted min-w-0"
                  />
                  <button 
                    type="submit"
                    disabled={!newWsName.trim()}
                    className="bg-accent-blue hover:bg-accent-blue-hover text-white px-2.5 rounded text-xs font-medium transition-colors disabled:opacity-50"
                  >
                    Add
                  </button>
                </form>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Navigation */}
      <nav className="flex-1 py-4 px-3 space-y-1.5">
        {NAV_ITEMS.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) => `
              flex items-center gap-3 px-3 py-3 rounded-lg text-base font-medium
              transition-all duration-200
              ${isActive
                ? 'bg-accent-blue/15 text-accent-blue shadow-[0_0_12px_rgba(59,130,246,0.15)] nav-active-bar'
                : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary'
              }
            `}
          >
            <Icon className="w-5 h-5 shrink-0" />
            {!collapsed && (
              <span className="animate-fade-in whitespace-nowrap">{label}</span>
            )}
          </NavLink>
        ))}
      </nav>

      {/* Collapse toggle */}
      <button
        onClick={toggle}
        className="flex items-center justify-center h-10 border-t border-border
                   text-text-muted hover:text-text-primary transition-colors shrink-0"
        aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
      >
        {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
      </button>
    </aside>
  );
}
