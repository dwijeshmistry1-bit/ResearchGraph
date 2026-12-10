import { useEffect, useMemo, useState } from "react";
import {
  CheckSquare,
  Compass,
  ExternalLink,
  FileCheck,
  Search,
  Square,
  X,
} from "lucide-react";
import { api } from "../../api/client";

const ALL_SOURCES = [
  { id: "openalex", label: "OpenAlex" },
  { id: "semantic_scholar", label: "Semantic Scholar" },
  { id: "arxiv", label: "arXiv" },
];

export function DiscoveryPanel({
  isOpen,
  workspaceId,
  initialQuery,
  linkedQuestionNode,
  onClearLinkedQuestion,
  onClose,
  onImported,
  onNotify,
}) {
  const [query, setQuery] = useState("");
  const [sources, setSources] = useState(["openalex", "semantic_scholar", "arxiv"]);
  const [useCache, setUseCache] = useState(true);
  const [searching, setSearching] = useState(false);
  const [importing, setImporting] = useState(false);
  const [fetchOaPdf, setFetchOaPdf] = useState(true);
  const [run, setRun] = useState(null);
  const [selectedIds, setSelectedIds] = useState([]);
  const [expandedAbstracts, setExpandedAbstracts] = useState({});

  useEffect(() => {
    if (initialQuery) {
      setQuery(initialQuery);
    }
  }, [initialQuery]);

  useEffect(() => {
    if (!workspaceId || !isOpen) return;
    api
      .getLatestDiscovery(workspaceId)
      .then((latest) => {
        if (latest) {
          setRun(latest);
          if (!initialQuery) setQuery(latest.query_prompt || "");
        }
      })
      .catch(() => {});
  }, [workspaceId, isOpen, initialQuery]);

  const pendingCandidates = useMemo(
    () => (run?.candidates || []).filter((c) => c.review_status === "pending"),
    [run]
  );

  if (!isOpen) return null;

  const toggleSource = (srcId) => {
    setSources((prev) =>
      prev.includes(srcId) ? prev.filter((s) => s !== srcId) : [...prev, srcId]
    );
  };

  const handleSearch = async (e) => {
    e.preventDefault();
    if (!query.trim() || sources.length === 0) return;
    setSearching(true);
    setSelectedIds([]);
    try {
      const result = await api.discoverPapers(workspaceId, {
        query: query.trim(),
        sources,
        max_per_source: 8,
        question_node_id: linkedQuestionNode?.id || null,
        use_cache: useCache,
      });
      setRun(result);
      if (result.status === "partial") {
        onNotify("Discovery completed with partial source availability.");
      } else if (result.status === "failed") {
        onNotify("All selected sources failed or rate-limited.");
      }
    } catch (err) {
      onNotify(err.message);
    } finally {
      setSearching(false);
    }
  };

  const toggleSelect = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleDismiss = async (candidateId) => {
    try {
      await api.dismissCandidate(candidateId);
      setRun((prev) =>
        prev
          ? {
              ...prev,
              candidates: prev.candidates.map((c) =>
                c.id === candidateId ? { ...c, review_status: "dismissed" } : c
              ),
            }
          : prev
      );
      setSelectedIds((prev) => prev.filter((id) => id !== candidateId));
    } catch (err) {
      onNotify(err.message);
    }
  };

  const handleImport = async (idsToImport) => {
    if (!run || idsToImport.length === 0) return;
    setImporting(true);
    try {
      const res = await api.importDiscoveredPapers(run.id, {
        candidate_ids: idsToImport,
        fetch_oa_pdf: fetchOaPdf,
        connect_to_question: Boolean(run.question_node_id),
      });
      setRun((prev) =>
        prev
          ? {
              ...prev,
              candidates: prev.candidates.map((c) =>
                idsToImport.includes(c.id) ? { ...c, review_status: "added" } : c
              ),
            }
          : prev
      );
      setSelectedIds((prev) => prev.filter((id) => !idsToImport.includes(id)));
      onImported(res);
    } catch (err) {
      onNotify(err.message);
    } finally {
      setImporting(false);
    }
  };

  return (
    <aside className="discovery-drawer">
      <div className="inspector-header">
        <span className="toolbar-group" style={{ gap: 6 }}>
          <Compass size={16} color="var(--accent)" />
          <strong>Autonomous Discovery</strong>
        </span>
        <button className="btn" onClick={onClose} title="Close discovery panel">
          <X size={14} />
        </button>
      </div>

      <form onSubmit={handleSearch} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {linkedQuestionNode && (
          <div className="linked-banner">
            <span>
              Linked question: <strong>{linkedQuestionNode.title}</strong>
            </span>
            <button
              type="button"
              className="btn"
              style={{ padding: "2px 6px" }}
              onClick={onClearLinkedQuestion}
            >
              <X size={11} />
            </button>
          </div>
        )}

        <textarea
          className="textarea-input"
          style={{ minHeight: 62 }}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Enter a research topic or question (e.g., How do graph RAG methods reduce hallucinations?)"
        />

        <div className="toolbar-group" style={{ justifyContent: "space-between" }}>
          <div className="toolbar-group" style={{ gap: 6 }}>
            {ALL_SOURCES.map((src) => (
              <label key={src.id} className="source-toggle">
                <input
                  type="checkbox"
                  checked={sources.includes(src.id)}
                  onChange={() => toggleSource(src.id)}
                />
                {src.label}
              </label>
            ))}
          </div>
          <label className="source-toggle" title="Reuse cached API results for 24h">
            <input
              type="checkbox"
              checked={useCache}
              onChange={(e) => setUseCache(e.target.checked)}
            />
            Cache
          </label>
        </div>

        <button
          type="submit"
          className="btn btn-primary"
          disabled={searching || !query.trim() || sources.length === 0}
          style={{ justifyContent: "center" }}
        >
          <Search size={14} /> {searching ? "Searching academic sources..." : "Search Papers"}
        </button>
      </form>

      {run && (
        <>
          <div className="toolbar-group" style={{ gap: 6 }}>
            {run.source_statuses.map((s) => (
              <span
                key={s.source}
                className={`source-pill status-${s.status}`}
                title={s.message || s.status}
              >
                {s.source.replace("_", " ")}: {s.status === "cached" ? `${s.count} (cached)` : s.status === "ok" ? s.count : s.status}
              </span>
            ))}
          </div>

          <div className="toolbar-group" style={{ justifyContent: "space-between", fontSize: 11, color: "var(--text-muted)" }}>
            <span>
              {pendingCandidates.length} to review ({run.result_count} deduplicated)
            </span>
            <div className="toolbar-group" style={{ gap: 6 }}>
              <button
                type="button"
                className="btn"
                style={{ padding: "3px 7px", fontSize: 11 }}
                onClick={() => setSelectedIds(pendingCandidates.map((c) => c.id))}
                disabled={pendingCandidates.length === 0}
              >
                Select All
              </button>
              <button
                type="button"
                className="btn"
                style={{ padding: "3px 7px", fontSize: 11 }}
                onClick={() => setSelectedIds([])}
                disabled={selectedIds.length === 0}
              >
                Clear
              </button>
            </div>
          </div>

          <div className="discovery-list">
            {pendingCandidates.length === 0 && (
              <div className="chunk-card" style={{ textAlign: "center", color: "var(--text-muted)" }}>
                No pending papers in this review queue. Run a new search or inspect papers already added to the canvas.
              </div>
            )}

            {pendingCandidates.map((cand) => {
              const checked = selectedIds.includes(cand.id);
              const expanded = Boolean(expandedAbstracts[cand.id]);
              return (
                <div key={cand.id} className={`candidate-card ${checked ? "selected" : ""}`}>
                  <div className="candidate-header">
                    <button
                      type="button"
                      className="icon-check"
                      onClick={() => toggleSelect(cand.id)}
                      title="Select paper for canvas"
                    >
                      {checked ? <CheckSquare size={16} color="var(--accent)" /> : <Square size={16} color="var(--text-muted)" />}
                    </button>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="candidate-title">{cand.title}</div>
                      <div className="candidate-meta">
                        {cand.authors.slice(0, 3).join(", ") || "Unknown authors"}
                        {cand.year ? ` · ${cand.year}` : ""}
                        {cand.venue ? ` · ${cand.venue}` : ""}
                        {` · ${cand.citation_count} citations`}
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn"
                      style={{ padding: "2px 5px" }}
                      onClick={() => handleDismiss(cand.id)}
                      title="Remove irrelevant result"
                    >
                      <X size={12} />
                    </button>
                  </div>

                  <div className="toolbar-group" style={{ gap: 5, marginTop: 6 }}>
                    <span className="relevance-badge">
                      {Math.round(cand.relevance_score * 100)}% match
                    </span>
                    {cand.sources_found.map((src) => (
                      <span key={src} className="source-pill">
                        {src.replace("_", " ")}
                      </span>
                    ))}
                    {cand.oa_url && (
                      <span className="source-pill status-ok">
                        <FileCheck size={10} /> OA PDF
                      </span>
                    )}
                    {cand.landing_url && (
                      <a
                        href={cand.landing_url}
                        target="_blank"
                        rel="noreferrer"
                        className="source-pill"
                        style={{ textDecoration: "none", color: "var(--accent)" }}
                      >
                        <ExternalLink size={10} /> Source
                      </a>
                    )}
                  </div>

                  {cand.match_reasons.length > 0 && (
                    <div className="match-reasons">{cand.match_reasons.join(" · ")}</div>
                  )}

                  <div className="candidate-abstract">
                    {cand.raw_abstract ? (
                      <>
                        {expanded || cand.raw_abstract.length <= 210
                          ? cand.raw_abstract
                          : `${cand.raw_abstract.slice(0, 210)}...`}
                        {cand.raw_abstract.length > 210 && (
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() =>
                              setExpandedAbstracts((prev) => ({
                                ...prev,
                                [cand.id]: !expanded,
                              }))
                            }
                          >
                            {expanded ? "Show less" : "Read abstract"}
                          </button>
                        )}
                      </>
                    ) : (
                      <span style={{ fontStyle: "italic", color: "var(--text-muted)" }}>
                        Abstract not provided by source.
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          <div className="discovery-footer">
            <label className="source-toggle" style={{ marginBottom: 8 }}>
              <input
                type="checkbox"
                checked={fetchOaPdf}
                onChange={(e) => setFetchOaPdf(e.target.checked)}
              />
              Fetch open-access PDFs when available (fallback to abstract)
            </label>
            <div className="toolbar-group" style={{ justifyContent: "space-between" }}>
              <button
                type="button"
                className="btn btn-primary"
                disabled={importing || selectedIds.length === 0}
                onClick={() => handleImport(selectedIds)}
                style={{ flex: 1, justifyContent: "center" }}
              >
                {importing
                  ? "Adding to canvas..."
                  : `Add Selected to Canvas (${selectedIds.length})`}
              </button>
              <button
                type="button"
                className="btn"
                disabled={importing || pendingCandidates.length === 0}
                onClick={() => handleImport(pendingCandidates.map((c) => c.id))}
                title="Add all remaining pending papers"
              >
                Add All
              </button>
            </div>
          </div>
        </>
      )}
    </aside>
  );
}
