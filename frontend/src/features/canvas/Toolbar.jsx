import { useRef } from "react";
import {
  Compass,
  FileUp,
  FolderPlus,
  HelpCircle,
  Lightbulb,
  Sparkles,
  StickyNote,
} from "lucide-react";

const FILTER_TYPES = ["question", "paper", "concept", "note", "insight"];

export function Toolbar({
  workspaces,
  activeWorkspaceId,
  onSelectWorkspace,
  onCreateWorkspace,
  onAddNode,
  onUploadFiles,
  onToggleDiscovery,
  discoveryOpen,
  activeFilters,
  onToggleFilter,
  uploading,
  nodeCount,
  edgeCount,
}) {
  const fileInputRef = useRef(null);

  return (
    <header className="toolbar">
      <div className="toolbar-group">
        <span className="brand">RESEARCHGRAPH</span>
        <select
          className="select-input"
          value={activeWorkspaceId || ""}
          onChange={(e) => onSelectWorkspace(e.target.value)}
        >
          {workspaces.map((ws) => (
            <option key={ws.id} value={ws.id}>
              {ws.name}
            </option>
          ))}
        </select>
        <button className="btn" onClick={onCreateWorkspace} title="New workspace">
          <FolderPlus size={14} /> New
        </button>
      </div>

      <div className="toolbar-group">
        <button className="btn" onClick={() => onAddNode("question")}>
          <HelpCircle size={14} color="#f59e0b" /> + Question
        </button>
        <button className="btn" onClick={() => onAddNode("concept")}>
          <Sparkles size={14} color="#a78bfa" /> + Concept
        </button>
        <button className="btn" onClick={() => onAddNode("note")}>
          <StickyNote size={14} color="#34d399" /> + Note
        </button>
        <button className="btn" onClick={() => onAddNode("insight")}>
          <Lightbulb size={14} color="#fb7185" /> + Insight
        </button>

        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          multiple
          hidden
          onChange={(e) => {
            if (e.target.files?.length) {
              onUploadFiles(Array.from(e.target.files));
              e.target.value = "";
            }
          }}
        />
        <button
          className={`btn ${discoveryOpen ? "btn-primary" : ""}`}
          onClick={onToggleDiscovery}
          title="Search OpenAlex, Semantic Scholar, and arXiv"
        >
          <Compass size={14} /> Discover Papers
        </button>
        <button
          className="btn btn-primary"
          disabled={uploading}
          onClick={() => fileInputRef.current?.click()}
        >
          <FileUp size={14} /> {uploading ? "Parsing PDF..." : "Upload PDF"}
        </button>
      </div>

      <div className="toolbar-group">
        {FILTER_TYPES.map((type) => (
          <button
            key={type}
            className={`filter-pill ${activeFilters.includes(type) ? "active" : ""}`}
            onClick={() => onToggleFilter(type)}
          >
            {type}
          </button>
        ))}
        <span style={{ color: "var(--text-muted)", fontSize: 11, marginLeft: 4 }}>
          {nodeCount} nodes · {edgeCount} links
        </span>
      </div>
    </header>
  );
}
