const API_BASE = "/api";

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  listWorkspaces: () => request("/workspaces"),
  createWorkspace: (payload) =>
    request("/workspaces", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getCanvas: (workspaceId) => request(`/workspaces/${workspaceId}/canvas`),
  createNode: (workspaceId, payload) =>
    request(`/workspaces/${workspaceId}/nodes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateNode: (nodeId, payload) =>
    request(`/nodes/${nodeId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteNode: (nodeId) =>
    request(`/nodes/${nodeId}`, {
      method: "DELETE",
    }),
  createEdge: (workspaceId, payload) =>
    request(`/workspaces/${workspaceId}/edges`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateEdge: (edgeId, payload) =>
    request(`/edges/${edgeId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteEdge: (edgeId) =>
    request(`/edges/${edgeId}`, {
      method: "DELETE",
    }),
  uploadPdf: (workspaceId, file, posX = 240, posY = 180) => {
    const form = new FormData();
    form.append("file", file);
    form.append("pos_x", String(posX));
    form.append("pos_y", String(posY));
    return request(`/workspaces/${workspaceId}/papers/upload`, {
      method: "POST",
      body: form,
    });
  },
  getPaper: (paperId) => request(`/papers/${paperId}`),
  getPaperPdfUrl: (paperId) => `${API_BASE}/papers/${paperId}/pdf`,
  analyzePaper: (paperId, payload = { mode: "auto", force: false }) =>
    request(`/papers/${paperId}/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  fetchPaperFulltext: (paperId) =>
    request(`/papers/${paperId}/fetch-fulltext`, { method: "POST" }),
  discoverPapers: (workspaceId, payload) =>
    request(`/workspaces/${workspaceId}/discover`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getLatestDiscovery: (workspaceId) =>
    request(`/workspaces/${workspaceId}/discovery/latest`),
  importDiscoveredPapers: (runId, payload) =>
    request(`/discovery/${runId}/import`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  dismissCandidate: (candidateId) =>
    request(`/discovery/candidates/${candidateId}/dismiss`, {
      method: "POST",
    }),
};
