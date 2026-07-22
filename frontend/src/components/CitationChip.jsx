/**
 * CitationChip — clickable inline citation reference.
 */
import { FileText } from 'lucide-react';

export default function CitationChip({ sourceFile, pageNumber, onClick }) {
  return (
    <button
      onClick={onClick}
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px]
                 font-medium bg-accent-blue/10 text-accent-blue border border-accent-blue/20
                 hover:bg-accent-blue/20 transition-colors cursor-pointer"
      title={`${sourceFile}, Page ${pageNumber}`}
    >
      <FileText className="w-3 h-3" />
      {sourceFile?.replace(/\.[^/.]+$/, '')?.slice(0, 20)}
      {pageNumber != null && <span className="opacity-70">p.{pageNumber}</span>}
    </button>
  );
}
