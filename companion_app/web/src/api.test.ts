import { afterEach, describe, expect, test, vi } from "vitest";
import { ApiError, publishStatus, readable } from "./api";

/**
 * What a failure looks like to whoever is reading it.
 *
 * Both of these were wrong in ways only visible on screen: a page left open
 * while the backend was down reported "TypeError: Failed to fetch", and a
 * refused write showed the raw body, braces and all.
 */
describe("what a failed call says", () => {
  test("nothing answering is its own kind, not an error message", () => {
    const failure = new ApiError("offline", "/api/entities");
    expect(failure.kind).toBe("offline");
    expect(failure.plain).toBe("The editor cannot reach its backend.");
  });

  test("a refusal gives the backend's own reason, unwrapped", () => {
    const failure = new ApiError(
      "refused", "/api/categories", 409,
      JSON.stringify({ detail: "'Locations' already exists" }),
    );
    expect(failure.plain).toBe("'Locations' already exists");
  });

  test("a body that is not JSON is shown as it came", () => {
    const failure = new ApiError("refused", "/api/entities/x", 500, "Server Error");
    expect(failure.plain).toBe("Server Error");
  });

  test("a refusal with no body still says something", () => {
    const failure = new ApiError("refused", "/api/entities/x", 500, "");
    expect(failure.plain).toContain("500");
  });

  test("readable passes anything else through without the class name", () => {
    expect(readable(new Error("plain trouble"))).toBe("plain trouble");
    expect(readable("a bare string")).toBe("a bare string");
  });

  test("readable prefers the reason to the exception", () => {
    const failure = new ApiError("offline", "/api/health");
    expect(readable(failure)).toBe("The editor cannot reach its backend.");
  });
});

/**
 * A 502 has two sources. The proxy in front of the backend sends one when
 * nothing is listening; the backend sends one, with its reason, when World
 * Anvil could not be reached or offline mode refused the call. Only the
 * first is the backend being gone.
 */
describe("a 502", () => {
  afterEach(() => vi.unstubAllGlobals());

  function answering(status: number, body: string) {
    vi.stubGlobal("fetch", vi.fn(() =>
      Promise.resolve(new Response(body, { status }))));
  }

  test("from the proxy, with nothing behind it, is the backend being gone", async () => {
    answering(502, "<html><body>502 Bad Gateway</body></html>");
    const failure = await publishStatus("norland").catch((e: unknown) => e);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).kind).toBe("offline");
  });

  test("from the backend, with its reason, is the reason", async () => {
    const reason = "Offline mode: this copy of the app does not contact World Anvil.";
    answering(502, JSON.stringify({ detail: reason }));
    const failure = await publishStatus("norland").catch((e: unknown) => e);
    expect((failure as ApiError).kind).toBe("refused");
    expect(readable(failure)).toBe(reason);
  });
});
