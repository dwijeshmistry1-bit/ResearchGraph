import { useCallback, useEffect, useMemo, useState } from "react";
import { ReactFlowProvider } from "@xyflow/react";
import { api } from "./api/client";
import { Toolbar } from "./features/canvas/Toolbar";
import { ResearchCanvas } from "./features/canvas/ResearchCanvas";
import { NodeInspector } from "./features/canvas/NodeInspector";
import { DiscoveryPanel } from "./features/discovery/DiscoveryPanel";

const ALL_TYPES = ["question", "paper", "concept", "note", "insight", "cluster"];

export default function App() {
  const [workspaces, setWorkspaces] = useState([]);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState(null);
  const [nodes, setNodes] = useState([]);
  const [edges, setEdges] = useState([]);
  const [activeFilters, setActiveFilters] = useState(ALL_TYPES);
  const [selectedNodeId, setSelectedNodeId] = useState(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [discoveryOpen, setDiscoveryOpen] = useState(false);
  const [discoveryInitialQuery, setDiscoveryInitialQuery] = useState("");
  const [linkedQuestionNode, setLinkedQuestionNode] = useState(null);
  const [toast, setToast] = useState("");

  const showToast = useCallback((msg) => {
    setToast(msg);
    setTimeout(() => setToast((curr) => (curr === msg ? "" : curr)), 3200);
  }, []);

  const loadCanvas = useCallback(async (wsId) => {
    const state = await api.getCanvas(wsId);
    setNodes(state.nodes);
    setEdges(state.edges);
  }, []);

  useEffect(() => {
    api
      .listWorkspaces()
      .then((list) => {
        setWorkspaces(list);
        if (list.length > 0) {
          setActiveWorkspaceId(list[0].id);
          return loadCanvas(list[0].id);
        }
      })
      .catch((err) => showToast(err.message));
  }, [loadCanvas, showToast]);

  const handleSelectWorkspace = async (wsId) => {
    setActiveWorkspaceId(wsId);
    setSelectedNodeId(null);
    setSelectedEdgeId(null);
    try {
      await loadCanvas(wsId);
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleCreateWorkspace = async () => {
    const name = window.prompt("Workspace name:");
    if (!name || !name.trim()) return;
    try {
      const ws = await api.createWorkspace({ name: name.trim() });
      setWorkspaces((prev) => [ws, ...prev]);
      setActiveWorkspaceId(ws.id);
      setNodes([]);
      setEdges([]);
      setSelectedNodeId(null);
      setSelectedEdgeId(null);
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleAddNode = async (nodeType) => {
    if (!activeWorkspaceId) return;
    const defaultLabel = nodeType.charAt(0).toUpperCase() + nodeType.slice(1);
    const title = window.prompt(`Enter ${defaultLabel} title:`);
    if (!title || !title.trim()) return;

    const offset = (nodes.length % 6) * 35;
    try {
      const created = await api.createNode(activeWorkspaceId, {
        node_type: nodeType,
        title: title.trim(),
        content: { body: "" },
        pos_x: 140 + offset,
        pos_y: 120 + offset,
      });
      setNodes((prev) => [...prev, created]);
      setSelectedNodeId(created.id);
      setSelectedEdgeId(null);
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleUploadFiles = async (files, baseX = 260, baseY = 180) => {
    if (!activeWorkspaceId) return;
    setUploading(true);
    try {
      for (let i = 0; i < files.length; i += 1) {
        const res = await api.uploadPdf(
          activeWorkspaceId,
          files[i],
          baseX + i * 45,
          baseY + i * 35
        );
        setNodes((prev) => {
          const exists = prev.some((n) => n.id === res.node.id);
          return exists ? prev : [...prev, res.node];
        });
        showToast(
          res.deduplicated
            ? `Already in workspace: ${res.paper.title}`
            : `Parsed & added: ${res.paper.title}`
        );
      }
    } catch (err) {
      showToast(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleMoveNode = async (nodeId, x, y) => {
    setNodes((prev) =>
      prev.map((n) => (n.id === nodeId ? { ...n, pos_x: x, pos_y: y } : n))
    );
    try {
      await api.updateNode(nodeId, { pos_x: x, pos_y: y });
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleSaveNode = async (nodeId, payload) => {
    try {
      const updated = await api.updateNode(nodeId, payload);
      setNodes((prev) => prev.map((n) => (n.id === nodeId ? updated : n)));
      showToast("Node updated");
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleDeleteNode = async (nodeId) => {
    try {
      await api.deleteNode(nodeId);
      setNodes((prev) => prev.filter((n) => n.id !== nodeId));
      setEdges((prev) =>
        prev.filter((e) => e.source_node_id !== nodeId && e.target_node_id !== nodeId)
      );
      setSelectedNodeId(null);
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleConnectNodes = async (sourceId, targetId) => {
    if (!activeWorkspaceId) return;
    try {
      const created = await api.createEdge(activeWorkspaceId, {
        source_node_id: sourceId,
        target_node_id: targetId,
        relation_type: "related_to",
      });
      setEdges((prev) => [...prev, created]);
      setSelectedEdgeId(created.id);
      setSelectedNodeId(null);
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleSaveEdge = async (edgeId, payload) => {
    try {
      const updated = await api.updateEdge(edgeId, payload);
      setEdges((prev) => prev.map((e) => (e.id === edgeId ? updated : e)));
      showToast("Connection updated");
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleDeleteEdge = async (edgeId) => {
    try {
      await api.deleteEdge(edgeId);
      setEdges((prev) => prev.filter((e) => e.id !== edgeId));
      setSelectedEdgeId(null);
    } catch (err) {
      showToast(err.message);
    }
  };

  const handleDiscoveredImport = (res) => {
    const newNodes = res.imported.map((item) => item.node);
    const newEdges = res.edges_created || [];

    setNodes((prev) => {
      const seen = new Set(prev.map((n) => n.id));
      const merged = [...prev];
      for (const n of newNodes) {
        if (!seen.has(n.id)) {
          merged.push(n);
          seen.add(n.id);
        }
      }
      return merged;
    });

    if (newEdges.length > 0) {
      setEdges((prev) => {
        const seen = new Set(prev.map((e) => e.id));
        return [...prev, ...newEdges.filter((e) => !seen.has(e.id))];
      });
    }

    const pdfCount = res.imported.filter((i) => i.pdf_fetched).length;
    const warnings = res.imported.filter((i) => i.warning).length;
    showToast(
      `Added ${res.imported.length} paper(s) to canvas` +
        (pdfCount ? ` (${pdfCount} full-text PDF)` : "") +
        (warnings ? ` · ${warnings} abstract fallback` : "")
    );
  };

  const handleToggleFilter = (type) => {
    setActiveFilters((prev) =>
      prev.includes(type) ? prev.filter((t) => t !== type) : [...prev, type]
    );
  };

  const selectedNode = useMemo(() => {
    if (!selectedNodeId) return null;
    const found = nodes.find((n) => n.id === selectedNodeId);
    if (!found) return null;
    return {
      id: found.id,
      data: {
        nodeType: found.node_type,
        title: found.title,
        content: found.content,
        refId: found.ref_id,
        pinned: found.pinned,
      },
    };
  }, [nodes, selectedNodeId]);

  const selectedEdge = useMemo(() => {
    if (!selectedEdgeId) return null;
    const found = edges.find((e) => e.id === selectedEdgeId);
    if (!found) return null;
    return { id: found.id, data: found };
  }, [edges, selectedEdgeId]);

  return (
    <div className="app-shell">
      <Toolbar
        workspaces={workspaces}
        activeWorkspaceId={activeWorkspaceId}
        onSelectWorkspace={handleSelectWorkspace}
        onCreateWorkspace={handleCreateWorkspace}
        onAddNode={handleAddNode}
        onUploadFiles={(files) => handleUploadFiles(files)}
        onToggleDiscovery={() => setDiscoveryOpen((v) => !v)}
        discoveryOpen={discoveryOpen}
        activeFilters={activeFilters}
        onToggleFilter={handleToggleFilter}
        uploading={uploading}
        nodeCount={nodes.length}
        edgeCount={edges.length}
      />

      <div className="workspace-body">
        <DiscoveryPanel
          isOpen={discoveryOpen}
          workspaceId={activeWorkspaceId}
          initialQuery={discoveryInitialQuery}
          linkedQuestionNode={linkedQuestionNode}
          onClearLinkedQuestion={() => setLinkedQuestionNode(null)}
          onClose={() => setDiscoveryOpen(false)}
          onImported={handleDiscoveredImport}
          onNotify={showToast}
        />

        <ReactFlowProvider>
          <ResearchCanvas
            rawNodes={nodes}
            rawEdges={edges}
            activeFilters={activeFilters}
            selectedNodeId={selectedNodeId}
            selectedEdgeId={selectedEdgeId}
            onSelectNode={(id) => {
              setSelectedNodeId(id);
              setSelectedEdgeId(null);
            }}
            onSelectEdge={(id) => {
              setSelectedEdgeId(id);
              setSelectedNodeId(null);
            }}
            onClearSelection={() => {
              setSelectedNodeId(null);
              setSelectedEdgeId(null);
            }}
            onMoveNode={handleMoveNode}
            onConnectNodes={handleConnectNodes}
            onDropPdfFiles={handleUploadFiles}
            onQuickStartQuestion={() => handleAddNode("question")}
            onOpenDiscovery={() => setDiscoveryOpen(true)}
          />
        </ReactFlowProvider>

        <NodeInspector
          selectedNode={selectedNode}
          selectedEdge={selectedEdge}
          onClose={() => {
            setSelectedNodeId(null);
            setSelectedEdgeId(null);
          }}
          onSaveNode={handleSaveNode}
          onDeleteNode={handleDeleteNode}
          onSaveEdge={handleSaveEdge}
          onDeleteEdge={handleDeleteEdge}
          onDiscoverFromQuestion={(qNode) => {
            setLinkedQuestionNode(qNode);
            setDiscoveryInitialQuery(qNode.title);
            setDiscoveryOpen(true);
          }}
          onPaperUpdated={(updatedPaper) => {
            setNodes((prev) =>
              prev.map((n) =>
                n.node_type === "paper" && n.ref_id === updatedPaper.id
                  ? {
                      ...n,
                      content: {
                        ...n.content,
                        analysis_depth: updatedPaper.analysis_depth,
                        page_count: updatedPaper.page_count,
                        analyzed: Boolean(updatedPaper.extraction),
                        analysis_mode: updatedPaper.extraction?.mode || null,
                      },
                    }
                  : n
              )
            );
          }}
          onNotify={showToast}
        />

        {toast && <div className="status-toast">{toast}</div>}
      </div>
    </div>
  );
}
