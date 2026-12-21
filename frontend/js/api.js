/**
 * Shared API client for the QuickBasket backend.
 * Adds the Clerk Bearer token and turns failures into readable errors.
 */
export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function joinUrl(baseUrl, path) {
  if (!baseUrl) return path;
  return `${String(baseUrl).replace(/\/+$/, "")}${path.startsWith("/") ? path : `/${path}`}`;
}

export function createApiClient({
  getToken = async () => null,
  baseUrl = "",
  fetchImpl = globalThis.fetch,
} = {}) {
  async function request(path, { method = "GET", body, auth = true } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (auth) {
      const token = await getToken();
      if (token) headers.Authorization = `Bearer ${token}`;
    }

    let response;
    try {
      response = await fetchImpl(joinUrl(baseUrl, path), {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (error) {
      throw new ApiError("Could not reach the server. Check your connection.", 0);
    }

    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      data = null;
    }

    if (response.status === 401) {
      throw new ApiError("Please sign in again.", 401);
    }
    if (!response.ok) {
      const detail =
        data && typeof data.detail === "string"
          ? data.detail
          : `Request failed (${response.status})`;
      throw new ApiError(detail, response.status);
    }
    return data;
  }

  return {
    config: () => request("/api/config", { auth: false }),
    chat: (threadId, message) =>
      request("/chat", {
        method: "POST",
        body: { thread_id: threadId, message },
      }),
    approve: (threadId, decision, reason) =>
      request("/approve", {
        method: "POST",
        body: { thread_id: threadId, decision, reason },
      }),
    tickets: () => request("/tickets"),
    refunds: () => request("/refunds"),
    logsSummary: () => request("/logs/summary"),
  };
}
