import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "../src/app/auth-provider";

function wrapper({ children }: { children: ReactNode }) {
  return <AuthProvider>{children}</AuthProvider>;
}

describe("AuthProvider", () => {
  it("restores a session after reload and renews expired access tokens", async () => {
    let refreshCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/auth/session/refresh")) {
        refreshCount += 1;
        if (refreshCount === 1) return new Response(null, { status: 401 });
        return Response.json({
          access_token: "access-2",
          user: {
            id: 1,
            email: "researcher@example.com",
            tenant_id: 1,
            tenant_name: "Workspace",
            tenant_slug: "workspace",
            role: "member",
          },
        });
      }
      if (url.endsWith("/auth/session/login")) {
        return Response.json({
          user: {
            id: 1,
            email: "researcher@example.com",
            tenant_id: 1,
            tenant_name: "Workspace",
            tenant_slug: "workspace",
            role: "member",
          },
          access_token: "access-1",
        });
      }
      const authorization = new Headers(init?.headers).get("Authorization");
      return authorization === "Bearer access-2"
        ? Response.json({ status: "ok" })
        : new Response(null, { status: 401 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.isInitializing).toBe(false));
    await act(async () => {
      await result.current.signIn("researcher@example.com", "password");
    });

    let response: Response | undefined;
    await act(async () => {
      response = await result.current.apiRequest("/papers");
    });

    expect(response?.status).toBe(200);
    expect(result.current.accessToken).toBe("access-2");
    expect(result.current.user?.email).toBe("researcher@example.com");
    expect(fetchMock).toHaveBeenCalledTimes(5);
    expect(fetchMock.mock.calls[0][1]?.credentials).toBe("include");
    expect(new Headers(fetchMock.mock.calls[2][1]?.headers).get("Authorization"))
      .toBe("Bearer access-1");
    expect(fetchMock.mock.calls[3][1]?.credentials).toBe("include");
    expect(new Headers(fetchMock.mock.calls[4][1]?.headers).get("Authorization"))
      .toBe("Bearer access-2");
  });

  it("restores a browser session from its refresh cookie on mount", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => Response.json({
        access_token: "restored-access",
        user: {
          id: 2,
          email: "reader@example.com",
          tenant_id: 7,
          tenant_name: "Archive",
          tenant_slug: "archive",
          role: "member",
        },
      }));
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.isInitializing).toBe(false));

    expect(result.current.accessToken).toBe("restored-access");
    expect(result.current.user?.tenant_slug).toBe("archive");
    expect(String(fetchMock.mock.calls[0][0])).toContain("/auth/session/refresh");
    expect(fetchMock.mock.calls[0][1]?.credentials).toBe("include");
  });
});
