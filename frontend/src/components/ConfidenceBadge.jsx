/**
 * ConfidenceBadge — color-coded confidence score indicator.
 */
export default function ConfidenceBadge({ score }) {
  const pct = Math.round(score * 100);
  let color, bg;

  if (pct >= 80) {
    color = 'text-accent-green';
    bg = 'bg-accent-green/15';
  } else if (pct >= 50) {
    color = 'text-accent-amber';
    bg = 'bg-accent-amber/15';
  } else {
    color = 'text-accent-red';
    bg = 'bg-accent-red/15';
  }

  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${bg} ${color}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${color.replace('text-', 'bg-')}`} />
      {pct}% confident
    </span>
  );
}
