import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "./api";

function mockFetch(status: number, body: string, contentType = "application/json") {
  const fn = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
    new Response(body === "" ? null : body, { status, headers: { "Content-Type": contentType } }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

async function caught(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p;
  } catch (e) {
    expect(e).toBeInstanceOf(ApiError);
    return e as ApiError;
  }
  throw new Error("expected the request to fail");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api client", () => {
  it("GETs JSON under /wishlists/api with same-origin credentials", async () => {
    const fetch = mockFetch(200, '{"ok": true}');
    await expect(api.get("/health")).resolves.toEqual({ ok: true });
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/wishlists/api/health");
    expect(init?.method).toBe("GET");
    expect(init?.credentials).toBe("same-origin");
    expect(init?.body).toBeUndefined();
  });

  it("sends JSON bodies on writes", async () => {
    const fetch = mockFetch(200, '{"ignored": true}');
    await api.put("/ignores/4", { ignored: true });
    const [, init] = fetch.mock.calls[0];
    expect(init?.method).toBe("PUT");
    expect(init?.body).toBe('{"ignored":true}');
    expect((init?.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("sends an empty object when a POST has no body", async () => {
    const fetch = mockFetch(200, '{"member": true}');
    await api.post("/join/abc");
    expect(fetch.mock.calls[0][1]?.body).toBe("{}");
  });

  it("returns undefined for an empty success body", async () => {
    mockFetch(204, "");
    await expect(api.del("/items/3/claim")).resolves.toBeUndefined();
  });

  it("maps the API error shape to ApiError", async () => {
    mockFetch(409, '{"error": "already_claimed", "message": "Someone has already claimed this."}');
    const e = await caught(api.post("/items/3/claim"));
    expect(e.status).toBe(409);
    expect(e.code).toBe("already_claimed");
    expect(e.message).toBe("Someone has already claimed this.");
  });

  it("falls back to a generic error when the body isn't the API shape", async () => {
    mockFetch(502, "<html>Bad Gateway</html>", "text/html");
    const e = await caught(api.get("/me"));
    expect(e.status).toBe(502);
    expect(e.code).toBe("http_502");
    expect(e.message).toMatch(/something went wrong/i);
  });

  it("rejects a success response that isn't JSON", async () => {
    mockFetch(200, "<html>sign in</html>", "text/html");
    const e = await caught(api.get("/me"));
    expect(e.code).toBe("bad_response");
  });

  it("maps a network failure to status 0", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }));
    const e = await caught(api.get("/me"));
    expect(e.status).toBe(0);
    expect(e.code).toBe("network");
  });
});
