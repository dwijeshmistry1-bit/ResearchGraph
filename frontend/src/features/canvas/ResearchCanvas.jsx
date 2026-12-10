import { useCallback, useMemo, useState } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  useReactFlow,
} from "@xyflow/react";
import { nodeTypes } from "./CustomNodes";
import { edgeTypes } from "./CustomEdge";

export function ResearchCanvas({
  rawNodes,
  rawEdges,
  activeFilters,
  selectedNodeId,
  selectedEdgeId,
  onSelectNode,
  onSelectEdge,
  onClearSelection,
  onMoveNode,
  onConnectNodes,
  onDropPdfFiles,
  onQuickStartQuestion,
  onOpenDiscovery,
}) {
  const { screenToFlowPosition } = useReactFlow();
  const [isDraggingFile, setIsDraggingFile] = useState(false);

  const visibleNodes = useMemo(
    () =>
      rawNodes
        .filter((n) => activeFilters.includes(n.node_type))
        .map((n) => ({
          id: n.id,
          type: "researchNode",
          position: { x: n.pos_x, y: n.pos_y },
          selected: n.id === selectedNodeId,
          data: {
            nodeType: n.node_type,
            title: n.title,
            content: n.content,
            refId: n.ref_id,
            pinned: n.pinned,
          },
        })),
    [rawNodes, activeFilters, selectedNodeId]
  );

  const visibleNodeIds = useMemo(
    () => new Set(visibleNodes.map((n) => n.id)),
    [visibleNodes]
  );

  const visibleEdges = useMemo(
    () =>
      rawEdges
        .filter((e) => visibleNodeIds.has(e.source_node_id) && visibleNodeIds.has(e.target_node_id))
        .map((e) => ({
          id: e.id,
          source: e.source_node_id,
          target: e.target_node_id,
          type: "researchEdge",
          selected: e.id === selectedEdgeId,
          data: {
            relation_type: e.relation_type,
            evidence_text: e.evidence_text,
            source_reference: e.source_reference,
            confidence: e.confidence,
          },
        })),
    [rawEdges, visibleNodeIds, selectedEdgeId]
  );

  const handleDragOver = useCallback((event) => {
    event.preventDefault();
    if (event.dataTransfer.types.includes("Files")) {
      setIsDraggingFile(true);
    }
  }, []);

  const handleDragLeave = useCallback(() => {
    setIsDraggingFile(false);
  }, []);

  const handleDrop = useCallback(
    (event) => {
      event.preventDefault();
      setIsDraggingFile(false);
      const files = Array.from(event.dataTransfer.files || []).filter((f) =>
        f.name.toLowerCase().endsWith(".pdf")
      );
      if (files.length === 0) return;
      const pos = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      onDropPdfFiles(files, pos.x, pos.y);
    },
    [screenToFlowPosition, onDropPdfFiles]
  );

  return (
    <div
      className="canvas-container"
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      {isDraggingFile && <div className="drop-overlay">Drop PDF to parse & add to canvas</div>}

      {rawNodes.length === 0 && (
        <div className="empty-overlay">
          <div className="empty-card">
            <h3 style={{ margin: "0 0 8px 0", fontSize: 16 }}>Start Your Research Canvas</h3>
            <p style={{ margin: "0 0 14px 0", color: "var(--text-muted)", lineHeight: 1.5 }}>
              Begin with a research question, concept, or note—or drag and drop PDF papers
              directly onto this canvas.
            </p>
            <div className="toolbar-group" style={{ justifyContent: "center" }}>
              <button className="btn btn-primary" onClick={onOpenDiscovery}>
                Discover Papers
              </button>
              <button className="btn" onClick={onQuickStartQuestion}>
                + Add Research Question
              </button>
            </div>
          </div>
        </div>
      )}

      <ReactFlow
        nodes={visibleNodes}
        edges={visibleEdges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onlyRenderVisibleElements
        fitView
        onNodeClick={(_, node) => onSelectNode(node.id)}
        onEdgeClick={(_, edge) => onSelectEdge(edge.id)}
        onPaneClick={onClearSelection}
        onNodeDragStop={(_, node) => onMoveNode(node.id, node.position.x, node.position.y)}
        onConnect={(connection) => {
          if (connection.source && connection.target) {
            onConnectNodes(connection.source, connection.target);
          }
        }}
      >
        <Background color="#334155" gap={22} />
        <Controls />
        <MiniMap
          pannable
          zoomable
          style={{ background: "#1e293b", border: "1px solid #334155" }}
          nodeColor="#38bdf8"
        />
      </ReactFlow>
    </div>
  );
}
