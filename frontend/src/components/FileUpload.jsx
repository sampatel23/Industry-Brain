/**
 * FileUpload — drag-and-drop file upload area.
 */
import { useState, useRef } from 'react';
import { Upload, File } from 'lucide-react';

export default function FileUpload({ accept, label, onFile }) {
  const [dragging, setDragging] = useState(false);
  const [fileName, setFileName] = useState('');
  const inputRef = useRef(null);

  const handleFile = (file) => {
    if (!file) return;
    setFileName(file.name);
    onFile(file);
  };

  return (
    <div
      className={`
        relative rounded-xl border-2 border-dashed p-8 text-center cursor-pointer
        transition-all duration-200
        ${dragging
          ? 'border-accent-blue bg-accent-blue/5'
          : 'border-border hover:border-border-light hover:bg-bg-hover/30'
        }
      `}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => { e.preventDefault(); setDragging(false); handleFile(e.dataTransfer.files[0]); }}
      onClick={() => inputRef.current?.click()}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        className="hidden"
        onChange={(e) => handleFile(e.target.files[0])}
      />

      {fileName ? (
        <div className="flex flex-col items-center gap-2 animate-fade-in">
          <File className="w-8 h-8 text-accent-green" />
          <p className="text-sm text-text-primary font-medium">{fileName}</p>
          <p className="text-xs text-text-muted">Click to change file</p>
        </div>
      ) : (
        <div className="flex flex-col items-center gap-2">
          <Upload className="w-8 h-8 text-text-muted" />
          <p className="text-sm text-text-secondary">{label || 'Drop a file here or click to browse'}</p>
          <p className="text-xs text-text-muted">{accept || 'Any file'}</p>
        </div>
      )}
    </div>
  );
}
