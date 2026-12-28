"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useAuth } from "./auth-provider";
import "./features.css";

type FeatureView =
  | "papers"
  | "discovery"
  | "paper"
  | "graph"
  | "assistant"
  | "compare"
  | "analytics"
  | "researchers"
  | "folders"
  | "account";

type Paper = {
  id: number;
  title: string;
  filename: string | null;
  page_count: number;
  status: string;
  created_at: string;
  is_read: boolean;
  is_saved: boolean;
  feedback: "positive" | "negative" | null;
  folder_ids: number[];
  source: string;
  source_id: string | null;
  doi: string | null;
  publication_year: number | null;
  publication_type: string | null;
  cited_by_count: number;
  authors: string[];
  topics: string[];
  abstract: string | null;
  landing_url: string | null;
  pdf_url: string | null;
  extracted_text?: string;
};

type Folder = {
  id: number;
  name: string;
  color: string;
  parent_id: number | null;
  paper_count: number;
  paper_ids: number[];
};

type Researcher = {
  id: number;
  name: string;
  paper_count: number;
  followed: boolean;
};

type Graph = {
  node_count: number;
  edge_count: number;
  nodes: { id: number; type: string; name: string; paper_count: number; evidence: { page: number | null; paper_id?: number; text: string }[] }[];
  edges: { id: number; source: number; target: number; type: string; evidence: { page: number; text: string }[] }[];
  citation_network: {
    node_count: number;
    edge_count: number;
    nodes: { id: string; paper_id: number; title: string; year: number | null; citation_count: number; url: string }[];
    edges: { id: string; source: string; target: string; type: string }[];
  };
};

type Evidence = { text: string; page: number };
type NamedEvidence = { name: string; evidence: string; page: number };
type AuthorEvidence = NamedEvidence;
type MethodologyEvidence = { methodology: string; text: string; page: number };
type PaperAnalysisData = {
  analysis_method?: string;
  extraction_note?: string;
  author_extraction_method?: string;
  authors?: AuthorEvidence[];
  methodology?: {
    primary_methodology: string;
    evidence: MethodologyEvidence[];
    classification_note: string;
  };
  research_objectives?: Evidence[];
  research_problems?: Evidence[];
  research_findings?: Evidence[];
  research_gaps?: Evidence[];
  limitations_and_future_work?: Evidence[];
  author_contributions?: Evidence[];
  algorithms_and_methods?: NamedEvidence[];
  datasets?: NamedEvidence[];
  evaluation_metrics?: NamedEvidence[];
};
type Note = { id: number; paper_id: number; text: string; updated_at: string };
type AssistantCitation = { paper_id: number; paper_title: string; page: number; quote: string; chunk_id: string };
type AssistantReference = AssistantCitation & {
  number: number;
  doi: string | null;
  publication_year: number | null;
  source: string;
  landing_url: string | null;
};
type AssistantAnswer = {
  answer: string;
  answer_method: string;
  citations: AssistantCitation[];
  references: AssistantReference[];
  subqueries: string[];
};
type Comparison = {
  paper_id: number;
  title: string;
  methodology: { primary_methodology: string };
  research_objectives: Evidence[];
  research_problems: Evidence[];
  research_findings: Evidence[];
  research_gaps: Evidence[];
  limitations_and_future_work: Evidence[];
  author_contributions: Evidence[];
  algorithms_and_methods: NamedEvidence[];
  datasets: NamedEvidence[];
  evaluation_metrics: NamedEvidence[];
};
type Analytics = {
  total_papers: number;
  indexed_papers: number;
  graph_analyzed_papers: number;
  upload_trend: { date: string; count: number }[];
  topics: { name: string; category: string; paper_count: number }[];
  publication_years: { year: number; paper_count: number }[];
  publication_types: { publication_type: string; paper_count: number }[];
  source_counts: { source: string; paper_count: number }[];
  total_citations: number;
  available_years: number[];
  available_publication_types: string[];
};
type SourceResult = {
  source: "openalex" | "arxiv";
  source_id: string;
  title: string;
  authors: string[];
  abstract: string | null;
  publication_year: number | null;
  publication_type: string | null;
  doi: string | null;
  cited_by_count: number;
  publication_date: string | null;
  topics: string[];
  landing_url: string | null;
  pdf_url: string | null;
};
type Recommendation = SourceResult & { relevance_score: number; why: string };
type ScheduledDigest = {
  week_start: string;
  generated_at: string;
  theme: string | null;
  results: Recommendation[];
  email_status: "pending" | "sent" | "not_configured" | "failed" | "no_recipients";
};
type FeedItem = Paper & {
  recommended_by: string[];
  provenance: { author: string; page: number; text: string }[];
};

const navigation: { href: string; label: string }[] = [
  { href: "/papers", label: "Papers" },
  { href: "/discovery", label: "Discover" },
  { href: "/graph", label: "Knowledge graph" },
  { href: "/assistant", label: "Assistant" },
  { href: "/compare", label: "Compare" },
  { href: "/analytics", label: "Analytics" },
  { href: "/researchers", label: "Researchers" },
  { href: "/folders", label: "Collections" },
  { href: "/account", label: "Account" },
];

