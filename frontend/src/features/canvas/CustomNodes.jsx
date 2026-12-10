import { Handle, Position } from "@xyflow/react";
import {
  FileText,
  HelpCircle,
  Lightbulb,
  Layers,
  Pin,
  Sparkles,
  StickyNote,
} from "lucide-react";

const TYPE_META = {
  question: { label: "Question", color: "#f59e0b", Icon: HelpCircle },
  paper: { label: "Paper", color: "#38bdf8", Icon: FileText },
  concept: { label: "Concept", color: "#a78bfa", Icon: Sparkles },
  note: { label: "Note", color: "#34d399", Icon: StickyNote },
  insight: { label: "Insight", color: "#fb7185", Icon: Lightbulb },
  cluster: { label: "Cluster", color: "#818cf8", Icon: Layers },
};

export function ResearchNode({ data, selected }) {
  const meta = TYPE_META[data.nodeType] || TYPE_META.note;
  const Icon = meta.Icon;
  const content = data.content || {};

  let subtitle = "";
  if (data.nodeType === "paper") {
    const authors = Array.isArray(content.authors) && content.authors.length > 0
      ? content.authors.slice(0, 2).join(", ")
      : "Uploaded PDF";
    const pages = content.page_count ? `${content.page_count}p` : "";
    subtitle = [authors, pages, content.source_type].filter(Boolean).join(" · ");
  } else {
    subtitle = content.body || content.summary || "";
  }

  return (
    <div
      className={`canvas-node ${selected ? "selected" : ""}`}
      style={{ borderColor: selected ? "var(--accent)" : meta.color }}
    >
      <Handle type="target" position={Position.Left} />
      <div className="canvas-node-header">
        <span className="node-type-badge" style={{ color: meta.color }}>
          <Icon size={13} />
          {meta.label}
        </span>
        <span className="toolbar-group" style={{ gap: 4 }}>
          {data.nodeType === "paper" && content.analyzed && (
            <span className="node-status-pill" title={`Analyzed (${content.analysis_mode || "local"})`}>
              Analyzed
            </span>
          )}
          {data.pinned && <Pin size={12} color="#94a3b8" />}
        </span>
      </div>
      <div className="node-title">{data.title}</div>
      {subtitle && <div className="node-meta">{subtitle}</div>}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

export const nodeTypes = {
  researchNode: ResearchNode,
};
