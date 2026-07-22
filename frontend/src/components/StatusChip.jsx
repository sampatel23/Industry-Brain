/**
 * StatusChip — processing status indicator with pulse animation.
 */

const VARIANTS = {
  pending:    { bg: 'bg-text-muted/15', text: 'text-text-muted', dot: 'bg-text-muted' },
  processing: { bg: 'bg-accent-blue/15', text: 'text-accent-blue', dot: 'bg-accent-blue', pulse: true },
  completed:  { bg: 'bg-accent-green/15', text: 'text-accent-green', dot: 'bg-accent-green' },
  failed:     { bg: 'bg-accent-red/15', text: 'text-accent-red', dot: 'bg-accent-red' },
};

export default function StatusChip({ status }) {
  const v = VARIANTS[status] || VARIANTS.pending;

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium ${v.bg} ${v.text}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${v.dot} ${v.pulse ? 'animate-pulse' : ''}`} />
      {status}
    </span>
  );
}
