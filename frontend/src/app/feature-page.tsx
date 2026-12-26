"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { useAuth } from "./auth-provider";
import "./features.css";

type FeatureView =
  | "papers"
  | "paper"
  | "graph"
  | "assistant"
  | "compare"
  | "analytics"
  | "researchers"
  | "folders";

type Paper = {
  id: number;
  title: string;
  filename: string;
  page_count: number;
  status: string;
  created_at: string;
  is_read: boolean;
  is_saved: boolean;
  feedback: "positive" | "negative" | null;
  folder_ids: number[];
  extracted_text?: string;
};

type Folder = {
  id: number;
  name: string;
  color: string;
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
  nodes: { id: number; type: string; name: string; evidence: { page: number; text: string }[] }[];
  edges: { id: number; source: number; target: number; type: string; evidence: { page: number; text: string }[] }[];
};

type Evidence = { text: string; page: number };
type Note = { id: number; paper_id: number; text: string; updated_at: string };
type AssistantCitation = { paper_id: number; paper_title: string; page: number; quote: string; chunk_id: string };
type AssistantAnswer = { answer: string; answer_method: string; citations: AssistantCitation[]; subqueries: string[] };
type Comparison = {
  paper_id: number;
  title: string;
  methodology: { primary_methodology: string };
  research_objectives: Evidence[];
  research_findings: Evidence[];
  research_gaps: Evidence[];
  limitations_and_future_work: Evidence[];
};
type Analytics = {
  total_papers: number;
  indexed_papers: number;
  graph_analyzed_papers: number;
  upload_trend: { date: string; count: number }[];
  topics: { name: string; category: string; paper_count: number }[];
};
type FeedItem = Paper & {
  recommended_by: string[];
  provenance: { author: string; page: number; text: string }[];
};

const navigation: { href: string; label: string }[] = [
  { href: "/papers", label: "Papers" },
  { href: "/graph", label: "Knowledge graph" },
  { href: "/assistant", label: "Assistant" },
  { href: "/compare", label: "Compare" },
  { href: "/analytics", label: "Analytics" },
  { href: "/researchers", label: "Researchers" },
  { href: "/folders", label: "Collections" },
];

