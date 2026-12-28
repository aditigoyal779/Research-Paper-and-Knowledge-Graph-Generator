import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  paperId: "",
  accessToken: "access-token",
  signIn: vi.fn(),
  theme: "light" as "light" | "dark",
  toggleTheme: vi.fn(),
}));

vi.mock("../src/app/auth-provider", () => ({
  useAuth: () => ({
    accessToken: mocks.accessToken,
    user: {
      id: 1,
      email: "researcher@example.com",
      tenant_id: 1,
      tenant_name: "Research workspace",
      tenant_slug: "research",
      role: "admin",
    },
    isInitializing: false,
    theme: mocks.theme,
    toggleTheme: mocks.toggleTheme,
    apiRequest: mocks.apiRequest,
    signIn: mocks.signIn,
    signOut: vi.fn(),
  }),
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: mocks.paperId }),
}));

import { FeaturePage } from "../src/app/feature-page";
import Home from "../src/app/page";

describe("feature page workflows", () => {
  beforeEach(() => {
    mocks.apiRequest.mockReset();
    mocks.apiRequest.mockResolvedValue(new Response(null, { status: 204 }));
    mocks.paperId = "";
    mocks.accessToken = "access-token";
    mocks.signIn.mockReset();
    mocks.signIn.mockResolvedValue(undefined);
    mocks.theme = "light";
    mocks.toggleTheme.mockReset();
  });

  it("uses the shared dark theme and exposes a toggle on feature routes", () => {
    mocks.theme = "dark";
    render(<FeaturePage view="account" />);

    expect(document.querySelector(".feature-shell")).toHaveClass("theme-dark");
    fireEvent.click(screen.getByRole("button", { name: "Switch to light mode" }));
    expect(mocks.toggleTheme).toHaveBeenCalledOnce();
  });

  it("creates a workspace account from the sign-in screen and signs in", async () => {
    mocks.accessToken = "";
    mocks.apiRequest.mockResolvedValue(Response.json({
      id: 2,
      email: "new@example.com",
      tenant_id: 3,
      tenant_name: "New Lab",
      tenant_slug: "new-lab-a1b2c3d4",
      role: "admin",
    }, { status: 201 }));

    render(<Home />);

    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    fireEvent.change(screen.getByLabelText("Workspace name"), {
      target: { value: "New Lab" },
    });
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "new@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "new-account-password-123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledWith(
      "/auth/register",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          email: "new@example.com",
          password: "new-account-password-123",
          workspace_name: "New Lab",
        }),
      }),
    ));
    expect(mocks.signIn).toHaveBeenCalledWith("new@example.com", "new-account-password-123");
  });

  it("validates confirmation and submits the current and new passwords", async () => {
    render(<FeaturePage view="account" />);

    fireEvent.change(screen.getByLabelText("Current password"), {
      target: { value: "current-password-123" },
    });
    fireEvent.change(screen.getByLabelText("New password"), {
      target: { value: "replacement-password-456" },
    });
    fireEvent.change(screen.getByLabelText("Confirm new password"), {
      target: { value: "different-password-789" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Change password" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("do not match");
    expect(mocks.apiRequest).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Confirm new password"), {
      target: { value: "replacement-password-456" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Change password" }));

    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledWith(
      "/auth/password/change",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          current_password: "current-password-123",
          new_password: "replacement-password-456",
        }),
      }),
    ));
    expect(await screen.findByRole("status")).toHaveTextContent("Password changed.");
  });

  it("renders imported metadata without requesting PDF analysis", async () => {
    mocks.paperId = "7";
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path === "/papers/7") {
        return Response.json({
          id: 7,
          title: "Metadata-only study",
          filename: null,
          page_count: 0,
          status: "metadata_only",
          created_at: "2026-12-27T00:00:00Z",
          is_read: false,
          is_saved: false,
          feedback: null,
          folder_ids: [],
          source: "openalex",
          source_id: "W123",
          doi: null,
          publication_year: 2025,
          publication_type: "article",
          cited_by_count: 3,
          authors: ["Jane Smith"],
          topics: [],
          abstract: "A source-provided abstract.",
          landing_url: "https://example.org/paper",
          pdf_url: null,
          extracted_text: "",
        });
      }
      if (path === "/library/papers/7/notes") return Response.json([]);
      return new Response(null, { status: 204 });
    });

    render(<FeaturePage view="paper" />);

    expect(await screen.findByText(/contains metadata only/)).toBeInTheDocument();
    expect(mocks.apiRequest).not.toHaveBeenCalledWith(
      "/papers/7/analysis",
      expect.anything(),
    );
  });

  it("renders authors and extracted evidence categories for a processed paper", async () => {
    mocks.paperId = "8";
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path === "/papers/8") {
        return Response.json({
          id: 8,
          title: "Evidence study",
          filename: "evidence.pdf",
          page_count: 2,
          status: "processed",
          created_at: "2026-12-27T00:00:00Z",
          is_read: false,
          is_saved: false,
          feedback: null,
          folder_ids: [],
          source: "upload",
          source_id: null,
          doi: null,
          publication_year: null,
          publication_type: null,
          cited_by_count: 0,
          authors: [],
          topics: [],
          abstract: null,
          landing_url: null,
          pdf_url: null,
          extracted_text: "Evidence text",
        });
      }
      if (path === "/papers/8/analysis") {
        return Response.json({
          analysis: {
            authors: [{ name: "Jane Researcher", evidence: "Jane Researcher", page: 1 }],
            author_extraction_method: "local_ner",
            methodology: {
              primary_methodology: "experimental",
              evidence: [{ methodology: "experimental", text: "We ran an experiment.", page: 1 }],
              classification_note: "Heuristic classification.",
            },
            research_objectives: [{ text: "Evaluate graph retrieval.", page: 1 }],
            research_problems: [{ text: "Prior retrieval misses evidence.", page: 1 }],
            research_findings: [{ text: "Evidence improved retrieval.", page: 2 }],
            research_gaps: [{ text: "Generalization needs study.", page: 2 }],
            limitations_and_future_work: [{ text: "The dataset was small.", page: 2 }],
            author_contributions: [{ text: "We introduce a graph index.", page: 1 }],
            algorithms_and_methods: [{ name: "GraphRank", evidence: "GraphRank was evaluated.", page: 1 }],
            datasets: [{ name: "ResearchQA", evidence: "We use ResearchQA.", page: 1 }],
            evaluation_metrics: [{ name: "Accuracy", evidence: "Accuracy was measured.", page: 2 }],
          },
        });
      }
      if (path === "/library/papers/8/notes") return Response.json([]);
      return new Response(null, { status: 204 });
    });

    render(<FeaturePage view="paper" />);

    expect(await screen.findByText("Jane Researcher")).toBeInTheDocument();
    expect(screen.getAllByText(/GraphRank/)).toHaveLength(2);
    expect(screen.getAllByText(/ResearchQA/)).toHaveLength(2);
    expect(screen.getAllByText(/Accuracy/)).toHaveLength(2);
    expect(screen.getByText("Generalization needs study.")).toBeInTheDocument();
  });

  it("shows research problems and methods, datasets, and metrics in comparison results", async () => {
    mocks.apiRequest.mockImplementation(async (path: string) => {
      if (path === "/papers") {
        return Response.json([
          { id: 1, title: "Study one", status: "processed" },
          { id: 2, title: "Study two", status: "processed" },
        ]);
      }
      if (path === "/analytics/compare") {
        return Response.json({
          papers: [1, 2].map(paper_id => ({
            paper_id,
            title: `Study ${paper_id}`,
            methodology: { primary_methodology: "experimental" },
            research_objectives: [],
            research_problems: [{ text: "Evidence selection is inconsistent.", page: 1 }],
            research_findings: [],
            research_gaps: [],
            limitations_and_future_work: [],
            author_contributions: [],
            algorithms_and_methods: [{ name: "GraphRank", evidence: "GraphRank used.", page: 1 }],
            datasets: [{ name: "ResearchQA", evidence: "ResearchQA used.", page: 1 }],
            evaluation_metrics: [{ name: "Accuracy", evidence: "Accuracy measured.", page: 2 }],
          })),
        });
      }
      return new Response(null, { status: 204 });
    });

    render(<FeaturePage view="compare" />);

    fireEvent.click((await screen.findAllByRole("checkbox"))[0]);
    fireEvent.click(screen.getAllByRole("checkbox")[1]);
    fireEvent.click(screen.getByRole("button", { name: "Compare 2" }));

    expect(await screen.findAllByText("Evidence selection is inconsistent.")).toHaveLength(2);
    expect(screen.getAllByText(/GraphRank/)).toHaveLength(4);
    expect(screen.getAllByText(/ResearchQA/)).toHaveLength(4);
    expect(screen.getAllByText(/Accuracy/)).toHaveLength(4);
  });
});
