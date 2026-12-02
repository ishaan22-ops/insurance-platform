// Thin fetch wrapper: bearer token, JSON/multipart bodies, and the platform's error envelope
// ({ error: { code, message, correlation_id, details? } }) turned into ApiError.

export interface FieldError {
  field: string;
  message: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: FieldError[];
  readonly correlationId: string | null;

  constructor(status: number, code: string, message: string, details: FieldError[] = [],
              correlationId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.correlationId = correlationId;
  }

  /** Field-level messages keyed by dotted field path (e.g. "address.pincode"). */
  fieldErrors(): Record<string, string> {
    return Object.fromEntries(this.details.map((d) => [d.field, d.message]));
  }
}

let token: string | null = null;
let onUnauthorized: (() => void) | null = null;

export function setToken(value: string | null): void {
  token = value;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

type Body = { json?: unknown; form?: FormData };

export async function request<T>(method: string, path: string, body: Body = {}): Promise<T> {
  const response = await send(method, path, body);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function requestBlob(path: string): Promise<Blob> {
  return (await send("GET", path, {})).blob();
}

async function send(method: string, path: string, body: Body): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body.form) {
    payload = body.form; // the browser sets the multipart boundary
  } else if (body.json !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body.json);
  }

  let response: Response;
  try {
    response = await fetch(path, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Could not reach the server. Is the platform running?");
  }
  if (response.ok) return response;

  // Only an authenticated request that is refused means the session ended.
  if (response.status === 401 && token && onUnauthorized) onUnauthorized();
  throw await toApiError(response);
}

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const data = await response.json();
    const error = data?.error;
    if (error?.code) {
      return new ApiError(response.status, error.code, error.message, error.details ?? [],
                          error.correlation_id ?? null);
    }
  } catch {
    // not JSON (e.g. proxy error page)
  }
  const message = response.status >= 500
    ? "The service is unavailable right now. Please try again."
    : `Request failed (${response.status})`;
  return new ApiError(response.status, `HTTP_${response.status}`, message);
}