export function FeaturePage({ view }: { view: FeatureView }) {
  const { accessToken, user, apiRequest } = useAuth();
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
  const [selectedPaperIds, setSelectedPaperIds] = useState<number[]>([]);
  const [selectedGraphNodeId, setSelectedGraphNodeId] = useState<number | null>(null);
  const [graphQuery, setGraphQuery] = useState("");
  const [comparison, setComparison] = useState<Comparison[]>([]);
  const [query, setQuery] = useState("");
  const [answer, setAnswer] = useState<AssistantAnswer | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await apiRequest(path, init);
    const body = response.status === 204 ? null : await response.json();
    if (!response.ok) {
      throw new Error(body?.detail || "The request could not be completed.");
    }
    return body as T;
  }

  async function reload() {
    setError("");
    if (view === "paper") {
      if (!Number.isInteger(paperId) || paperId <= 0) {
        setError("Invalid paper identifier.");
        return;
      }
      const [paperResult, analysisResult, notesResult] = await Promise.all([
        requestJson<Paper & { extracted_text: string }>(`/papers/${paperId}`),
        requestJson<{ analysis: Record<string, unknown> }>(`/papers/${paperId}/analysis`),
        requestJson<Note[]>(`/library/papers/${paperId}/notes`),
      ]);
      setPaper(paperResult);
      setAnalysis(analysisResult.analysis);
      setNotes(notesResult);
      return;
    }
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
      const [overview, gapResults] = await Promise.all([
        requestJson<Analytics>("/analytics/overview?days=30"),
        requestJson<typeof gaps>("/analytics/research-gaps"),
      ]);
      setAnalytics(overview);
      setGaps(gapResults);
    }
  }

  useEffect(() => {
    if (!accessToken) return;
    void reload().catch(reason => {
      setError(reason instanceof Error ? reason.message : "The page could not be loaded.");
    });
  }, [accessToken, view, paperId]);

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
        body: JSON.stringify({ name: folderName, color: "violet" }),
      });
      setFolderName("");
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

  const graphPoints = (graph?.nodes || []).slice(0, 80).map((node, index, nodes) => {
    const radius = Math.sqrt((index + 1) / Math.max(1, nodes.length)) * 258;
    const angle = index * 2.39996 - Math.PI / 2;
    return {
      node,
      x: 450 + Math.cos(angle) * radius,
      y: 280 + Math.sin(angle) * radius * 0.72,
    };
  }).filter(point => !graphQuery || point.node.name.toLowerCase().includes(graphQuery.toLowerCase()));
  const graphPositions = new Map(graphPoints.map(point => [point.node.id, point]));
  const selectedGraphNode = graph?.nodes.find(node => node.id === selectedGraphNodeId);

  if (!accessToken) {
    return <main className="feature-shell"><p>Sign in to your workspace to view this page.</p><Link href="/">Go to sign in</Link></main>;
  }

  return (
    <main className="feature-shell">
      <header className="feature-header">
        <Link className="feature-brand" href="/">ResearchGraph</Link>
        <nav aria-label="Research workspace">{navigation.map(item => <Link key={item.href} href={item.href}>{item.label}</Link>)}</nav>
        <span>{user?.tenant_name}</span>
      </header>
      <div className="feature-content">
        {error && <p className="feature-error" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></p>}
        {view === "papers" && <>
          <header className="feature-title"><div><span>LIBRARY</span><h1>Research papers</h1><p>Upload, search, save, and review papers in your workspace.</p></div><form onSubmit={event => void uploadPaper(event)}><input type="file" name="paper" accept="application/pdf" required /><button disabled={busy}>{busy ? "Uploading…" : "Upload PDF"}</button></form></header>
          <div className="feature-paper-list">{papers.map(item => <article className="feature-card" key={item.id}><div><span className="feature-status">{item.status} · {item.page_count} pages</span><h2><Link href={`/papers/${item.id}`}>{item.title}</Link></h2><p>{item.filename}</p></div>          <div className="feature-actions"><button onClick={() => void changePaperState(item, "is_saved").catch(reason => setError(reason.message))}>{item.is_saved ? "Unsave" : "Save"}</button><button onClick={() => void changePaperState(item, "is_read").catch(reason => setError(reason.message))}>{item.is_read ? "Mark unread" : "Mark read"}</button><button aria-pressed={item.feedback === "positive"} onClick={() => void sendFeedback(item, "positive").catch(reason => setError(reason.message))}>Useful</button><button aria-pressed={item.feedback === "negative"} onClick={() => void sendFeedback(item, "negative").catch(reason => setError(reason.message))}>Not useful</button></div></article>)}{papers.length === 0 && <p className="feature-empty">No papers yet. Upload a PDF to begin.</p>}</div>
        </>}
        {view === "paper" && paper && <PaperDetail paper={paper} analysis={analysis} notes={notes} noteText={noteText} setNoteText={setNoteText} editingNoteId={editingNoteId} setEditingNoteId={setEditingNoteId} saveNote={saveNote} deleteNote={deleteNote} />}
        {view === "graph" && <><header className="feature-title"><div><span>KNOWLEDGE GRAPH</span><h1>Connected research entities</h1><p>{graph?.node_count || 0} entities · {graph?.edge_count || 0} evidence-linked relationships</p></div><input className="graph-filter" value={graphQuery} onChange={event => setGraphQuery(event.target.value)} placeholder="Find an entity" aria-label="Find a graph entity" /></header><div className="feature-graph-layout"><div className="feature-graph"><svg viewBox="0 0 900 560" role="img" aria-label="Knowledge graph of papers and concepts">{(graph?.edges || []).map(edge => { const source = graphPositions.get(edge.source); const target = graphPositions.get(edge.target); return source && target ? <line key={edge.id} x1={source.x} y1={source.y} x2={target.x} y2={target.y}><title>{edge.type}</title></line> : null; })}{graphPoints.map(({ node, x, y }) => <g key={node.id} role="button" tabIndex={0} aria-label={`${node.type}: ${node.name}`} onClick={() => setSelectedGraphNodeId(node.id)} onKeyDown={event => { if (event.key === "Enter" || event.key === " ") setSelectedGraphNodeId(node.id); }}><circle cx={x} cy={y} r={selectedGraphNodeId === node.id ? 11 : 8} /><text x={x} y={y + 22}>{node.name.length > 24 ? `${node.name.slice(0, 23)}…` : node.name}</text></g>)}</svg></div><aside className="feature-card graph-evidence-panel"><h2>{selectedGraphNode?.name || "Select an entity"}</h2>{selectedGraphNode ? <>{selectedGraphNode.evidence.map((item, index) => <blockquote key={`${item.page}-${index}`}>{item.text}<small>Page {item.page}</small></blockquote>)}</> : <p>Choose a node to inspect the evidence retained from source pages.</p>}</aside></div></>}
        {view === "assistant" && <><header className="feature-title"><div><span>GRAPHRAG RESEARCH ASSISTANT</span><h1>Ask across your papers</h1><p>Answers are assembled from retrieved passages and validated citations.</p></div></header><form className="feature-query" onSubmit={event => void askAssistant(event)}><textarea value={query} onChange={event => setQuery(event.target.value)} minLength={3} maxLength={2000} placeholder="Ask a question about your research library" required /><button disabled={busy}>{busy ? "Searching…" : "Ask assistant"}</button></form>{answer && <article className="feature-card answer-card"><span>{answer.answer_method.replaceAll("_", " ")}</span><p>{answer.answer}</p><div className="feature-citations">{answer.citations.map(citation => <blockquote key={citation.chunk_id}><b>{citation.paper_title} · page {citation.page}</b><p>{citation.quote}</p></blockquote>)}</div></article>}</>}
        {view === "compare" && <><header className="feature-title"><div><span>COMPARISON WORKSPACE</span><h1>Compare papers</h1><p>Select two to ten papers to compare evidence across studies.</p></div><button onClick={() => void comparePapers()} disabled={busy || selectedPaperIds.length < 2 || selectedPaperIds.length > 10}>{busy ? "Comparing…" : `Compare ${selectedPaperIds.length}`}</button></header><div className="feature-paper-list">{papers.map(item => <label className="feature-card select-paper" key={item.id}><input type="checkbox" checked={selectedPaperIds.includes(item.id)} onChange={() => setSelectedPaperIds(current => current.includes(item.id) ? current.filter(id => id !== item.id) : current.length < 10 ? [...current, item.id] : current)} /><span>{item.title}</span></label>)}</div><div className="feature-grid comparison-results">{comparison.map(result => <article className="feature-card" key={result.paper_id}><span>{result.methodology.primary_methodology.replaceAll("_", " ")}</span><h2>{result.title}</h2>{(["research_objectives", "research_findings", "research_gaps", "limitations_and_future_work"] as const).map(key => <section key={key}><h3>{key.replaceAll("_", " ")}</h3>{result[key].map((item, index) => <blockquote key={`${key}-${index}`}>{item.text}<small>Page {item.page}</small></blockquote>)}</section>)}</article>)}</div></>}
        {view === "analytics" && <><header className="feature-title"><div><span>PORTFOLIO ANALYTICS</span><h1>Research activity</h1><p>Workspace-level trends and graph-derived concepts.</p></div></header><div className="feature-metrics">{[["Papers", analytics?.total_papers], ["Indexed", analytics?.indexed_papers], ["Graph analyzed", analytics?.graph_analyzed_papers]].map(([label, value]) => <article className="feature-card" key={label}><span>{label}</span><b>{value ?? "—"}</b></article>)}</div><section className="feature-card"><h2>Recent uploads</h2>{(analytics?.upload_trend || []).map(point => <div className="feature-bar" key={point.date}><span>{point.date}</span><i style={{ width: `${Math.min(100, point.count * 14)}%` }} /><b>{point.count}</b></div>)}</section><div className="feature-grid">{gaps.map((gap, index) => <article className="feature-card" key={`${gap.statement}-${index}`}><span>GAP CANDIDATE · {gap.supporting_papers} PAPERS</span><h2>{gap.statement}</h2>{gap.evidence.slice(0, 2).map((evidence, evidenceIndex) => <blockquote key={`${evidence.paper_title}-${evidenceIndex}`}>{evidence.text}<small>{evidence.paper_title} · p. {evidence.page}</small></blockquote>)}</article>)}</div></>}
        {view === "researchers" && <><header className="feature-title"><div><span>WORKSPACE AUTHORS</span><h1>Researchers</h1><p>Follow authors found in your papers; recommendations stay within this workspace.</p></div></header><div className="feature-grid">{researchers.map(researcher => <article className="feature-card" key={researcher.id}><span>{researcher.paper_count} papers in this workspace</span><h2>{researcher.name}</h2><button onClick={() => void toggleFollow(researcher)}>{researcher.followed ? "Following · unfollow" : "Follow"}</button></article>)}</div><h2 className="feature-subheading">Followed-author feed</h2><div className="feature-grid">{feed.map(item => <article className="feature-card" key={item.id}><span>Recommended by {item.recommended_by.join(", ")}</span><h2><Link href={`/papers/${item.id}`}>{item.title}</Link></h2>{item.provenance.map((evidence, index) => <blockquote key={`${evidence.author}-${index}`}>{evidence.text}<small>{evidence.author} · p. {evidence.page}</small></blockquote>)}</article>)}</div></>}
        {view === "folders" && <><header className="feature-title"><div><span>PRIVATE COLLECTIONS</span><h1>Paper folders</h1><p>Your folders and their memberships are visible only to you.</p></div></header><form className="feature-query folder-create" onSubmit={event => void saveFolder(event)}><input value={folderName} onChange={event => setFolderName(event.target.value)} maxLength={80} placeholder="New collection name" required /><button>Create collection</button></form><div className="feature-grid">{folders.map(folder => <article className="feature-card" key={folder.id}><header className="folder-card-heading"><div><span>{folder.paper_count} papers</span><h2>{folder.name}</h2></div><button onClick={() => void deleteFolder(folder.id)}>Delete</button></header>{folder.paper_ids.map(id => <div className="folder-paper-link" key={id}><Link href={`/papers/${id}`}>{papers.find(item => item.id === id)?.title || `Paper ${id}`}</Link><button onClick={() => void changeFolderMembership(folder.id, id, false)}>Remove</button></div>)}<label>Add paper<select defaultValue="" onChange={event => { const id = Number(event.target.value); event.target.value = ""; if (id) void changeFolderMembership(folder.id, id, true); }}><option value="" disabled>Select paper</option>{papers.filter(item => !folder.paper_ids.includes(item.id)).map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label></article>)}</div></>}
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
  const analysisData = analysis as {
    methodology?: { primary_methodology?: string };
    research_objectives?: Evidence[];
    research_findings?: Evidence[];
    research_gaps?: Evidence[];
    limitations_and_future_work?: Evidence[];
    author_contributions?: Evidence[];
  } | null;
  return <><header className="feature-title"><div><span>PAPER ANALYSIS · {paper.page_count} PAGES</span><h1>{paper.title}</h1><p>{paper.filename} · {analysisData?.methodology?.primary_methodology?.replaceAll("_", " ")}</p></div><Link href="/papers">Back to papers</Link></header><div className="feature-grid">{[
    ["Objectives", analysisData?.research_objectives],
    ["Findings", analysisData?.research_findings],
    ["Research gaps", analysisData?.research_gaps],
    ["Limitations", analysisData?.limitations_and_future_work],
    ["Author contributions", analysisData?.author_contributions],
  ].map(([label, items]) => <article className="feature-card" key={label as string}><h2>{label as string}</h2>{((items || []) as Evidence[]).map((item, index) => <blockquote key={`${label}-${index}`}>{item.text}<small>Page {item.page}</small></blockquote>)}</article>)}</div><section className="feature-card paper-notes"><h2>Private notes</h2><form className="feature-query" onSubmit={saveNote}><textarea value={noteText} onChange={event => setNoteText(event.target.value)} maxLength={4000} placeholder="A note visible only to you" required /><button>{editingNoteId === null ? "Add note" : "Update note"}</button>{editingNoteId !== null && <button type="button" onClick={() => { setEditingNoteId(null); setNoteText(""); }}>Cancel</button>}</form>{notes.map(note => <blockquote key={note.id}>{note.text}<small>Updated {new Date(note.updated_at).toLocaleString()}</small><span className="note-actions"><button onClick={() => { setEditingNoteId(note.id); setNoteText(note.text); }}>Edit</button><button onClick={() => deleteNote(note.id)}>Delete</button></span></blockquote>)}</section></>;
}