export function FeaturePage({ view }: { view: FeatureView }) {
  const { accessToken, user, isInitializing, theme, toggleTheme, apiRequest, signOut } = useAuth();
  const routeParams = useParams<{ id?: string }>();
  const paperId = Number(routeParams?.id);
  const [papers, setPapers] = useState<Paper[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [researchers, setResearchers] = useState<Researcher[]>([]);
  const [feed, setFeed] = useState<FeedItem[]>([]);
  const [graph, setGraph] = useState<Graph | null>(null);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const [gaps, setGaps] = useState<{ statement: string; supporting_papers: number; evidence: { page: number; paper_title: string; text: string }[] }[]>([]);
  const [paper, setPaper] = useState<Paper | null>(null);
  const [analysis, setAnalysis] = useState<Record<string, unknown> | null>(null);
  const [notes, setNotes] = useState<Note[]>([]);
  const [noteText, setNoteText] = useState("");
  const [editingNoteId, setEditingNoteId] = useState<number | null>(null);
  const [folderName, setFolderName] = useState("");
  const [folderParentId, setFolderParentId] = useState("");
  const [selectedPaperIds, setSelectedPaperIds] = useState<number[]>([]);
  const [selectedGraphNodeId, setSelectedGraphNodeId] = useState<number | null>(null);
  const [graphQuery, setGraphQuery] = useState("");
  const [graphDetail, setGraphDetail] = useState(80);
  const [graphZoom, setGraphZoom] = useState(100);
  const [graphMode, setGraphMode] = useState<"concepts" | "citations">("concepts");
  const [comparison, setComparison] = useState<Comparison[]>([]);
  const [query, setQuery] = useState("");
  const [answer, setAnswer] = useState<AssistantAnswer | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [discoveryQuery, setDiscoveryQuery] = useState("");
  const [discoverySource, setDiscoverySource] = useState<"openalex" | "arxiv">("openalex");
  const [discoveryResults, setDiscoveryResults] = useState<SourceResult[]>([]);
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [scheduledDigest, setScheduledDigest] = useState<ScheduledDigest | null>(null);
  const [copiedCitation, setCopiedCitation] = useState("");
  const [yearFrom, setYearFrom] = useState("");
  const [yearTo, setYearTo] = useState("");
  const [publicationTypeFilter, setPublicationTypeFilter] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [passwordConfirmation, setPasswordConfirmation] = useState("");
  const [accountMessage, setAccountMessage] = useState("");

  const requestJson = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await apiRequest(path, init);
    const body = response.status === 204 ? null : await response.json();
    if (!response.ok) {
      throw new Error(body?.detail || "The request could not be completed.");
    }
    return body as T;
  }, [apiRequest]);

  const reload = useCallback(async () => {
    setError("");
    if (view === "paper") {
      if (!Number.isInteger(paperId) || paperId <= 0) {
        setError("Invalid paper identifier.");
        return;
      }
      const paperResult = await requestJson<Paper & { extracted_text: string }>(`/papers/${paperId}`);
      const [analysisResult, notesResult] = await Promise.all([
        paperResult.status === "metadata_only"
          ? Promise.resolve(null)
          : requestJson<{ analysis: PaperAnalysisData }>(`/papers/${paperId}/analysis`),
        requestJson<Note[]>(`/library/papers/${paperId}/notes`),
      ]);
      setPaper(paperResult);
      setAnalysis(analysisResult?.analysis || null);
      setNotes(notesResult);
      return;
    }
    if (view === "account") return;
    const paperResults = await requestJson<Paper[]>("/papers");
    setPapers(paperResults);
    if (view === "folders") {
      setFolders(await requestJson<Folder[]>("/library/folders"));
    } else if (view === "researchers") {
      const [researcherResults, feedResults] = await Promise.all([
        requestJson<Researcher[]>("/library/researchers"),
        requestJson<FeedItem[]>("/library/feed"),
      ]);
      setResearchers(researcherResults);
      setFeed(feedResults);
    } else if (view === "graph") {
      setGraph(await requestJson<Graph>("/papers/graph?limit=500"));
    } else if (view === "analytics") {
      const filters = new URLSearchParams();
      if (yearFrom) filters.set("year_from", yearFrom);
      if (yearTo) filters.set("year_to", yearTo);
      if (publicationTypeFilter) filters.set("publication_type", publicationTypeFilter);
      const [overview, gapResults] = await Promise.all([
        requestJson<Analytics>(`/analytics/overview?days=30&${filters.toString()}`),
        requestJson<typeof gaps>("/analytics/research-gaps"),
      ]);
      setAnalytics(overview);
      setGaps(gapResults);
    } else if (view === "discovery") {
      const [liveDigest, savedDigest] = await Promise.allSettled([
        requestJson<{ results: Recommendation[] }>("/sources/recommendations?days=7"),
        requestJson<ScheduledDigest | null>("/sources/digests/latest"),
      ]);
      if (savedDigest.status === "rejected") throw savedDigest.reason;
      setScheduledDigest(savedDigest.value);
      if (liveDigest.status === "fulfilled") {
        setRecommendations(liveDigest.value.results);
      } else {
        setError(liveDigest.reason instanceof Error
          ? liveDigest.reason.message
          : "Live recommendations could not be loaded.");
      }
    }
  }, [paperId, publicationTypeFilter, requestJson, view, yearFrom, yearTo]);

  useEffect(() => {
    if (!accessToken) return;
    void Promise.resolve().then(reload).catch(reason => {
      setError(reason instanceof Error ? reason.message : "The page could not be loaded.");
    });
  }, [accessToken, reload]);

  async function changePaperState(paperItem: Paper, state: "is_read" | "is_saved") {
    await requestJson(`/library/papers/${paperItem.id}/state`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [state]: !paperItem[state] }),
    });
    await reload();
  }

  async function sendFeedback(paperItem: Paper, feedback: "positive" | "negative") {
    await requestJson(`/library/papers/${paperItem.id}/state`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ feedback: paperItem.feedback === feedback ? null : feedback }),
    });
    await reload();
  }

  async function uploadPaper(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.elements.namedItem("paper") as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const body = new FormData();
      body.append("file", file);
      await requestJson("/papers/upload", { method: "POST", body });
      input.value = "";
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function askAssistant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setAnswer(null);
    try {
      setAnswer(await requestJson<AssistantAnswer>("/retrieval/answer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, top_k: 8 }),
      }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Research query failed.");
    } finally {
      setBusy(false);
    }
  }

  async function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setAccountMessage("");
    if (newPassword !== passwordConfirmation) {
      setError("The new passwords do not match.");
      return;
    }
    if (newPassword === currentPassword) {
      setError("The new password must differ from the current password.");
      return;
    }
    setBusy(true);
    try {
      await requestJson<void>("/auth/password/change", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setPasswordConfirmation("");
      setAccountMessage("Password changed. Other active sessions have been signed out.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Password could not be changed.");
    } finally {
      setBusy(false);
    }
  }

  async function searchSources(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const params = new URLSearchParams({
        source: discoverySource,
        q: discoveryQuery,
        limit: "10",
      });
      const result = await requestJson<{ results: SourceResult[] }>(`/sources/search?${params}`);
      setDiscoveryResults(result.results);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Paper search failed.");
    } finally {
      setBusy(false);
    }
  }

  async function importSourcePaper(item: SourceResult) {
    setBusy(true);
    try {
      await requestJson("/sources/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: item.source, source_id: item.source_id }),
      });
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Paper could not be imported.");
    } finally {
      setBusy(false);
    }
  }

  async function copyCitation(item: SourceResult) {
    const authors = item.authors.slice(0, 3).join(", ") || "Unknown author";
    const year = item.publication_year ? ` (${item.publication_year}).` : ".";
    const doi = item.doi ? ` https://doi.org/${item.doi}` : item.landing_url ? ` ${item.landing_url}` : "";
    const citation = `${authors}${year} ${item.title}. ${item.publication_type || item.source}.${doi}`;
    try {
      await navigator.clipboard.writeText(citation);
      setCopiedCitation(item.source_id);
    } catch {
      setError("The citation could not be copied. Select the paper title and copy it manually.");
    }
  }

  async function comparePapers() {
    setBusy(true);
    try {
      const result = await requestJson<{ papers: Comparison[] }>("/analytics/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paper_ids: selectedPaperIds }),
      });
      setComparison(result.papers);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Comparison failed.");
    } finally {
      setBusy(false);
    }
  }

  async function saveFolder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await requestJson("/library/folders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: folderName,
          color: "violet",
          parent_id: folderParentId ? Number(folderParentId) : null,
        }),
      });
      setFolderName("");
      setFolderParentId("");
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Collection could not be created.");
    }
  }

  async function toggleFollow(researcher: Researcher) {
    try {
      await requestJson(`/library/researchers/${researcher.id}/follow`, {
        method: researcher.followed ? "DELETE" : "PUT",
      });
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Follow state could not be updated.");
    }
  }

  async function saveNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!paper) return;
    try {
      await requestJson(
        editingNoteId === null
          ? `/library/papers/${paper.id}/notes`
          : `/library/notes/${editingNoteId}`,
        {
        method: editingNoteId === null ? "POST" : "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: noteText }),
      });
      setNoteText("");
      setEditingNoteId(null);
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Note could not be saved.");
    }
  }

  async function deleteNote(noteId: number) {
    try {
      await requestJson(`/library/notes/${noteId}`, { method: "DELETE" });
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Note could not be deleted.");
    }
  }

  async function deleteFolder(folderId: number) {
    try {
      await requestJson(`/library/folders/${folderId}`, { method: "DELETE" });
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Collection could not be deleted.");
    }
  }

  async function changeFolderMembership(folderId: number, paperIdValue: number, add: boolean) {
    try {
      await requestJson(
        `/library/folders/${folderId}/papers/${paperIdValue}`,
        { method: add ? "PUT" : "DELETE" },
      );
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Collection membership could not be updated.");
    }
  }

  const graphNodes = (graph?.nodes || [])
    .slice()
    .sort((left, right) => right.paper_count - left.paper_count || left.name.localeCompare(right.name))
    .slice(0, graphDetail)
    .filter(node => !graphQuery || node.name.toLowerCase().includes(graphQuery.toLowerCase()));
  const clusterCenters: Record<string, { x: number; y: number }> = {
    Algorithm: { x: 245, y: 175 },
    Dataset: { x: 655, y: 175 },
    Metric: { x: 450, y: 425 },
    Author: { x: 245, y: 400 },
    Paper: { x: 655, y: 400 },
    Topic: { x: 450, y: 150 },
  };
  const clusterTotals = new Map<string, number>();
  graphNodes.forEach(node => clusterTotals.set(node.type, (clusterTotals.get(node.type) || 0) + 1));
  const clusterIndexes = new Map<string, number>();
  const graphPoints = graphNodes.map(node => {
    const clusterIndex = clusterIndexes.get(node.type) || 0;
    clusterIndexes.set(node.type, clusterIndex + 1);
    const clusterCount = clusterTotals.get(node.type) || 1;
    const anchor = clusterCenters[node.type] || { x: 450, y: 280 };
    const radius = Math.sqrt((clusterIndex + 1) / clusterCount) * 70 * graphZoom / 100;
    const angle = clusterIndex * 2.39996 - Math.PI / 2;
    return {
      node,
      x: 450 + (anchor.x - 450) * graphZoom / 100 + Math.cos(angle) * radius,
      y: 280 + (anchor.y - 280) * graphZoom / 100 + Math.sin(angle) * radius,
    };
  });
  const conceptClusterLabels = Object.entries(clusterCenters).filter(([type]) =>
    graphNodes.some(node => node.type === type)
  );
  const graphPositions = new Map(graphPoints.map(point => [point.node.id, point]));
  const selectedGraphNode = graph?.nodes.find(node => node.id === selectedGraphNodeId);
  const citationPoints = (graph?.citation_network.nodes || [])
    .slice(0, graphDetail)
    .map((node, index, nodes) => {
      const radius = Math.sqrt((index + 1) / Math.max(1, nodes.length)) * 235 * graphZoom / 100;
      const angle = index * 2.39996 - Math.PI / 2;
      return {
        node,
        x: 450 + Math.cos(angle) * radius,
        y: 280 + Math.sin(angle) * radius * 0.72,
      };
    });
  const citationPositions = new Map(citationPoints.map(point => [point.node.id, point]));
  const selectedCitation = graph?.citation_network.nodes.find(node => node.paper_id === selectedGraphNodeId);

  if (!accessToken && isInitializing) {
    return <main className={`feature-shell ${theme === "dark" ? "theme-dark" : ""}`} role="status">Restoring your session…</main>;
  }
  if (!accessToken) {
    return <main className={`feature-shell ${theme === "dark" ? "theme-dark" : ""}`}><p>Sign in to your workspace to view this page.</p><Link href="/">Go to sign in</Link></main>;
  }

  return (
    <main className={`feature-shell ${theme === "dark" ? "theme-dark" : ""}`}>
      <header className="feature-header">
        <Link className="feature-brand" href="/">ResearchGraph</Link>
        <nav aria-label="Research workspace">{navigation.map(item => <Link key={item.href} href={item.href}>{item.label}</Link>)}</nav>
        <span>{user?.tenant_name}</span>
        <button type="button" className="feature-theme-toggle" onClick={toggleTheme} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}>
          {theme === "light" ? "☾ Dark mode" : "☀ Light mode"}
        </button>
        <button type="button" onClick={() => void signOut()}>Sign out</button>
      </header>
      <div className="feature-content">
        {error && <p className="feature-error" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></p>}
        {view === "papers" && <>
          <header className="feature-title"><div><span>LIBRARY</span><h1>Research papers</h1><p>Upload, search, save, and review papers in your workspace.</p></div><form onSubmit={event => void uploadPaper(event)}><input type="file" name="paper" accept="application/pdf" required /><button disabled={busy}>{busy ? "Uploading…" : "Upload PDF"}</button></form></header>
          <div className="feature-paper-list">{papers.map(item => <article className="feature-card" key={item.id}><div><span className="feature-status">{item.status} · {item.status === "metadata_only" ? `${item.source} metadata` : `${item.page_count} pages`}</span><h2><Link href={`/papers/${item.id}`}>{item.title}</Link></h2><p>{item.filename || "No local PDF · use the source link to read the paper"}{item.publication_year ? ` · ${item.publication_year}` : ""}{item.cited_by_count ? ` · ${item.cited_by_count.toLocaleString()} citations` : ""}</p></div>          <div className="feature-actions"><button onClick={() => void changePaperState(item, "is_saved").catch(reason => setError(reason.message))}>{item.is_saved ? "Unsave" : "Save"}</button><button onClick={() => void changePaperState(item, "is_read").catch(reason => setError(reason.message))}>{item.is_read ? "Mark unread" : "Mark read"}</button><button aria-pressed={item.feedback === "positive"} onClick={() => void sendFeedback(item, "positive").catch(reason => setError(reason.message))}>Useful</button><button aria-pressed={item.feedback === "negative"} onClick={() => void sendFeedback(item, "negative").catch(reason => setError(reason.message))}>Not useful</button></div></article>)}{papers.length === 0 && <p className="feature-empty">No papers yet. Upload a PDF to begin.</p>}</div>
        </>}
        {view === "paper" && paper && <PaperDetail paper={paper} analysis={analysis} notes={notes} noteText={noteText} setNoteText={setNoteText} editingNoteId={editingNoteId} setEditingNoteId={setEditingNoteId} saveNote={saveNote} deleteNote={deleteNote} />}
        {view === "graph" && <>
          <header className="feature-title">
            <div><span>KNOWLEDGE GRAPH</span><h1>Connected research entities</h1><p>{graphMode === "concepts" ? `${graph?.node_count || 0} concepts · ${graph?.edge_count || 0} evidence-linked relationships` : `${graph?.citation_network.node_count || 0} imported papers · ${graph?.citation_network.edge_count || 0} citation links`}</p></div>
            <input className="graph-filter" value={graphQuery} onChange={event => setGraphQuery(event.target.value)} placeholder="Find an entity" aria-label="Find a graph entity" />
          </header>
          <div className="graph-controls">
            <button aria-pressed={graphMode === "concepts"} onClick={() => { setGraphMode("concepts"); setSelectedGraphNodeId(null); }}>Concept clusters</button>
            <button aria-pressed={graphMode === "citations"} onClick={() => { setGraphMode("citations"); setSelectedGraphNodeId(null); }}>Citation network</button>
            <label>Zoom <input type="range" min="60" max="150" value={graphZoom} onChange={event => setGraphZoom(Number(event.target.value))} /> {graphZoom}%</label>
            <label>Detail <input type="range" min="20" max="500" value={graphDetail} onChange={event => setGraphDetail(Number(event.target.value))} /> {graphDetail} nodes</label>
          </div>
          <div className="feature-graph-layout">
            <div className="feature-graph">
              {graphMode === "concepts" ? <svg viewBox="0 0 900 560" role="img" aria-label="Evidence-backed concept clusters">
                {conceptClusterLabels.map(([type, anchor]) => <text className="graph-cluster-label" key={type} x={450 + (anchor.x - 450) * graphZoom / 100} y={280 + (anchor.y - 280) * graphZoom / 100 - 60}>{type}</text>)}
                {(graph?.edges || []).map(edge => { const source = graphPositions.get(edge.source); const target = graphPositions.get(edge.target); return source && target ? <line key={edge.id} x1={source.x} y1={source.y} x2={target.x} y2={target.y}><title>{edge.type}</title></line> : null; })}
                {graphPoints.map(({ node, x, y }) => <g key={node.id} role="button" tabIndex={0} aria-label={`${node.type}: ${node.name}, ${node.paper_count} papers`} onClick={() => setSelectedGraphNodeId(node.id)} onKeyDown={event => { if (event.key === "Enter" || event.key === " ") setSelectedGraphNodeId(node.id); }}><circle cx={x} cy={y} r={selectedGraphNodeId === node.id ? 13 : 6 + Math.min(7, Math.log2(node.paper_count + 1))} /><text x={x} y={y + 22}>{node.name.length > 24 ? `${node.name.slice(0, 23)}…` : node.name}</text></g>)}
              </svg> : <svg viewBox="0 0 900 560" role="img" aria-label="Citation network of imported OpenAlex papers">
                {graph?.citation_network.edges.map(edge => { const source = citationPositions.get(edge.source); const target = citationPositions.get(edge.target); return source && target ? <line key={edge.id} x1={source.x} y1={source.y} x2={target.x} y2={target.y}><title>Cites</title></line> : null; })}
                {citationPoints.filter(point => !graphQuery || point.node.title.toLowerCase().includes(graphQuery.toLowerCase())).map(({ node, x, y }) => <g key={node.id} role="button" tabIndex={0} aria-label={`${node.title}, ${node.citation_count} citations`} onClick={() => setSelectedGraphNodeId(node.paper_id)} onKeyDown={event => { if (event.key === "Enter" || event.key === " ") setSelectedGraphNodeId(node.paper_id); }}><circle cx={x} cy={y} r={selectedGraphNodeId === node.paper_id ? 13 : 6 + Math.min(7, Math.log2(node.citation_count + 1))} /><text x={x} y={y + 22}>{node.title.length > 24 ? `${node.title.slice(0, 23)}…` : node.title}</text></g>)}
              </svg>}
            </div>
            <aside className="feature-card graph-evidence-panel">
              {graphMode === "concepts" ? <><h2>{selectedGraphNode?.name || "Select a concept"}</h2>{selectedGraphNode ? <><p>{selectedGraphNode.type} · found in {selectedGraphNode.paper_count} papers</p>{selectedGraphNode.evidence.map((item, index) => <blockquote key={`${item.paper_id}-${item.page}-${index}`}>{item.text}<small>{item.page ? `Page ${item.page}` : "Source metadata"}</small></blockquote>)}</> : <p>Concept size reflects the number of supporting papers. Imported topic metadata is shown alongside page-backed concepts.</p>}</> : <><h2>{selectedCitation?.title || "Select an imported paper"}</h2>{selectedCitation ? <><p>{selectedCitation.year || "Year unavailable"} · {selectedCitation.citation_count.toLocaleString()} OpenAlex citations</p><a href={selectedCitation.url} target="_blank" rel="noreferrer">Open source record ↗</a></> : <p>Citation links appear when both the citing work and referenced work are imported into this workspace.</p>}</>}
            </aside>
          </div>
        </>}
        {view === "assistant" && <><header className="feature-title"><div><span>GRAPHRAG RESEARCH ASSISTANT</span><h1>Ask across your papers</h1><p>Answers cite retrieved passages; when configured, Claude writes a response and every reference is matched to evidence.</p></div></header><form className="feature-query" onSubmit={event => void askAssistant(event)}><textarea value={query} onChange={event => setQuery(event.target.value)} minLength={3} maxLength={2000} placeholder="Ask a question about your research library" required /><button disabled={busy}>{busy ? "Searching…" : "Ask assistant"}</button></form>{answer && <article className="feature-card answer-card"><span>{answer.answer_method.replaceAll("_", " ")}</span><p>{answer.answer}</p><h2>References</h2><div className="feature-citations">{answer.references.map(reference => <blockquote key={reference.chunk_id}><b>[{reference.number}] {reference.paper_title} · page {reference.page}</b><p>{reference.quote}</p>{reference.doi && <small>DOI: {reference.doi}</small>}</blockquote>)}</div></article>}</>}
        {view === "compare" && <>
          <header className="feature-title">
            <div><span>COMPARISON WORKSPACE</span><h1>Compare papers</h1><p>Select two to ten papers to compare page-backed evidence across studies.</p></div>
            <button onClick={() => void comparePapers()} disabled={busy || selectedPaperIds.length < 2 || selectedPaperIds.length > 10}>{busy ? "Comparing…" : `Compare ${selectedPaperIds.length}`}</button>
          </header>
          <div className="feature-paper-list">
            {papers.map(item => (
              <label className="feature-card select-paper" key={item.id}>
                <input type="checkbox" checked={selectedPaperIds.includes(item.id)} onChange={() => setSelectedPaperIds(current => current.includes(item.id) ? current.filter(id => id !== item.id) : current.length < 10 ? [...current, item.id] : current)} />
                <span>{item.title}</span>
              </label>
            ))}
          </div>
          <div className="feature-grid comparison-results">
            {comparison.map(result => {
              const evidenceSections: Array<[string, Evidence[]]> = [
                ["Research objectives", result.research_objectives],
                ["Research problems", result.research_problems],
                ["Findings", result.research_findings],
                ["Research gaps", result.research_gaps],
                ["Limitations and future work", result.limitations_and_future_work],
                ["Author contributions", result.author_contributions],
              ];
              const entitySections: Array<[string, NamedEvidence[]]> = [
                ["Algorithms and methods", result.algorithms_and_methods],
                ["Datasets", result.datasets],
                ["Evaluation metrics", result.evaluation_metrics],
              ];
              return (
                <article className="feature-card" key={result.paper_id}>
                  <span>{result.methodology.primary_methodology.replaceAll("_", " ")}</span>
                  <h2>{result.title}</h2>
                  {evidenceSections.map(([label, items]) => (
                    <section key={label}>
                      <h3>{label}</h3>
                      {items.length
                        ? items.map((item, index) => <blockquote key={`${label}-${index}`}>{item.text}<small>Page {item.page}</small></blockquote>)
                        : <p>No matching evidence was detected.</p>}
                    </section>
                  ))}
                  {entitySections.map(([label, items]) => (
                    <section key={label}>
                      <h3>{label}</h3>
                      {items.length
                        ? items.map((item, index) => <blockquote key={`${label}-${index}`}>{item.evidence}<small>{item.name} · page {item.page}</small></blockquote>)
                        : <p>No matching evidence was detected.</p>}
                    </section>
                  ))}
                </article>
              );
            })}
          </div>
        </>}
        {view === "analytics" && <>
          <header className="feature-title"><div><span>PORTFOLIO ANALYTICS</span><h1>Research activity</h1><p>Publication and citation metrics reflect metadata imported from OpenAlex/arXiv; citation counts are provider counts, not scite classifications.</p></div></header>
          <div className="analytics-filters">
            <label>From year <select value={yearFrom} onChange={event => setYearFrom(event.target.value)}><option value="">Any</option>{(analytics?.available_years || []).map(year => <option key={year} value={year}>{year}</option>)}</select></label>
            <label>To year <select value={yearTo} onChange={event => setYearTo(event.target.value)}><option value="">Any</option>{(analytics?.available_years || []).map(year => <option key={year} value={year}>{year}</option>)}</select></label>
            <label>Publication type <select value={publicationTypeFilter} onChange={event => setPublicationTypeFilter(event.target.value)}><option value="">All types</option>{(analytics?.available_publication_types || []).map(type => <option key={type} value={type}>{type}</option>)}</select></label>
          </div>
          <div className="feature-metrics">{[["Papers", analytics?.total_papers], ["Indexed", analytics?.indexed_papers], ["Graph analyzed", analytics?.graph_analyzed_papers], ["Citations", analytics?.total_citations]].map(([label, value]) => <article className="feature-card" key={label}><span>{label}</span><b>{value ?? "—"}</b></article>)}</div>
          <div className="feature-grid">
            <section className="feature-card"><h2>Publication years</h2>{(analytics?.publication_years || []).map(point => <div className="feature-bar" key={point.year}><span>{point.year}</span><i style={{ width: `${Math.max(2, point.paper_count * 12)}%` }} /><b>{point.paper_count}</b></div>)}{analytics?.publication_years.length === 0 && <p>No publication-year metadata in this selection.</p>}</section>
            <section className="feature-card"><h2>Publication types</h2>{(analytics?.publication_types || []).map(point => <div className="feature-bar" key={point.publication_type}><span>{point.publication_type}</span><i style={{ width: `${Math.max(2, point.paper_count * 12)}%` }} /><b>{point.paper_count}</b></div>)}{analytics?.publication_types.length === 0 && <p>No publication-type metadata in this selection.</p>}</section>
            <section className="feature-card"><h2>Research topics and methods</h2>{(analytics?.topics || []).slice(0, 12).map(topic => <div className="feature-bar" key={`${topic.category}-${topic.name}`}><span>{topic.name}</span><i style={{ width: `${Math.max(2, topic.paper_count * 12)}%` }} /><b>{topic.paper_count}</b></div>)}</section>
            <section className="feature-card"><h2>Library sources</h2>{(analytics?.source_counts || []).map(item => <div className="feature-bar" key={item.source}><span>{item.source}</span><i style={{ width: `${Math.max(2, item.paper_count * 12)}%` }} /><b>{item.paper_count}</b></div>)}</section>
          </div>
          <section className="feature-card analytics-upload-trend"><h2>Recent uploads</h2>{(analytics?.upload_trend || []).map(point => <div className="feature-bar" key={point.date}><span>{point.date}</span><i style={{ width: `${Math.min(100, point.count * 14)}%` }} /><b>{point.count}</b></div>)}</section>
          <div className="feature-grid">{gaps.map((gap, index) => <article className="feature-card" key={`${gap.statement}-${index}`}><span>GAP CANDIDATE · {gap.supporting_papers} PAPERS</span><h2>{gap.statement}</h2>{gap.evidence.slice(0, 2).map((evidence, evidenceIndex) => <blockquote key={`${evidence.paper_title}-${evidenceIndex}`}>{evidence.text}<small>{evidence.paper_title} · p. {evidence.page}</small></blockquote>)}</article>)}</div>
        </>}
        {view === "discovery" && <>
          <header className="feature-title"><div><span>RESEARCH DISCOVERY</span><h1>Find what is new</h1><p>Search OpenAlex or arXiv, import metadata, and build a weekly digest from themes in your library.</p></div></header>
          <form className="feature-query discovery-form" onSubmit={event => void searchSources(event)}>
            <input value={discoveryQuery} onChange={event => setDiscoveryQuery(event.target.value)} minLength={2} maxLength={300} placeholder="Search a topic, method, or title" required />
            <select value={discoverySource} onChange={event => setDiscoverySource(event.target.value as "openalex" | "arxiv")}><option value="openalex">OpenAlex</option><option value="arxiv">arXiv</option></select>
            <button disabled={busy}>{busy ? "Searching…" : "Search papers"}</button>
          </form>
          {discoveryResults.length > 0 && <section><h2 className="feature-subheading">Search results</h2><div className="feature-grid">{discoveryResults.map(item => <article className="feature-card" key={`${item.source}-${item.source_id}`}><span>{item.source} · {item.publication_year || "year unavailable"} · {item.cited_by_count.toLocaleString()} citations</span><h2>{item.title}</h2><p>{item.authors.slice(0, 5).join(", ")}</p>{item.abstract && <p>{item.abstract.slice(0, 420)}{item.abstract.length > 420 ? "…" : ""}</p>}<div className="feature-actions"><button disabled={busy} onClick={() => void importSourcePaper(item)}>{papers.some(paper => paper.source === item.source && paper.source_id === item.source_id) ? "Add / refresh metadata" : "Add to library"}</button><button onClick={() => void copyCitation(item)}>{copiedCitation === item.source_id ? "Citation copied" : "Cite · copy"}</button>{item.landing_url && <a href={item.landing_url} target="_blank" rel="noreferrer">Open source ↗</a>}</div></article>)}</div></section>}
          <section className="digest-section">
            <header className="feature-title"><div><span>SCHEDULED · MONDAYS AT 09:00 UTC</span><h2>Latest weekly digest</h2><p>Saved in your workspace and emailed to active members when SMTP is configured.</p></div></header>
            {scheduledDigest ? <>
              <p>Week of {scheduledDigest.week_start} · Email: {scheduledDigest.email_status.replaceAll("_", " ")}</p>
              {scheduledDigest.results.length ? <div className="feature-grid">{scheduledDigest.results.map(item => <article className="feature-card" key={item.source_id}><span>{item.publication_date || item.publication_year || "Recent"} · {item.cited_by_count.toLocaleString()} citations · relevance {Math.round(item.relevance_score * 100)}%</span><h2>{item.title}</h2><p><b>Why this paper:</b> {item.why}</p><p>{item.authors.slice(0, 5).join(", ")}</p><div className="feature-actions"><button disabled={busy} onClick={() => void importSourcePaper(item)}>Add to library</button><button onClick={() => void copyCitation(item)}>{copiedCitation === item.source_id ? "Citation copied" : "Cite · copy"}</button>{item.landing_url && <a href={item.landing_url} target="_blank" rel="noreferrer">Open source ↗</a>}</div></article>)}</div> : <p className="feature-empty">No recommendations were found for this week.</p>}
            </> : <p className="feature-empty">The weekly digest worker publishes its first digest on Monday at 09:00 UTC.</p>}
          </section>
          <section className="digest-section">
            <header className="feature-title"><div><span>LIVE PREVIEW · LAST 7 DAYS</span><h2>Current recommendations</h2><p>Ranked by topic overlap, recency, and OpenAlex citation count.</p></div></header>
            {recommendations.length ? <div className="feature-grid">{recommendations.map(item => <article className="feature-card" key={item.source_id}><span>{item.publication_date || item.publication_year || "Recent"} · {item.cited_by_count.toLocaleString()} citations · relevance {Math.round(item.relevance_score * 100)}%</span><h2>{item.title}</h2><p><b>Why this paper:</b> {item.why}</p><p>{item.authors.slice(0, 5).join(", ")}</p><div className="feature-actions"><button disabled={busy} onClick={() => void importSourcePaper(item)}>Add to library</button><button onClick={() => void copyCitation(item)}>{copiedCitation === item.source_id ? "Citation copied" : "Cite · copy"}</button>{item.landing_url && <a href={item.landing_url} target="_blank" rel="noreferrer">Open source ↗</a>}</div></article>)}</div> : <p className="feature-empty">Import papers with topic metadata or analyze uploaded papers to personalize recommendations.</p>}
          </section>
        </>}
        {view === "researchers" && <><header className="feature-title"><div><span>WORKSPACE AUTHORS</span><h1>Researchers</h1><p>Follow authors found in your papers; recommendations stay within this workspace.</p></div></header><div className="feature-grid">{researchers.map(researcher => <article className="feature-card" key={researcher.id}><span>{researcher.paper_count} papers in this workspace</span><h2>{researcher.name}</h2><button onClick={() => void toggleFollow(researcher)}>{researcher.followed ? "Following · unfollow" : "Follow"}</button></article>)}</div><h2 className="feature-subheading">Followed-author feed</h2><div className="feature-grid">{feed.map(item => <article className="feature-card" key={item.id}><span>Recommended by {item.recommended_by.join(", ")}</span><h2><Link href={`/papers/${item.id}`}>{item.title}</Link></h2>{item.provenance.map((evidence, index) => <blockquote key={`${evidence.author}-${index}`}>{evidence.text}<small>{evidence.author} · p. {evidence.page}</small></blockquote>)}</article>)}</div></>}
        {view === "folders" && <><header className="feature-title"><div><span>PRIVATE COLLECTIONS</span><h1>Paper folders</h1><p>Your nested folders and memberships are visible only to you.</p></div></header><form className="feature-query folder-create" onSubmit={event => void saveFolder(event)}><input value={folderName} onChange={event => setFolderName(event.target.value)} maxLength={80} placeholder="New collection name" required /><select value={folderParentId} onChange={event => setFolderParentId(event.target.value)}><option value="">Top-level folder</option>{folders.map(folder => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select><button>Create folder</button></form><div className="feature-grid">{folders.map(folder => <article className="feature-card" style={{ marginLeft: folder.parent_id ? 18 : 0 }} key={folder.id}><header className="folder-card-heading"><div><span>{folder.parent_id ? "Nested folder · " : ""}{folder.paper_count} papers</span><h2>{folder.name}</h2></div><button onClick={() => void deleteFolder(folder.id)}>Delete</button></header>{folder.paper_ids.map(id => <div className="folder-paper-link" key={id}><Link href={`/papers/${id}`}>{papers.find(item => item.id === id)?.title || `Paper ${id}`}</Link><button onClick={() => void changeFolderMembership(folder.id, id, false)}>Remove</button></div>)}<label>Add paper<select defaultValue="" onChange={event => { const id = Number(event.target.value); event.target.value = ""; if (id) void changeFolderMembership(folder.id, id, true); }}><option value="" disabled>Select paper</option>{papers.filter(item => !folder.paper_ids.includes(item.id)).map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label></article>)}</div></>}
        {view === "account" && <>
          <header className="feature-title">
            <div><span>ACCOUNT SECURITY</span><h1>Change password</h1><p>Update your sign-in password for {user?.email}.</p></div>
          </header>
          <form className="account-password-form feature-card" onSubmit={event => void changePassword(event)}>
            <label>Current password
              <input type="password" autoComplete="current-password" value={currentPassword} onChange={event => setCurrentPassword(event.target.value)} minLength={1} maxLength={1024} required />
            </label>
            <label>New password
              <input type="password" autoComplete="new-password" value={newPassword} onChange={event => setNewPassword(event.target.value)} minLength={12} maxLength={1024} required />
            </label>
            <label>Confirm new password
              <input type="password" autoComplete="new-password" value={passwordConfirmation} onChange={event => setPasswordConfirmation(event.target.value)} minLength={12} maxLength={1024} required />
            </label>
            <p>Use at least 12 characters. Other active sessions will be revoked; this session remains active.</p>
            {accountMessage && <p className="account-success" role="status">{accountMessage}</p>}
            <button type="submit" disabled={busy}>{busy ? "Updating…" : "Change password"}</button>
          </form>
        </>}
      </div>
    </main>
  );
}

function PaperDetail({
  paper,
  analysis,
  notes,
  noteText,
  setNoteText,
  editingNoteId,
  setEditingNoteId,
  saveNote,
  deleteNote,
}: {
  paper: Paper;
  analysis: Record<string, unknown> | null;
  notes: Note[];
  noteText: string;
  setNoteText: (value: string) => void;
  editingNoteId: number | null;
  setEditingNoteId: (value: number | null) => void;
  saveNote: (event: FormEvent<HTMLFormElement>) => void;
  deleteNote: (noteId: number) => void;
}) {
  const analysisData = analysis as PaperAnalysisData | null;
  const evidenceSections: Array<[string, Evidence[]]> = [
    ["Research objectives", analysisData?.research_objectives || []],
    ["Research problems", analysisData?.research_problems || []],
    ["Findings", analysisData?.research_findings || []],
    ["Research gaps", analysisData?.research_gaps || []],
    ["Limitations and future work", analysisData?.limitations_and_future_work || []],
    ["Author contributions", analysisData?.author_contributions || []],
  ];
  const entitySections: Array<[string, NamedEvidence[]]> = [
    ["Algorithms and methods", analysisData?.algorithms_and_methods || []],
    ["Datasets", analysisData?.datasets || []],
    ["Evaluation metrics", analysisData?.evaluation_metrics || []],
  ];

  return <>
    <header className="feature-title">
      <div>
        <span>{paper.status === "metadata_only"
          ? `${paper.source} METADATA · ${paper.publication_year || "YEAR UNAVAILABLE"}`
          : `PAPER ANALYSIS · ${paper.page_count} PAGES`}</span>
        <h1>{paper.title}</h1>
        <p>{paper.filename || `${paper.cited_by_count.toLocaleString()} provider citations`}
          {paper.doi ? ` · DOI: ${paper.doi}` : ""}
          {analysisData?.methodology?.primary_methodology
            ? ` · ${analysisData.methodology.primary_methodology.replaceAll("_", " ")}`
            : ""}</p>
      </div>
      <Link href="/papers">Back to papers</Link>
    </header>
    {paper.status === "metadata_only" ? <>
      <section className="feature-card metadata-card">
        <p>{paper.authors.join(", ") || "Author metadata unavailable"}</p>
        {paper.abstract && <blockquote>{paper.abstract}</blockquote>}
        {paper.landing_url && <a href={paper.landing_url} target="_blank" rel="noreferrer">Open publication page ↗</a>}
        {paper.pdf_url && <a href={paper.pdf_url} target="_blank" rel="noreferrer">Open publisher PDF ↗</a>}
      </section>
      <p className="feature-empty">This imported record contains metadata only. Upload the PDF to extract page-backed evidence and index it for research questions.</p>
    </> : <>
      <section className="feature-card analysis-disclaimer" role="note">
        {analysisData?.extraction_note || "Local heuristic analysis; review the source evidence before relying on extracted labels."}
      </section>
      <div className="feature-grid">
        <article className="feature-card">
          <h2>Authors</h2>
          {analysisData?.authors?.length
            ? analysisData.authors.map(author => (
              <blockquote key={`${author.name}-${author.page}`}>
                {author.evidence}
                <small>{author.name} · page {author.page}</small>
              </blockquote>
            ))
            : <p>No author names were detected on the first page.</p>}
          {analysisData?.author_extraction_method && <small>Extraction: {analysisData.author_extraction_method.replaceAll("_", " ")}</small>}
        </article>
        <article className="feature-card">
          <h2>Methodology</h2>
          <p>{analysisData?.methodology?.primary_methodology.replaceAll("_", " ") || "Undetermined"}</p>
          {analysisData?.methodology?.evidence.map((item, index) => (
            <blockquote key={`${item.methodology}-${item.page}-${index}`}>
              {item.text}<small>{item.methodology.replaceAll("_", " ")} · page {item.page}</small>
            </blockquote>
          ))}
          {analysisData?.methodology?.classification_note && <small>{analysisData.methodology.classification_note}</small>}
        </article>
        {evidenceSections.map(([label, items]) => (
          <article className="feature-card" key={label}>
            <h2>{label}</h2>
            {items.length
              ? items.map((item, index) => <blockquote key={`${label}-${item.page}-${index}`}>{item.text}<small>Page {item.page}</small></blockquote>)
              : <p>No matching evidence was detected.</p>}
          </article>
        ))}
        {entitySections.map(([label, items]) => (
          <article className="feature-card" key={label}>
            <h2>{label}</h2>
            {items.length
              ? items.map((item, index) => <blockquote key={`${item.name}-${item.page}-${index}`}>{item.evidence}<small>{item.name} · page {item.page}</small></blockquote>)
              : <p>No matching evidence was detected.</p>}
          </article>
        ))}
      </div>
    </>}
    <section className="feature-card paper-notes">
      <h2>Private notes</h2>
      <form className="feature-query" onSubmit={saveNote}>
        <textarea value={noteText} onChange={event => setNoteText(event.target.value)} maxLength={4000} placeholder="A note visible only to you" required />
        <button>{editingNoteId === null ? "Add note" : "Update note"}</button>
        {editingNoteId !== null && <button type="button" onClick={() => { setEditingNoteId(null); setNoteText(""); }}>Cancel</button>}
      </form>
      {notes.map(note => (
        <blockquote key={note.id}>
          {note.text}
          <small>Updated {new Date(note.updated_at).toLocaleString()}</small>
          <span className="note-actions">
            <button onClick={() => { setEditingNoteId(note.id); setNoteText(note.text); }}>Edit</button>
            <button onClick={() => deleteNote(note.id)}>Delete</button>
          </span>
        </blockquote>
      ))}
    </section>
  </>;
}
