"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useAuth } from "./auth-provider";
import "./dashboard.css";

type Paper = {
  id: number; title: string; filename: string | null; page_count: number;
  status: string; created_at: string; is_read: boolean; is_saved: boolean;
  feedback: "positive" | "negative" | null; folder_ids: number[];
  source: string; source_id: string | null; publication_year: number | null;
  cited_by_count: number; authors: string[]; topics: string[];
};

type PrivateNote = {
  id: number; paper_id: number; text: string;
  created_at: string; updated_at: string;
};

type GraphNode = {
  id: number | string; type: string; name: string;
  evidence: { page: number; text: string; paper_id?: number }[];
};

type GraphEdge = {
  id: number | string; source: number | string; target: number | string; type: string;
  evidence: { page: number; text: string; paper_id?: number }[];
};

type Graph = {
  paper_id?: number; node_count: number; edge_count: number;
  nodes: GraphNode[]; edges: GraphEdge[];
};

type Citation = {
  paper_id: number; paper_title: string; page: number; chunk_id: string; quote: string;
};

type RetrievalResult = {
  chunk_id: string; paper_id: number; paper_title: string; page: number;
  text: string; score: number; citation: Citation;
};

type ResearchAnswer = {
  query: string; subqueries: string[]; answer_method: string;
  answer: string; citations: Citation[];
  references: (Citation & {
    number: number; doi: string | null; publication_year: number | null;
    source: string; landing_url: string | null;
  })[];
  evidence: RetrievalResult[];
};

type AnalyticsOverview = {
  total_papers: number; indexed_papers: number; graph_analyzed_papers: number;
  upload_trend: { date: string; count: number }[];
  topics: { name: string; category: string; paper_count: number }[];
};

type ResearchGapCandidate = {
  statement: string; supporting_papers: number; interpretation: string;
  evidence: { paper_id: number; paper_title: string; page: number; text: string }[];
};

type PaperComparison = {
  paper_id: number; title: string; methodology: { primary_methodology: string };
  research_objectives: { text: string; page: number }[];
  research_findings: { text: string; page: number }[];
  research_gaps: { text: string; page: number }[];
  limitations_and_future_work: { text: string; page: number }[];
  algorithms_and_methods: { name: string; page: number }[];
  datasets: { name: string; page: number }[];
  evaluation_metrics: { name: string; page: number }[];
};

type EvidenceItem = { text: string; page: number };

type PaperAnalysis = {
  methodology: { primary_methodology: string };
  research_objectives: EvidenceItem[];
  research_problems: EvidenceItem[];
  research_findings: EvidenceItem[];
  research_gaps: EvidenceItem[];
  limitations_and_future_work: EvidenceItem[];
  author_contributions: EvidenceItem[];
  algorithms_and_methods: { name: string; page: number }[];
  datasets: { name: string; page: number }[];
  evaluation_metrics: { name: string; page: number }[];
};

type PaperInsight = {
  paper_id: number;
  paper_title: string;
  page_count: number;
  analysis: PaperAnalysis;
};

function ActivityChart({ points }: { points: AnalyticsOverview["upload_trend"] }) {
  const max = Math.max(1, ...points.map(point => point.count));
  const coordinates = points.map((point, index) => ({
    x: points.length < 2 ? 300 : 16 + index * (568 / (points.length - 1)),
    y: 132 - (point.count / max) * 112,
  }));
  const line = coordinates.map((point, index) => `${index ? "L" : "M"} ${point.x} ${point.y}`).join(" ");
  const area = coordinates.length ? `${line} L 584 142 L 16 142 Z` : "";

  return (
    <svg className="activity-chart" viewBox="0 0 600 160" role="img" aria-label="Paper uploads over time">
      <defs><linearGradient id="activity-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#6482f5" stopOpacity=".25" /><stop offset="100%" stopColor="#6482f5" stopOpacity="0" /></linearGradient></defs>
      {[30, 70, 110, 142].map(y => <line key={y} x1="16" x2="584" y1={y} y2={y} className="chart-gridline" />)}
      {area && <path d={area} fill="url(#activity-fill)" />}
      {line && <path d={line} className="chart-line" />}
      {coordinates.filter((_, index) => index === 0 || index === coordinates.length - 1 || index % Math.max(1, Math.floor(coordinates.length / 5)) === 0).map((point, index) => (
        <circle key={`${point.x}-${index}`} cx={point.x} cy={point.y} r="3.5" className="chart-point" />
      ))}
    </svg>
  );
}

