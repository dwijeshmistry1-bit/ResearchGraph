import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Compass,
  Download,
  ExternalLink,
  FlaskConical,
  Pin,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../../api/client";

const ANALYSIS_CATEGORIES = [
  { key: "methodology", label: "Methodology" },
  { key: "datasets", label: "Datasets" },
  { key: "metrics", label: "Metrics" },
  { key: "findings", label: "Findings" },
  { key: "limitations", label: "Limitations" },
];

const RELATION_OPTIONS = [
  "related_to",
  "supports",
  "contradicts",
  "extends",
  "answers",
  "mentions",
  "uses_method",
];

export function NodeInspector({
  selectedNode,
  selectedEdge,
  onClose,
  onSaveNode,
  onDeleteNode,
  onSaveEdge,
  onDeleteEdge,
  onDiscoverFromQuestion,
  onPaperUpdated,
  onNotify,
}) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [pinned, setPinned] = useState(false);
  const [paperDetail, setPaperDetail] = useState(null);
  const [loadingPaper, setLoadingPaper] = useState(false);
  const [fetchingFulltext, setFetchingFulltext] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [highlightedChunkId, setHighlightedChunkId] = useState(null);
  const [activeQuote, setActiveQuote] = useState(null);
  const chunkRefs = useRef({});

  const [relationType, setRelationType] = useState("related_to");
  const [evidenceText, setEvidenceText] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  const [confidence, setConfidence] = useState("");

  useEffect(() => {
    if (selectedNode) {
      setTitle(selectedNode.data.title || "");
      setBody(selectedNode.data.content?.body || selectedNode.data.content?.summary || "");
      setPinned(Boolean(selectedNode.data.pinned));
      setPaperDetail(null);
      setHighlightedChunkId(null);
      setActiveQuote(null);

      if (selectedNode.data.nodeType === "paper" && selectedNode.data.refId) {
        setLoadingPaper(true);
        api
          .getPaper(selectedNode.data.refId)
          .then(setPaperDetail)
          .catch(() => setPaperDetail(null))
          .finally(() => setLoadingPaper(false));
      }
    }
  }, [selectedNode]);

  useEffect(() => {
    if (selectedEdge) {
      setRelationType(selectedEdge.data?.relation_type || "related_to");
      setEvidenceText(selectedEdge.data?.evidence_text || "");
      setSourceRef(selectedEdge.data?.source_reference || "");
      setConfidence(
        selectedEdge.data?.confidence != null ? String(selectedEdge.data.confidence) : ""
      );
    }
  }, [selectedEdge]);

  if (!selectedNode && !selectedEdge) return null;

  if (selectedEdge) {
    const parsedConf =
      confidence.trim() === "" ? null : Math.max(0, Math.min(1, Number(confidence)));

    return (
      <aside className="inspector-drawer">
        <div className="inspector-header">
          <strong>Connection Details</strong>
          <button className="btn" onClick={onClose} title="Close">
            <X size={14} />
          </button>
        </div>

        <div>
          <label className="field-label">Relationship Type</label>
          <select
            className="select-input"
            style={{ width: "100%" }}
            value={relationType}
            onChange={(e) => setRelationType(e.target.value)}
          >
            {RELATION_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="field-label">Supporting Evidence / Excerpt</label>
          <textarea
            className="textarea-input"
            value={evidenceText}
            onChange={(e) => setEvidenceText(e.target.value)}
            placeholder="Quote or explanation supporting this link..."
          />
        </div>

        <div>
          <label className="field-label">Source Reference</label>
          <input
            className="text-input"
            style={{ width: "100%" }}
            value={sourceRef}
            onChange={(e) => setSourceRef(e.target.value)}
            placeholder="e.g. Smith et al. (2024), p. 4"
          />
        </div>

        <div>
          <label className="field-label">Confidence (0.0 – 1.0)</label>
          <input
            type="number"
            min="0"
            max="1"
            step="0.05"
            className="text-input"
            style={{ width: "100%" }}
            value={confidence}
            onChange={(e) => setConfidence(e.target.value)}
            placeholder="Optional (e.g. 0.85)"
          />
        </div>

        <div className="toolbar-group" style={{ justifyContent: "space-between", marginTop: 6 }}>
          <button
            className="btn btn-primary"
            onClick={() =>
              onSaveEdge(selectedEdge.id, {
                relation_type: relationType,
                evidence_text: evidenceText,
                source_reference: sourceRef,
                confidence: Number.isNaN(parsedConf) ? null : parsedConf,
              })
            }
          >
            Save Connection
          </button>
          <button className="btn btn-danger" onClick={() => onDeleteEdge(selectedEdge.id)}>
            <Trash2 size={13} /> Delete
          </button>
        </div>
      </aside>
    );
  }

  const nodeType = selectedNode.data.nodeType;
  const content = selectedNode.data.content || {};

  return (
    <aside className="inspector-drawer">
      <div className="inspector-header">
        <strong style={{ textTransform: "capitalize" }}>{nodeType} Inspector</strong>
        <button className="btn" onClick={onClose} title="Close">
          <X size={14} />
        </button>
      </div>

      <div>
        <label className="field-label">Title</label>
        <input
          className="text-input"
          style={{ width: "100%" }}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </div>

      <div>
        <label className="field-label">
          {nodeType === "paper" ? "Researcher Notes" : "Notes / Summary"}
        </label>
        <textarea
          className="textarea-input"
          value={body}
          onChange={(e) => setBody(e.target.value)}
          placeholder="Add notes, observations, or context..."
        />
      </div>

      <div className="toolbar-group" style={{ justifyContent: "space-between" }}>
        <button
          className="btn"
          onClick={() => setPinned((p) => !p)}
          title="Pin node position"
        >
          <Pin size={13} /> {pinned ? "Pinned" : "Pin Node"}
        </button>
        <div className="toolbar-group">
          <button
            className="btn btn-primary"
            onClick={() =>
              onSaveNode(selectedNode.id, {
                title: title.trim() || selectedNode.data.title,
                content: { ...content, body },
                pinned,
              })
            }
          >
            Save
          </button>
          <button className="btn btn-danger" onClick={() => onDeleteNode(selectedNode.id)}>
            <Trash2 size={13} />
          </button>
        </div>
      </div>

      {nodeType === "question" && onDiscoverFromQuestion && (
        <button
          className="btn btn-primary"
          style={{ justifyContent: "center" }}
          onClick={() =>
            onDiscoverFromQuestion({
              id: selectedNode.id,
              title: title.trim() || selectedNode.data.title,
            })
          }
        >
          <Compass size={14} /> Discover Papers for Question
        </button>
      )}

      {nodeType === "paper" && (
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 10 }}>
          <div className="toolbar-group" style={{ justifyContent: "space-between", marginBottom: 8 }}>
            <span className="field-label" style={{ marginBottom: 0 }}>
              Extracted Document
            </span>
            <div className="toolbar-group" style={{ gap: 6 }}>
              {paperDetail?.analysis_depth === "abstract_only" && paperDetail?.oa_url && (
                <button
                  className="btn"
                  disabled={fetchingFulltext}
                  onClick={async () => {
                    setFetchingFulltext(true);
                    try {
                      const updated = await api.fetchPaperFulltext(paperDetail.id);
                      setPaperDetail(updated);
                      onPaperUpdated?.(updated);
                      onNotify?.("Fetched and parsed open-access PDF.");
                    } catch (err) {
                      onNotify?.(err.message);
                    } finally {
                      setFetchingFulltext(false);
                    }
                  }}
                >
                  <Download size={12} /> {fetchingFulltext ? "Fetching..." : "Fetch Full Text"}
                </button>
              )}
              {selectedNode.data.refId && paperDetail?.analysis_depth === "full_text" && (
                <a
                  className="btn"
                  href={api.getPaperPdfUrl(selectedNode.data.refId)}
                  target="_blank"
                  rel="noreferrer"
                  style={{ textDecoration: "none" }}
                >
                  <ExternalLink size={12} /> Open PDF
                </a>
              )}
            </div>
          </div>

          {loadingPaper && <div style={{ color: "var(--text-muted)" }}>Loading parsed text...</div>}

          {paperDetail && (
            <>
              <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 8 }}>
                <div>
                  <strong>Authors:</strong>{" "}
                  {paperDetail.authors.length ? paperDetail.authors.join(", ") : "Unknown"}
                </div>
                <div>
                  <strong>Pages:</strong> {paperDetail.page_count} · <strong>Source:</strong>{" "}
                  {paperDetail.source_type} ({paperDetail.analysis_depth})
                </div>
                {(paperDetail.year || paperDetail.venue || paperDetail.citation_count > 0) && (
                  <div>
                    {[paperDetail.year, paperDetail.venue, `${paperDetail.citation_count} citations`]
                      .filter(Boolean)
                      .join(" · ")}
                  </div>
                )}
              </div>

              {paperDetail.raw_abstract && (
                <div className="chunk-card">
                  <div className="chunk-meta">Detected Abstract</div>
                  {paperDetail.raw_abstract}
                </div>
              )}

              <div className="analysis-section">
                <div className="toolbar-group" style={{ justifyContent: "space-between", marginBottom: 8 }}>
                  <span className="field-label" style={{ marginBottom: 0 }}>
                    Structured Analysis
                  </span>
                  <div className="toolbar-group" style={{ gap: 6 }}>
                    <button
                      className="btn btn-primary"
                      disabled={analyzing}
                      onClick={async () => {
                        setAnalyzing(true);
                        try {
                          const updated = await api.analyzePaper(paperDetail.id, {
                            mode: "auto",
                            force: Boolean(paperDetail.extraction),
                          });
                          setPaperDetail(updated);
                          onPaperUpdated?.(updated);
                          onNotify?.(
                            paperDetail.extraction
                              ? "Re-analyzed paper from source chunks."
                              : "Paper analysis complete — review cited sources."
                          );
                        } catch (err) {
                          onNotify?.(err.message);
                        } finally {
                          setAnalyzing(false);
                        }
                      }}
                    >
                      {paperDetail.extraction ? <RefreshCw size={12} /> : <FlaskConical size={12} />}
                      {analyzing
                        ? "Analyzing..."
                        : paperDetail.extraction
                          ? "Re-analyze"
                          : "Analyze Paper"}
                    </button>
                  </div>
                </div>

                {!paperDetail.extraction && (
                  <div className="chunk-card" style={{ color: "var(--text-muted)" }}>
                    Click <strong>Analyze Paper</strong> to extract heuristic methodology,
                    datasets, metrics, findings, and limitations with page citations.
                  </div>
                )}

                {paperDetail.extraction && (
                  <>
                    <div className="analysis-banner">
                      <AlertTriangle size={13} style={{ flexShrink: 0, marginTop: 1 }} />
                      <div>
                        <strong>
                          {paperDetail.extraction.mode === "local_heuristic"
                            ? "Heuristic suggestions (needs review)"
                            : `AI-assisted (${paperDetail.extraction.model || "BYOK LLM"}) — verify citations`}
                        </strong>
                        <div style={{ marginTop: 2 }}>{paperDetail.extraction.disclaimer}</div>
                        {paperDetail.extraction.warning && (
                          <div style={{ marginTop: 4, color: "#fcd34d" }}>
                            {paperDetail.extraction.warning}
                          </div>
                        )}
                      </div>
                    </div>

                    {activeQuote && (
                      <div className="chunk-card highlighted" style={{ marginBottom: 8 }}>
                        <div className="chunk-meta">
                          Cited Excerpt · Page {activeQuote.page_num} · {activeQuote.section_name}
                        </div>
                        “{activeQuote.quote}”
                      </div>
                    )}

                    {ANALYSIS_CATEGORIES.map(({ key, label }) => {
                      const items = paperDetail.extraction[key] || [];
                      return (
                        <div key={key} className="analysis-group">
                          <div className="analysis-group-title">{label}</div>
                          {items.length === 0 ? (
                            <div className="analysis-empty">
                              No explicit {label.toLowerCase()} evidence found in available source text.
                            </div>
                          ) : (
                            items.map((item, idx) => (
                              <div key={`${key}-${idx}`} className="analysis-item">
                                <div>{item.text}</div>
                                <div className="toolbar-group" style={{ gap: 5, marginTop: 4 }}>
                                  {(item.citations || []).map((cit, cIdx) => (
                                    <button
                                      key={`${cit.chunk_id}-${cIdx}`}
                                      type="button"
                                      className={`citation-pill ${
                                        highlightedChunkId === cit.chunk_id ? "active" : ""
                                      }`}
                                      onClick={() => {
                                        setHighlightedChunkId(cit.chunk_id);
                                        setActiveQuote(cit);
                                        const el = chunkRefs.current[cit.chunk_id];
                                        if (el) {
                                          el.scrollIntoView({ behavior: "smooth", block: "nearest" });
                                        }
                                      }}
                                      title={`Inspect source chunk on page ${cit.page_num}`}
                                    >
                                      p. {cit.page_num} · {cit.section_name}
                                    </button>
                                  ))}
                                  {paperDetail.analysis_depth === "full_text" &&
                                    item.citations?.[0]?.page_num && (
                                      <a
                                        className="link-btn"
                                        href={`${api.getPaperPdfUrl(paperDetail.id)}#page=${
                                          item.citations[0].page_num
                                        }`}
                                        target="_blank"
                                        rel="noreferrer"
                                        style={{ textDecoration: "none" }}
                                      >
                                        PDF p.{item.citations[0].page_num}
                                      </a>
                                    )}
                                </div>
                              </div>
                            ))
                          )}
                        </div>
                      );
                    })}
                  </>
                )}
              </div>

              <div className="field-label" style={{ marginTop: 8 }}>
                Parsed Sections ({paperDetail.chunks.length} chunks)
              </div>
              {paperDetail.chunks.map((chunk) => (
                <div
                  key={chunk.id}
                  ref={(el) => {
                    if (el) chunkRefs.current[chunk.id] = el;
                  }}
                  className={`chunk-card ${highlightedChunkId === chunk.id ? "highlighted" : ""}`}
                >
                  <div className="chunk-meta">
                    Page {chunk.page_num} · {chunk.section_name}
                  </div>
                  {chunk.text.slice(0, 320)}
                  {chunk.text.length > 320 ? "..." : ""}
                </div>
              ))}
            </>
          )}
        </div>
      )}
    </aside>
  );
}
