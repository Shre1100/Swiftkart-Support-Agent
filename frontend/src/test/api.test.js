import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, request } from "../api.js";

const okResponse = (body) => ({ ok: true, json: () => Promise.resolve(body) });

afterEach(() => vi.restoreAllMocks());

describe("request", () => {
  it("returns parsed JSON on success", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(okResponse({ a: 1 }));
    expect(await request("/health")).toEqual({ a: 1 });
    expect(globalThis.fetch.mock.calls[0][0]).toMatch(/\/health$/);
  });

  it("turns a server error into an ApiError with the server's message", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false, status: 404, statusText: "Not Found", json: () => Promise.resolve({ detail: "order not found" }),
    });
    await expect(request("/x")).rejects.toMatchObject({ message: "order not found", status: 404 });
  });

  it("falls back to the status text when the error body is not JSON", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false, status: 500, statusText: "Server Error", json: () => Promise.reject(new Error("no json")),
    });
    await expect(request("/x")).rejects.toMatchObject({ message: "Server Error", status: 500 });
  });

  it("explains a network failure in plain words", async () => {
    globalThis.fetch = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    const err = await request("/x").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.message).toMatch(/Cannot reach the server/);
  });
});

describe("api helpers", () => {
  it("sends unticked checkboxes (false) but skips empty filters", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(okResponse({ total: 0, items: [] }));
    await api.tickets({ category: "", flag: "hinglish", include_duplicates: false, limit: 100 });
    const url = globalThis.fetch.mock.calls[0][0];
    expect(url).toContain("flag=hinglish");
    expect(url).toContain("include_duplicates=false");
    expect(url).toContain("limit=100");
    expect(url).not.toContain("category");
  });

  it("posts chat messages with the conversation id", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(okResponse({}));
    await api.chat("hello", 7);
    const [, opts] = globalThis.fetch.mock.calls[0];
    expect(opts.method).toBe("POST");
    expect(JSON.parse(opts.body)).toEqual({ message: "hello", conversation_id: 7 });
  });

  it("uploads a file as form data without forcing a JSON content type", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(okResponse({}));
    await api.upload(new File(["a,b"], "t.csv", { type: "text/csv" }));
    const [, opts] = globalThis.fetch.mock.calls[0];
    expect(opts.body).toBeInstanceOf(FormData);
    expect(opts.headers).toEqual({});
  });

  it("filters escalations by status only when one is given", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(okResponse({ items: [] }));
    await api.escalations("open");
    await api.escalations("");
    expect(globalThis.fetch.mock.calls[0][0]).toContain("?status=open");
    expect(globalThis.fetch.mock.calls[1][0]).not.toContain("status");
  });
});