export default function Home() {
  const {
    accessToken,
    user,
    isInitializing,
    sessionError,
    theme,
    toggleTheme,
    apiRequest,
    signIn,
    signOut,
  } = useAuth();
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [tenantSlug, setTenantSlug] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [authMode, setAuthMode] = useState<"signIn" | "register">("signIn");
  const [loginBusy, setLoginBusy] = useState(false);
  const [papers, setPapers] = useState<Paper[]>([]);
  const [notesByPaper, setNotesByPaper] = useState<Record<number, PrivateNote[]>>({});
  const [noteDraft, setNoteDraft] = useState("");
  const [editingNoteId, setEditingNoteId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [graph, setGraph] = useState<Graph | null>(null);
  const [graphPaper, setGraphPaper] = useState("");
  const [building, setBuilding] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<number | string | null>(null);
  const [indexingPaper, setIndexingPaper] = useState<number | null>(null);
  const [question, setQuestion] = useState("");
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [assistantMode, setAssistantMode] = useState<"answer" | "search">("answer");
  const [researchAnswer, setResearchAnswer] = useState<ResearchAnswer | null>(null);
  const [searchResults, setSearchResults] = useState<RetrievalResult[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsOverview | null>(null);
  const [researchGaps, setResearchGaps] = useState<ResearchGapCandidate[]>([]);
  const [selectedCompareIds, setSelectedCompareIds] = useState<number[]>([]);
  const [comparison, setComparison] = useState<PaperComparison[]>([]);
  const [paperQuery, setPaperQuery] = useState("");
  const [feedView, setFeedView] = useState<"overview" | "week" | "topics">("overview");
  const [analyticsDays, setAnalyticsDays] = useState(30);
  const [topicCategory, setTopicCategory] = useState("All");
  const [analysisByPaper, setAnalysisByPaper] = useState<Record<number, PaperInsight>>({});
  const [activePaperInsight, setActivePaperInsight] = useState<number | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState<number | null>(null);
  const [graphOpen, setGraphOpen] = useState(false);
  const [graphQuery, setGraphQuery] = useState("");
  const [graphZoom, setGraphZoom] = useState(1);
  const [activeSection, setActiveSection] = useState("overview");
  const searchInputRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const response = await apiRequest("/papers");
      if (!response.ok) throw new Error("Backend request failed");
      setPapers(await response.json());
      setMessage("");
    } catch {
      setMessage("Cannot reach the API. Start the FastAPI backend on port 8000.");
    } finally { setLoading(false); }
  }, [apiRequest]);

  const refreshAnalytics = useCallback(async (days = analyticsDays) => {
    try {
      const [overviewResponse, gapsResponse] = await Promise.all([
        apiRequest(`/analytics/overview?days=${days}`),
        apiRequest("/analytics/research-gaps"),
      ]);
      if (!overviewResponse.ok || !gapsResponse.ok) {
        throw new Error("Analytics could not be loaded.");
      }
      setAnalytics(await overviewResponse.json() as AnalyticsOverview);
      setResearchGaps(await gapsResponse.json() as ResearchGapCandidate[]);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Analytics could not be loaded.");
    }
  }, [analyticsDays, apiRequest]);

  async function updatePaperState(paper: Paper, field: "is_read" | "is_saved") {
    const response = await apiRequest(`/library/papers/${paper.id}/state`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [field]: !paper[field] }),
    });
    if (!response.ok) {
      const body = await response.json();
      throw new Error(body.detail || "Paper state could not be updated.");
    }
    await refresh();
  }

  async function sendPaperFeedback(paper: Paper, feedback: "positive" | "negative") {
    const response = await apiRequest(`/library/papers/${paper.id}/state`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ feedback: paper.feedback === feedback ? null : feedback }),
    });
    if (!response.ok) {
      const body = await response.json();
      throw new Error(body.detail || "Paper feedback could not be saved.");
    }
    await refresh();
  }

  async function loadPaperNotes(paperId: number) {
    const response = await apiRequest(`/library/papers/${paperId}/notes`);
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || "Private notes could not be loaded.");
    setNotesByPaper(current => ({ ...current, [paperId]: body as PrivateNote[] }));
  }

  async function savePaperNote(event: React.FormEvent<HTMLFormElement>, paperId: number) {
    event.preventDefault();
    const editingId = editingNoteId;
    const response = await apiRequest(
      editingId === null
        ? `/library/papers/${paperId}/notes`
        : `/library/notes/${editingId}`,
      {
        method: editingId === null ? "POST" : "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: noteDraft }),
      },
    );
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || "Private note could not be saved.");
    setNoteDraft("");
    setEditingNoteId(null);
    await loadPaperNotes(paperId);
  }

  async function deletePaperNote(note: PrivateNote) {
    const response = await apiRequest(`/library/notes/${note.id}`, { method: "DELETE" });
    if (!response.ok) throw new Error("Private note could not be deleted.");
    await loadPaperNotes(note.paper_id);
  }

  useEffect(() => {
    if (!accessToken) return;
    void Promise.resolve().then(async () => {
      await refresh();
      await refreshAnalytics();
    });
  }, [accessToken, refresh, refreshAnalytics]);

  useEffect(() => {
    if (!graphOpen) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setGraphOpen(false);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [graphOpen]);

  useEffect(() => {
    const focusSearch = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, []);

  async function submitAuth(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoginBusy(true);
    setMessage("");
    try {
      if (authMode === "register") {
        const response = await apiRequest("/auth/register", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: loginEmail,
            password: loginPassword,
            workspace_name: workspaceName,
          }),
        });
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || "Account creation failed.");
        await signIn(loginEmail, loginPassword);
      } else {
        await signIn(loginEmail, loginPassword, tenantSlug);
      }
      setLoginPassword("");
      setWorkspaceName("");
      setMessage("");
    } catch (error) {
      setMessage(error instanceof Error
        ? error.message
        : authMode === "register" ? "Account creation failed." : "Sign-in failed.");
    } finally {
      setLoginBusy(false);
    }
  }

  async function logout() {
    const resultMessage = await signOut();
    setPapers([]);
    setNotesByPaper({});
    setAnalytics(null);
    setResearchGaps([]);
    setComparison([]);
    setSelectedCompareIds([]);
    setAnalysisByPaper({});
    setActivePaperInsight(null);
    setGraph(null);
    setGraphOpen(false);
    setResearchAnswer(null);
    setSearchResults([]);
    setMessage(resultMessage);
  }

  async function upload(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    setBusy(true); setMessage("Uploading and extracting PDF text…");
    try {
      const response = await apiRequest("/papers/upload", { method: "POST", body: form });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Upload failed");
      setMessage(`Added: ${body.title}`);
      await refresh();
      await refreshAnalytics();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Upload failed");
    } finally { setBusy(false); event.target.value = ""; }
  }

  async function openGraph(paper: Paper) {
    setBuilding(true);
    setGraphPaper(paper.title);
    setMessage("Building evidence-linked knowledge graph…");
    try {
      const response = await apiRequest(`/papers/${paper.id}/graph/build`, { method: "POST" });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Graph build failed");
      setGraph(body);
      setSelectedNodeId(null);
      setGraphOpen(true);
      setGraphZoom(1);
      setGraphQuery("");
      setMessage("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Graph build failed");
    } finally {
      setBuilding(false);
    }
  }

  async function indexPaper(paper: Paper) {
    setIndexingPaper(paper.id);
    setMessage("Creating local passage embeddings. First use may download the model…");
    try {
      const response = await apiRequest(`/retrieval/papers/${paper.id}/index`, { method: "POST" });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Paper indexing failed");
      setMessage(`Indexed ${body.chunk_count} passages for “${paper.title}” using ${body.embedding_model}.`);
      void refreshAnalytics();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Paper indexing failed");
    } finally {
      setIndexingPaper(null);
    }
  }

  async function submitResearchQuery(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question.trim()) return;
    setAssistantBusy(true);
    setMessage("");
    setResearchAnswer(null);
    setSearchResults([]);
    try {
      const response = await apiRequest(`/retrieval/${assistantMode === "answer" ? "answer" : "search"}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: question, top_k: 8 }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Research query failed");
      if (assistantMode === "answer") setResearchAnswer(body as ResearchAnswer);
      else setSearchResults(body.results as RetrievalResult[]);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Research query failed");
    } finally {
      setAssistantBusy(false);
    }
  }

  async function openCorpusGraph() {
    setBuilding(true);
    setGraphPaper("Entire research library");
    setMessage("Loading connected entities across your research library…");
    try {
      const response = await apiRequest("/papers/graph?limit=500");
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Could not load corpus graph");
      setGraph(body);
      setSelectedNodeId(null);
      setGraphOpen(true);
      setGraphZoom(1);
      setGraphQuery("");
      setMessage("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not load corpus graph");
    } finally {
      setBuilding(false);
    }
  }

  function toggleComparison(paperId: number) {
    setSelectedCompareIds(current => current.includes(paperId)
      ? current.filter(id => id !== paperId)
      : current.length < 10 ? [...current, paperId] : current);
  }

  async function compareSelectedPapers() {
    setBusy(true);
    setComparison([]);
    try {
      const response = await apiRequest("/analytics/compare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paper_ids: selectedCompareIds }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Paper comparison failed.");
      setComparison(body.papers as PaperComparison[]);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Paper comparison failed.");
    } finally {
      setBusy(false);
    }
  }

  async function loadPaperAnalysis(paper: Paper) {
    if (analysisByPaper[paper.id]) {
      setActivePaperInsight(paper.id);
      void loadPaperNotes(paper.id).catch(error => {
        setMessage(error instanceof Error ? error.message : "Private notes could not be loaded.");
      });
      return;
    }
    setAnalysisLoading(paper.id);
    setMessage("");
    try {
      const response = await apiRequest(`/papers/${paper.id}/analysis`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Paper analysis could not be loaded.");
      setAnalysisByPaper(current => ({ ...current, [paper.id]: body as PaperInsight }));
      setActivePaperInsight(paper.id);
      await loadPaperNotes(paper.id);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Paper analysis could not be loaded.");
    } finally {
      setAnalysisLoading(null);
    }
  }

  const [now, setNow] = useState(0);
  useEffect(() => {
    const timeout = window.setTimeout(() => setNow(Date.now()), 0);
    return () => window.clearTimeout(timeout);
  }, []);
  const currentDate = now ? new Intl.DateTimeFormat(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
  }).format(new Date(now)) : "";
  const newThisWeek = papers.filter(paper => {
    const age = now - new Date(paper.created_at).getTime();
    return age >= 0 && age < 7 * 24 * 60 * 60 * 1000;
  });
  const filteredPapers = papers.filter(paper => {
    if (feedView === "week" && !newThisWeek.some(recent => recent.id === paper.id)) return false;
    const query = paperQuery.trim().toLowerCase();
    return !query || `${paper.title} ${paper.filename || ""}`.toLowerCase().includes(query);
  });
  const filteredTopics = (analytics?.topics || []).filter(topic =>
    topicCategory === "All" || topic.category === topicCategory
  );
  const topicCategories = ["All", ...Array.from(new Set((analytics?.topics || []).map(topic => topic.category)))];
  const categoryTotals = ["Algorithm", "Dataset", "Metric"].map(category => ({
    category,
    count: (analytics?.topics || [])
      .filter(topic => topic.category.toLowerCase() === category.toLowerCase())
      .reduce((total, topic) => total + topic.paper_count, 0),
  })).filter(item => item.count > 0);
  const categoryColors = ["#7568e8", "#48a9a0", "#e5a64b"];
  const categorySum = categoryTotals.reduce((sum, item) => sum + item.count, 0);
  let categoryAngle = 0;
  const categoryGradient = categorySum
    ? categoryTotals.map((item, index) => {
      const start = categoryAngle;
      categoryAngle += item.count / categorySum * 360;
      return `${categoryColors[index % categoryColors.length]} ${start}deg ${categoryAngle}deg`;
    }).join(", ")
    : "#e8edf3 0deg 360deg";
  const graphPositions = (graph?.nodes || []).slice(0, 80).map((node, index, nodes) => {
    const radius = Math.sqrt((index + 1) / Math.max(1, nodes.length)) * 258;
    const angle = index * 2.39996 - Math.PI / 2;
    return {
      node,
      x: 500 + Math.cos(angle) * radius,
      y: 320 + Math.sin(angle) * radius * 0.72,
    };
  }).filter(({ node }) => !graphQuery || node.name.toLowerCase().includes(graphQuery.toLowerCase()));
  const graphPositionById = new Map(graphPositions.map(point => [String(point.node.id), point]));
  const visibleEdges = (graph?.edges || []).filter(edge => {
    const connectedToSelected = selectedNodeId === null || edge.source === selectedNodeId || edge.target === selectedNodeId;
    return connectedToSelected
      && graphPositionById.has(String(edge.source))
      && graphPositionById.has(String(edge.target));
  });
  const activeInsight = activePaperInsight === null ? null : analysisByPaper[activePaperInsight];
  const activeInsightPaper = papers.find(paper => paper.id === activePaperInsight);

  if (!accessToken && isInitializing) {
    return (
      <main className={`auth-shell auth-shell-new ${theme === "dark" ? "theme-dark" : ""}`}>
        <div className="auth-card" role="status">Restoring your session…</div>
      </main>
    );
  }

  if (!accessToken) {
    return (
      <main className={`auth-shell auth-shell-new ${theme === "dark" ? "theme-dark" : ""}`}>
        <form className="auth-card" onSubmit={submitAuth}>
          <div className="brand"><span className="brand-mark">R</span><div><b>ResearchGraph</b><small>RESEARCH INTELLIGENCE</small></div></div>
          <button type="button" className="auth-theme-toggle" onClick={toggleTheme} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}>
            {theme === "light" ? "☾ Dark mode" : "☀ Light mode"}
          </button>
          <p className="eyebrow">SECURE WORKSPACE</p>
          <h1>{authMode === "register" ? "Create your research workspace." : "Your literature, connected."}</h1>
          <p className="auth-description">{authMode === "register" ? "Create a private workspace and start organizing your research." : "Sign in to explore your papers, evidence, and research connections."}</p>
          {sessionError && <div className="notice">{sessionError}</div>}
          {message && <div className="notice" role="alert">{message}</div>}
          {authMode === "register" && <label>Workspace name<input autoComplete="organization" value={workspaceName} onChange={event => setWorkspaceName(event.target.value)} maxLength={200} required /></label>}
          <label>Email address<input type="email" autoComplete="username" value={loginEmail} onChange={event => setLoginEmail(event.target.value)} required /></label>
          <label>Password<input type="password" autoComplete={authMode === "register" ? "new-password" : "current-password"} minLength={12} value={loginPassword} onChange={event => setLoginPassword(event.target.value)} required /></label>
          {authMode === "signIn" && <label>Workspace slug <span>(only needed for accounts in multiple workspaces)</span><input value={tenantSlug} onChange={event => setTenantSlug(event.target.value)} maxLength={80} /></label>}
          <button type="submit" disabled={loginBusy}>{loginBusy ? authMode === "register" ? "Creating account…" : "Signing in…" : authMode === "register" ? "Create account" : "Sign in"}</button>
          <p className="auth-mode-toggle">
            {authMode === "register" ? "Already have an account?" : "New to ResearchGraph?"}{" "}
            <button type="button" onClick={() => { setAuthMode(current => current === "signIn" ? "register" : "signIn"); setMessage(""); }}>
              {authMode === "register" ? "Sign in" : "Create account"}
            </button>
          </p>
        </form>
      </main>
    );
  }

  return (
    <main className={`workspace ${theme === "dark" ? "theme-dark" : ""}`}>
      <aside className="workspace-sidebar">
        <a className="workspace-brand" href="#overview"><span className="brand-symbol">R</span><span><b>ResearchGraph</b><small>RESEARCH INTELLIGENCE</small></span></a>
        <div className="workspace-label">WORKSPACE</div>
        <div className="workspace-name"><span className="workspace-avatar">{user?.tenant_name.slice(0, 1).toUpperCase() || "R"}</span><span><b>{user?.tenant_name || "Research library"}</b><small>Private workspace</small></span><span className="workspace-chevron">⌄</span></div>
        <div className="workspace-label nav-label">DISCOVER</div>
        <nav className="workspace-nav" aria-label="Main navigation">
          <a className={`nav-link ${activeSection === "overview" ? "selected" : ""}`} href="#overview" onClick={() => setActiveSection("overview")}><span>◫</span>Overview</a>
          <Link className="nav-link" href="/papers"><span>▤</span>My papers</Link>
          <Link className="nav-link" href="/discovery"><span>✦</span>Discover papers</Link>
          <Link className="nav-link" href="/graph"><span>⌘</span>Knowledge graph</Link>
          <Link className="nav-link" href="/assistant"><span>✳</span>Research assistant</Link>
          <Link className="nav-link" href="/analytics"><span>◷</span>Analytics</Link>
          <Link className="nav-link" href="/folders"><span>▧</span>Collections</Link>
          <Link className="nav-link" href="/researchers"><span>◎</span>Researchers</Link>
          <Link className="nav-link" href="/compare"><span>⇄</span>Compare papers</Link>
          <Link className="nav-link" href="/account"><span>⚙</span>Account security</Link>
        </nav>
        <div className="sidebar-bottom">
          <div className="storage-card"><span className="storage-icon">✦</span><b>Your library is growing</b><p>{papers.length} paper{papers.length === 1 ? "" : "s"} · evidence stays in your workspace.</p></div>
          <div className="sidebar-account"><span className="account-avatar">{user?.email.slice(0, 1).toUpperCase() || "R"}</span><span><b>{user?.email}</b><small>{user?.role || "Researcher"}</small></span><button onClick={logout} aria-label="Sign out" title="Sign out">↗</button></div>
        </div>
      </aside>

      <div className="workspace-main">
        <header className="topbar">
          <form className="global-search" onSubmit={event => { event.preventDefault(); document.getElementById("papers")?.scrollIntoView({ behavior: "smooth" }); }}>
          <span>⌕</span><input ref={searchInputRef} aria-label="Search papers" placeholder="Search your papers..." value={paperQuery} onChange={event => setPaperQuery(event.target.value)} /><kbd>Ctrl K</kbd>
          </form>
          <div className="topbar-actions">
            <button className="icon-button" onClick={toggleTheme} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`} title="Toggle theme">{theme === "light" ? "☾" : "☀"}</button>
            <button className="icon-button mobile-signout" type="button" onClick={() => void logout()} aria-label="Sign out" title="Sign out">↗</button>
            <span className="topbar-divider" />
            <div className="topbar-user"><span className="account-avatar">{user?.email.slice(0, 1).toUpperCase() || "R"}</span><span><b>{user?.email.split("@")[0]}</b><small>{user?.tenant_name}</small></span></div>
          </div>
        </header>

        <div className="dashboard-content" id="overview">
          <div className="welcome-row">
            <div><p className="eyebrow">{currentDate.toUpperCase()} · YOUR RESEARCH SPACE</p><h1>Welcome back, {user?.email.split("@")[0]} <span className="wave">✦</span></h1><p className="welcome-subtitle">A clearer view of the work shaping your field.</p></div>
            <label className={`primary-upload ${busy ? "is-busy" : ""}`}><span>＋</span>{busy ? "Processing paper…" : "Upload a paper"}<input type="file" accept="application/pdf" onChange={upload} disabled={busy} /></label>
          </div>

          {message && <div className="workspace-notice" role="status"><span>ⓘ</span>{message}<button onClick={() => setMessage("")} aria-label="Dismiss notification">×</button></div>}

          <section className="metric-grid" aria-label="Research library summary">
            <article className="metric-card"><div className="metric-top"><span>All papers</span><span className="metric-icon lavender">▤</span></div><strong>{analytics?.total_papers ?? papers.length}</strong><small>in your research library</small></article>
            <article className="metric-card"><div className="metric-top"><span>New this week</span><span className="metric-icon mint">✦</span></div><strong>{newThisWeek.length}</strong><small>recently added papers</small></article>
            <article className="metric-card"><div className="metric-top"><span>Search ready</span><span className="metric-icon peach">⌕</span></div><strong>{analytics?.indexed_papers ?? 0}</strong><small>papers indexed for discovery</small></article>
            <article className="metric-card"><div className="metric-top"><span>Graph analyzed</span><span className="metric-icon blue">⌘</span></div><strong>{analytics?.graph_analyzed_papers ?? 0}</strong><small>papers with linked evidence</small></article>
          </section>

          <section className="feed-section" id="papers">
            <div className="feed-heading"><div><p className="eyebrow">YOUR RESEARCH FEED</p><h2>Stay close to what matters</h2><p>Paper analysis, source evidence, and connections in one place.</p></div><button className="subtle-button" onClick={() => { void refresh(); void refreshAnalytics(); }}>↻ <span>Refresh</span></button></div>
            <div className="feed-tabs" role="tablist" aria-label="Research feed views">
              <button role="tab" aria-selected={feedView === "overview"} className={feedView === "overview" ? "active" : ""} onClick={() => setFeedView("overview")}>Overview <span>{papers.length}</span></button>
              <button role="tab" aria-selected={feedView === "week"} className={feedView === "week" ? "active" : ""} onClick={() => setFeedView("week")}>This week <span>{newThisWeek.length}</span></button>
              <button role="tab" aria-selected={feedView === "topics"} className={feedView === "topics" ? "active" : ""} onClick={() => setFeedView("topics")}>Research buzz <span className="beta-tag">INSIGHTS</span></button>
            </div>

            {feedView === "topics" ? (
              <div className="buzz-grid">
                <article className="panel-card buzz-card"><div className="panel-heading"><div><span className="eyebrow">FROM YOUR KNOWLEDGE GRAPH</span><h3>Topics appearing across your papers</h3></div><button className="text-button" onClick={() => void openCorpusGraph()}>Explore graph ↗</button></div>
                  {(analytics?.topics || []).slice(0, 8).map(topic => <div className="buzz-topic" key={`${topic.category}-${topic.name}`}><span className={`topic-dot ${topic.category.toLowerCase()}`} /><span><b>{topic.name}</b><small>{topic.category}</small></span><strong>{topic.paper_count}<small>papers</small></strong></div>)}
                  {!analytics?.topics.length && <p className="empty-state">Build knowledge graphs from your papers to reveal recurring methods, datasets, and metrics.</p>}
                </article>
                <article className="panel-card buzz-card"><div className="panel-heading"><div><span className="eyebrow">QUESTIONS TO EXPLORE</span><h3>Recurring research gaps</h3></div><span className="beta-tag">CANDIDATES</span></div>
                  <p className="panel-description">Repeated limitation statements can point to useful follow-up questions—not definitive proof of a gap.</p>
                  {researchGaps.slice(0, 5).map((gap, index) => <div className="gap-preview" key={`${gap.statement}-${index}`}><b>{gap.statement}</b><small>{gap.supporting_papers} papers · {gap.evidence.slice(0, 2).map(item => `p. ${item.page}`).join(", ")}</small></div>)}
                  {!researchGaps.length && <p className="empty-state">More papers with extracted limitations are needed to surface recurring themes.</p>}
                </article>
              </div>
            ) : (
              <div className="feed-grid">
                <div className="paper-feed">
                  <div className="paper-feed-toolbar"><div><h3>{feedView === "week" ? "Added this week" : "Important papers in your library"}</h3><span>{filteredPapers.length} paper{filteredPapers.length === 1 ? "" : "s"}</span></div><label className="feed-search"><span>⌕</span><input value={paperQuery} onChange={event => setPaperQuery(event.target.value)} placeholder="Filter your papers" aria-label="Filter your papers" /></label></div>
                  {loading ? <div className="empty-state">Loading your research library…</div> : filteredPapers.length === 0 ? <div className="empty-state">{papers.length ? "No papers match this view. Try a different search or feed." : "Your library is ready. Upload a PDF to add your first paper."}</div> :
                    filteredPapers.slice(0, 8).map(paper => (
                      <article className="feed-paper" key={paper.id}>
                        <label className="compare-check" title="Select for comparison"><input type="checkbox" aria-label={`Compare ${paper.title}`} checked={selectedCompareIds.includes(paper.id)} onChange={() => toggleComparison(paper.id)} /><span /></label>
                        <span className="paper-cover">{paper.status === "metadata_only" ? "SRC" : "PDF"}</span>
                        <div className="feed-paper-content">
                          <div className="paper-meta"><span className="paper-status"><i />{paper.status}</span><span>{new Date(paper.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</span><span>{paper.page_count} pages</span></div>
                          <button className="paper-title" onClick={() => void loadPaperAnalysis(paper)}>{paper.title}</button>
                          <p className="paper-filename">{paper.filename || `${paper.source} metadata · no local PDF`}{paper.publication_year ? ` · ${paper.publication_year}` : ""}{paper.cited_by_count ? ` · ${paper.cited_by_count.toLocaleString()} citations` : ""}</p>
                          <div className="paper-actions">
                            {paper.status === "metadata_only" ? <Link className="action-primary" href={`/papers/${paper.id}`}>View source record</Link> : <button className="action-primary" onClick={() => void loadPaperAnalysis(paper)} disabled={analysisLoading === paper.id}>{analysisLoading === paper.id ? "Reading…" : activePaperInsight === paper.id ? "Summary open" : "View summary"}</button>}
                            <button className="action-secondary" onClick={() => indexPaper(paper)} disabled={indexingPaper !== null || paper.status === "metadata_only"}>{paper.status === "metadata_only" ? "PDF required to index" : indexingPaper === paper.id ? "Indexing…" : "Index for search"}</button>
                            <button className="action-secondary" onClick={() => void updatePaperState(paper, "is_saved").catch(error => setMessage(error instanceof Error ? error.message : "Could not save paper."))}>{paper.is_saved ? "Saved" : "Save"}</button>
                            <button className="action-secondary" onClick={() => void updatePaperState(paper, "is_read").catch(error => setMessage(error instanceof Error ? error.message : "Could not update read state."))}>{paper.is_read ? "Read" : "Mark read"}</button>
                            <button className="action-secondary" aria-pressed={paper.feedback === "positive"} onClick={() => void sendPaperFeedback(paper, "positive").catch(error => setMessage(error instanceof Error ? error.message : "Feedback could not be saved."))}>Useful</button>
                            <button className="action-secondary" aria-pressed={paper.feedback === "negative"} onClick={() => void sendPaperFeedback(paper, "negative").catch(error => setMessage(error instanceof Error ? error.message : "Feedback could not be saved."))}>Not useful</button>
                            <button className="action-icon" onClick={() => { setActiveSection("graph"); void openGraph(paper); }} disabled={building} aria-label={`Explore graph for ${paper.title}`} title="Explore citation and concept graph">⌘</button>
                          </div>
                        </div>
                      </article>
                    ))}
                  {papers.length > 8 && <button className="view-all-button" onClick={() => { setFeedView("overview"); document.getElementById("papers")?.scrollIntoView({ behavior: "smooth" }); }}>Showing 8 of {papers.length} papers · search to find more</button>}
                </div>

                <aside className="feed-aside">
                  <article className="panel-card weekly-card"><div className="panel-heading"><div><span className="eyebrow">YOUR LITERATURE PULSE</span><h3>New research, at a glance</h3></div><span className="pulse-icon">↗</span></div><p className="panel-description">{newThisWeek.length ? `${newThisWeek.length} papers joined your library in the last seven days.` : "Your weekly summary will build as you add papers."}</p><div className="mini-activity"><ActivityChart points={(analytics?.upload_trend || []).slice(-7)} /></div><div className="mini-chart-labels"><span>7 days ago</span><span>Today</span></div></article>
                  <article className="panel-card topic-card"><div className="panel-heading"><div><span className="eyebrow">DISCOVERY SIGNALS</span><h3>Across your knowledge graph</h3></div><button className="icon-text-button" onClick={() => void openCorpusGraph()} aria-label="Explore knowledge graph">↗</button></div>
                    {(analytics?.topics || []).slice(0, 4).map(topic => <div className="side-topic" key={`${topic.category}-${topic.name}`}><span><i className={`topic-dot ${topic.category.toLowerCase()}`} />{topic.name}</span><b>{topic.paper_count}</b></div>)}
                    {!analytics?.topics.length && <p className="empty-state compact">Build a paper graph to reveal connected concepts.</p>}
                  </article>
                </aside>
              </div>
            )}

            {activeInsight && activeInsightPaper && <article className="insight-panel">
              <div className="insight-heading"><div><span className="eyebrow">PAPER ANALYSIS · EVIDENCE EXCERPTS</span><h3>{activeInsightPaper.title}</h3><p>{activeInsight.analysis.methodology.primary_methodology.replaceAll("_", " ")}</p></div><button className="icon-button" onClick={() => setActivePaperInsight(null)} aria-label="Close paper summary">×</button></div>
              <div className="insight-columns">{[
                ["Research objective", activeInsight.analysis.research_objectives],
                ["Key findings", activeInsight.analysis.research_findings],
                ["Research gaps", activeInsight.analysis.research_gaps],
                ["Limitations", activeInsight.analysis.limitations_and_future_work],
              ].map(([label, items]) => <section className="insight-evidence" key={label as string}><h4>{label as string}</h4>{(items as EvidenceItem[]).slice(0, 2).map((item, index) => <p key={`${label}-${index}`}>{item.text}<small>Page {item.page}</small></p>)}{!(items as EvidenceItem[]).length && <p className="no-evidence">No matching evidence detected.</p>}</section>)}</div>
              <div className="insight-tags">{activeInsight.analysis.algorithms_and_methods.slice(0, 5).map(item => <span key={`a-${item.name}`}>{item.name}</span>)}{activeInsight.analysis.datasets.slice(0, 4).map(item => <span key={`d-${item.name}`}>{item.name}</span>)}{activeInsight.analysis.evaluation_metrics.slice(0, 4).map(item => <span key={`m-${item.name}`}>{item.name}</span>)}</div>
              <p className="insight-footnote">Rule-based analysis · source page references retained · verify excerpts against the original paper.</p>
              <section className="private-notes">
                <h4>Private notes</h4>
                <form onSubmit={event => void savePaperNote(event, activeInsightPaper.id).catch(error => setMessage(error instanceof Error ? error.message : "Private note could not be saved."))}>
                  <textarea value={noteDraft} onChange={event => setNoteDraft(event.target.value)} maxLength={4000} placeholder="Add a note visible only to you…" required />
                  <button className="primary-button" type="submit">{editingNoteId === null ? "Add note" : "Update note"}</button>
                  {editingNoteId !== null && <button type="button" className="subtle-button" onClick={() => { setEditingNoteId(null); setNoteDraft(""); }}>Cancel edit</button>}
                </form>
                {(notesByPaper[activeInsightPaper.id] || []).map(note => <article className="private-note" key={note.id}>
                  <p>{note.text}</p><small>Updated {new Date(note.updated_at).toLocaleString()}</small>
                  <div><button onClick={() => { setEditingNoteId(note.id); setNoteDraft(note.text); }}>Edit</button><button onClick={() => void deletePaperNote(note).catch(error => setMessage(error instanceof Error ? error.message : "Private note could not be deleted."))}>Delete</button></div>
                </article>)}
              </section>
            </article>}
          </section>

          <section id="analytics" className="analytics-section">
            <div className="section-title-row"><div><p className="eyebrow">RESEARCH PORTFOLIO</p><h2>See the shape of your field</h2><p>Explore activity and concepts extracted from your workspace.</p></div><label className="select-control">Time period<select value={analyticsDays} onChange={event => { const days = Number(event.target.value); setAnalyticsDays(days); void refreshAnalytics(days); }}><option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option></select></label></div>
            <div className="analytics-layout">
              <article className="panel-card chart-card"><div className="panel-heading"><div><span className="eyebrow">LIBRARY ACTIVITY</span><h3>Papers added over time</h3></div><span className="chart-badge">Last {analyticsDays} days</span></div>{analytics ? <><ActivityChart points={analytics.upload_trend} /><div className="chart-axis"><span>{analytics.upload_trend[0]?.date || ""}</span><span>{analytics.upload_trend[Math.floor(analytics.upload_trend.length / 2)]?.date || ""}</span><span>{analytics.upload_trend[analytics.upload_trend.length - 1]?.date || ""}</span></div></> : <p className="empty-state">Loading analytics…</p>}</article>
              <article className="panel-card chart-card distribution-card"><div className="panel-heading"><div><span className="eyebrow">GRAPH ENTITIES</span><h3>What your papers discuss</h3></div><button className="text-button" onClick={() => void openCorpusGraph()}>Open graph ↗</button></div>
                <div className="distribution-content"><div className="donut-chart" style={{ background: `conic-gradient(${categoryGradient})` }} role="img" aria-label={`Extracted paper-to-concept links across ${categorySum} topic links`}><div><b>{categorySum}</b><small>paper links</small></div></div><div className="distribution-legend">{categoryTotals.map((item, index) => <div key={item.category}><i style={{ backgroundColor: categoryColors[index % categoryColors.length] }} /><span>{item.category}</span><b>{item.count}</b></div>)}{!categoryTotals.length && <p className="empty-state compact">Build paper graphs to populate this chart.</p>}</div></div>
              </article>
            </div>

            <div className="analytics-detail-grid">
              <article className="panel-card topic-table"><div className="panel-heading"><div><span className="eyebrow">METHODS · DATASETS · METRICS</span><h3>Concepts across papers</h3></div><label className="select-control compact-select"><span className="visually-hidden">Filter topics by type</span><select value={topicCategory} onChange={event => setTopicCategory(event.target.value)}>{topicCategories.map(category => <option key={category}>{category}</option>)}</select></label></div>
                {filteredTopics.length ? filteredTopics.slice(0, 10).map(topic => <div className="topic-table-row" key={`${topic.category}-${topic.name}`}><span className={`topic-dot ${topic.category.toLowerCase()}`} /><b>{topic.name}</b><small>{topic.category}</small><span className="topic-count">{topic.paper_count} papers</span></div>) : <p className="empty-state">No graph topics found for this selection.</p>}
              </article>
              <article className="panel-card gap-panel-modern"><div className="panel-heading"><div><span className="eyebrow">EVIDENCE-LED DISCOVERY</span><h3>Recurring research gaps</h3></div><span className="beta-tag">REVIEW REQUIRED</span></div><p className="panel-description">Heuristic recurrences are starting points for investigation, not proof that a topic is unstudied.</p>
                {researchGaps.slice(0, 5).map((gap, index) => <div className="gap-preview" key={`${gap.statement}-${index}`}><b>{gap.statement}</b><small>{gap.supporting_papers} papers · {gap.evidence.slice(0, 2).map(item => `${item.paper_title}, p. ${item.page}`).join(" · ")}</small></div>)}
                {!researchGaps.length && <p className="empty-state">No recurring gap statements detected across multiple papers yet.</p>}
              </article>
            </div>
          </section>

          <section id="research-assistant" className="assistant-section">
            <div className="section-title-row"><div><p className="eyebrow">EVIDENCE-GROUNDED RESEARCH ASSISTANT</p><h2>Ask across your literature</h2><p>Find relevant passages and inspect the paper and page behind every result.</p></div><span className="assistant-trust"><span /> Local retrieval · citations included</span></div>
            <div className="assistant-workspace">
              <div className="assistant-main-panel">
                <div className="assistant-greeting"><span className="assistant-spark">✳</span><div><b>What are you investigating?</b><small>Answers are assembled from indexed source passages.</small></div></div>
                <div className="assistant-tabs" role="tablist" aria-label="Research query mode"><button type="button" role="tab" aria-selected={assistantMode === "answer"} className={assistantMode === "answer" ? "selected" : ""} onClick={() => setAssistantMode("answer")}>Ask a question</button><button type="button" role="tab" aria-selected={assistantMode === "search"} className={assistantMode === "search" ? "selected" : ""} onClick={() => setAssistantMode("search")}>Find passages</button></div>
                <form className="research-prompt" onSubmit={submitResearchQuery}><textarea value={question} onChange={event => setQuestion(event.target.value)} minLength={3} maxLength={2000} placeholder={assistantMode === "answer" ? "e.g. Which datasets are used to evaluate graph retrieval?" : "Search methods, datasets, findings, or limitations…"} aria-label="Research question" required /><div className="prompt-footer"><span>{question.length}/2000</span><button type="submit" disabled={assistantBusy}>{assistantBusy ? "Searching…" : assistantMode === "answer" ? "Ask research assistant →" : "Find passages →"}</button></div></form>
                {!researchAnswer && searchResults.length === 0 && !assistantBusy && <p className="assistant-hint">Index one or more papers from your library before asking a question.</p>}
                {assistantBusy && <p className="assistant-hint">Searching indexed passages and checking their source references…</p>}
                {researchAnswer && <div className="answer-result"><div className="answer-result-heading"><span className="answer-mark">✳</span><div><b>Evidence-based response</b><small>{researchAnswer.references.length} source passages · {researchAnswer.answer_method.replaceAll("_", " ")}</small></div></div><p className="answer-text">{researchAnswer.answer}</p><div className="reference-list">{researchAnswer.references.map(reference => <article className="reference-card" key={reference.chunk_id}><div className="reference-title"><span>REFERENCE [{reference.number}]</span><small>Page {reference.page}</small></div><b>{reference.paper_title}</b><blockquote>{reference.quote}</blockquote>{reference.doi && <small>DOI: {reference.doi}</small>}<button onClick={() => { const paper = papers.find(item => item.id === reference.paper_id); if (paper) void loadPaperAnalysis(paper); }}>Open paper evidence ↗</button></article>)}</div></div>}
                {searchResults.length > 0 && <div className="reference-list">{searchResults.map((result, index) => <article className="reference-card" key={result.chunk_id}><div className="reference-title"><span>PASSAGE {index + 1}</span><small>Page {result.page} · score {result.score.toFixed(3)}</small></div><b>{result.paper_title}</b><blockquote>{result.text}</blockquote><button onClick={() => { const paper = papers.find(item => item.id === result.paper_id); if (paper) void loadPaperAnalysis(paper); }}>Open paper evidence ↗</button></article>)}</div>}
              </div>
              <aside className="assistant-side-panel"><span className="eyebrow">TRY A QUESTION</span><h3>Start with a focused comparison</h3><p>Ask what your papers say about methods, data, outcomes, or limitations.</p>{["Which methods are used most often?", "What limitations do authors report?", "Which datasets are used for evaluation?"].map(prompt => <button className="suggestion-chip" key={prompt} onClick={() => { setQuestion(prompt); setAssistantMode("answer"); }}>{prompt}<span>↗</span></button>)}<div className="assistant-side-note"><span>ⓘ</span><p>This assistant is extractive. Review the cited passages in their original paper context.</p></div></aside>
            </div>
          </section>

          <section className="compare-section" id="compare">
            <div className="section-title-row"><div><p className="eyebrow">SIDE-BY-SIDE SYNTHESIS</p><h2>Compare selected papers</h2><p>Select two to ten papers from your feed to compare their extracted evidence.</p></div><button className="primary-button" disabled={selectedCompareIds.length < 2 || selectedCompareIds.length > 10 || busy} onClick={() => void compareSelectedPapers()}>{busy ? "Comparing…" : `Compare ${selectedCompareIds.length} papers`}</button></div>
            {comparison.length > 0 && <div className="comparison-grid">{comparison.map(paper => <article className="panel-card comparison-card" key={paper.paper_id}><h3>{paper.title}</h3><div className="comparison-method">{paper.methodology.primary_methodology.replaceAll("_", " ")}</div>{[
              ["Objectives", paper.research_objectives],
              ["Findings", paper.research_findings],
              ["Research gaps", paper.research_gaps],
              ["Limitations", paper.limitations_and_future_work],
              ["Algorithms", paper.algorithms_and_methods],
              ["Datasets", paper.datasets],
              ["Metrics", paper.evaluation_metrics],
            ].map(([label, items]) => <div className="compare-evidence" key={label as string}><b>{label as string}</b><ul>{(items as { text?: string; name?: string; page: number }[]).map((item, index) => <li key={`${label}-${index}`}>{item.text || item.name}<small>p. {item.page}</small></li>)}</ul></div>)}</article>)}</div>}
          </section>
          <footer className="workspace-footer"><span>ResearchGraph AI</span><span>Evidence first. Discovery next.</span></footer>
        </div>
      </div>

      {graphOpen && graph && <div className="graph-overlay" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setGraphOpen(false); }}>
        <section className="graph-dialog" role="dialog" aria-modal="true" aria-labelledby="graph-title">
          <header className="graph-dialog-header"><div className="graph-dialog-mark">⌘</div><div><h2 id="graph-title">Knowledge graph</h2><p>{graphPaper}</p></div><div className="graph-dialog-count"><b>{graph.node_count}</b> nodes <span>·</span> <b>{graph.edge_count}</b> connections</div><button className="graph-close" onClick={() => setGraphOpen(false)} aria-label="Close knowledge graph">×</button></header>
          <div className="graph-toolbar"><div className="graph-search"><span>⌕</span><input value={graphQuery} onChange={event => setGraphQuery(event.target.value)} placeholder="Find a concept or method..." aria-label="Search graph entities" /></div><div className="graph-toolbar-actions"><button onClick={() => setGraphZoom(value => Math.min(1.5, value + 0.1))} aria-label="Zoom in">＋</button><button onClick={() => setGraphZoom(value => Math.max(0.7, value - 0.1))} aria-label="Zoom out">−</button><button onClick={() => { setGraphZoom(1); setGraphQuery(""); setSelectedNodeId(null); }}>Reset view</button></div></div>
          <div className="graph-dialog-body">
            <div className="graph-visualization">
              <div className="graph-visualization-label"><span>{graphPaper}</span><span>Showing {graphPositions.length} of {graph.node_count} entities</span></div>
              <svg viewBox="0 0 1000 640" role="img" aria-label="Interactive network of papers, concepts, datasets, and findings">
                <g transform={`translate(${500 - 500 * graphZoom} ${320 - 320 * graphZoom}) scale(${graphZoom})`}>
                  {visibleEdges.map(edge => {
                    const source = graphPositionById.get(String(edge.source));
                    const target = graphPositionById.get(String(edge.target));
                    if (!source || !target) return null;
                    return <line className="graph-edge" key={edge.id} x1={source.x} y1={source.y} x2={target.x} y2={target.y}><title>{edge.type.replaceAll("_", " ")}</title></line>;
                  })}
                  {graphPositions.map(({ node, x, y }) => {
                    const selected = selectedNodeId === node.id;
                    const fill = node.type.toLowerCase().includes("paper") ? "#4e8cff" : node.type.toLowerCase().includes("author") ? "#ec6cb5" : node.type.toLowerCase().includes("dataset") ? "#44c6a5" : node.type.toLowerCase().includes("algorithm") ? "#a985ff" : "#f0b653";
                    return <g key={node.id} className={`graph-entity ${selected ? "is-selected" : ""}`} transform={`translate(${x} ${y})`} role="button" tabIndex={0} aria-label={`${node.type}: ${node.name}`} onClick={() => setSelectedNodeId(selected ? null : node.id)} onKeyDown={event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setSelectedNodeId(selected ? null : node.id); } }}>
                      <circle r={selected ? 13 : 9} fill={fill} /><text y="25">{node.name.length > 22 ? `${node.name.slice(0, 21)}…` : node.name}</text><title>{node.type}: {node.name}</title>
                    </g>;
                  })}
                </g>
              </svg>
              <div className="graph-legend"><b>Legend</b>{[["Paper", "#4e8cff"], ["Author", "#ec6cb5"], ["Algorithm", "#a985ff"], ["Dataset", "#44c6a5"], ["Finding / concept", "#f0b653"]].map(([label, color]) => <span key={label}><i style={{ backgroundColor: color }} />{label}</span>)}</div>
            </div>
            <aside className="graph-inspector"><div className="inspector-heading"><span className="eyebrow">{selectedNodeId === null ? "GRAPH OVERVIEW" : "SELECTED ENTITY"}</span>{selectedNodeId !== null && <button onClick={() => setSelectedNodeId(null)}>Clear</button>}</div>
              {selectedNodeId === null ? <><h3>Explore the connections</h3><p className="inspector-copy">Select a node to inspect its evidence and relationships. Every connection is linked to source pages.</p><div className="graph-stat-row"><span>Entities<b>{graph.node_count}</b></span><span>Connections<b>{graph.edge_count}</b></span></div><h4>Visible relationships</h4></> :
                (() => {
                  const node = graph.nodes.find(item => item.id === selectedNodeId);
                  return node ? <><span className="entity-type">{node.type}</span><h3>{node.name}</h3><p className="inspector-copy">{node.evidence.length} linked evidence passage{node.evidence.length === 1 ? "" : "s"} in this graph.</p><h4>Source evidence</h4>{node.evidence.slice(0, 6).map((item, index) => <blockquote className="graph-evidence" key={`${item.page}-${index}`}><p>{item.text}</p><small>Page {item.page}{item.paper_id ? ` · Paper ${item.paper_id}` : ""}</small></blockquote>)}</> : <p className="inspector-copy">Entity details are unavailable.</p>;
                })()}
              <div className="graph-relationship-list">{visibleEdges.slice(0, 12).map(edge => {
                const source = graph.nodes.find(node => node.id === edge.source);
                const target = graph.nodes.find(node => node.id === edge.target);
                return <div key={edge.id}><b>{source?.name || "Entity"}</b><span>{edge.type.replaceAll("_", " ")}</span><b>{target?.name || "Entity"}</b><small>{edge.evidence[0] ? `Page ${edge.evidence[0].page} · ${edge.evidence[0].text.slice(0, 120)}` : "Evidence linked"}</small></div>;
              })}</div>
            </aside>
          </div>
        </section>
      </div>}
    </main>
  );
}
