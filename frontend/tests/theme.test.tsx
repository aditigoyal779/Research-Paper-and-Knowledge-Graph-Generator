import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "../src/app/auth-provider";

function ThemeProbe() {
  const { theme, toggleTheme } = useAuth();
  return (
    <div>
      <span>{theme}</span>
      <button onClick={toggleTheme}>Toggle theme</button>
    </div>
  );
}

describe("shared color theme", () => {
  beforeEach(() => {
    window.localStorage.clear();
    delete document.documentElement.dataset.theme;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 401 })));
  });

  it("restores the saved theme and persists changes for every route", async () => {
    window.localStorage.setItem("researchgraph-theme", "dark");
    render(
      <AuthProvider>
        <ThemeProbe />
      </AuthProvider>,
    );

    expect(await screen.findByText("dark")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Toggle theme" }));

    expect(await screen.findByText("light")).toBeInTheDocument();
    expect(window.localStorage.getItem("researchgraph-theme")).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
  });
});
