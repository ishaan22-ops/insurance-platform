import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, request, setToken, setUnauthorizedHandler } from "./client";

function reply(status: number, body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

/** Resolves with the ApiError a request rejected with (fails the test if it succeeded). */
function failure(promise: Promise<unknown>): Promise<ApiError> {
  return promise.then(
    () => { throw new Error("expected the request to fail"); },
    (e: unknown) => e as ApiError,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  setToken(null);
  setUnauthorizedHandler(null);
});

describe("api client", () => {
  it("sends the bearer token and JSON body", async () => {
    const fetch = reply(200, { ok: true });
    vi.stubGlobal("fetch", fetch);
    setToken("tok");
    await request("POST", "/api/v1/x", { json: { a: 1 } });
    const [, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer tok");
    expect(init.body).toBe('{"a":1}');
  });

  it("turns the error envelope into ApiError with field details", async () => {
    vi.stubGlobal("fetch", reply(422, {
      error: { code: "VALIDATION_ERROR", message: "Request validation failed", correlation_id: "c1",
               details: [{ field: "address.pincode", message: "bad" }] },
    }));
    const error = await failure(request("GET", "/x"));
    expect(error).toBeInstanceOf(ApiError);
    expect(error.code).toBe("VALIDATION_ERROR");
    expect(error.fieldErrors()).toEqual({ "address.pincode": "bad" });
    expect(error.correlationId).toBe("c1");
  });

  it("calls the unauthorized handler only for authenticated requests", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal("fetch", reply(401, { error: { code: "INVALID_CREDENTIALS", message: "no" } }));
    await request("POST", "/login").catch(() => undefined); // anonymous: wrong password, not expiry
    expect(handler).not.toHaveBeenCalled();
    setToken("expired");
    await request("GET", "/me").catch(() => undefined);
    expect(handler).toHaveBeenCalledOnce();
  });

  it("reports network failures and non-JSON errors readably", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("fetch failed"); }));
    expect((await failure(request("GET", "/x"))).code).toBe("NETWORK_ERROR");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>Bad gateway</html>", { status: 502 })));
    const error = await failure(request("GET", "/x"));
    expect(error.code).toBe("HTTP_502");
    expect(error.message).toMatch(/unavailable/);
  });
});
