import { BaseEdge, EdgeLabelRenderer, getBezierPath } from "@xyflow/react";

const RELATION_COLORS = {
  supports: "#34d399",
  contradicts: "#ef4444",
  extends: "#38bdf8",
  answers: "#f59e0b",
  mentions: "#a78bfa",
  uses_method: "#818cf8",
  related_to: "#64748b",
};

export function ResearchEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
  selected,
  markerEnd,
}) {
  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const relation = data?.relation_type || "related_to";
  const color = RELATION_COLORS[relation] || "#64748b";
  const confidence = data?.confidence;
  const hasEvidence = Boolean(data?.evidence_text);

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          stroke: selected ? "#38bdf8" : color,
          strokeWidth: selected ? 2.5 : 1.75,
        }}
      />
      <EdgeLabelRenderer>
        <div
          style={{
            position: "absolute",
            transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
            pointerEvents: "all",
          }}
          className="nodrag nopan"
        >
          <span className={`edge-pill ${selected ? "selected" : ""}`}>
            <span style={{ color }}>{relation.replace("_", " ")}</span>
            {confidence != null && (
              <span style={{ color: "#94a3b8" }}>{Math.round(confidence * 100)}%</span>
            )}
            {hasEvidence && <span title="Evidence attached">•</span>}
          </span>
        </div>
      </EdgeLabelRenderer>
    </>
  );
}

export const edgeTypes = {
  researchEdge: ResearchEdge,
};
