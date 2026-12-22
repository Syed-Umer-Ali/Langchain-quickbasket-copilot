/* QuickBasket customer chat API client. No secrets; token lives in sessionStorage. */

export function createApi({
  baseUrl = "",
  fetchImpl = (...args) => fetch(...args),
  storage = window.sessionStorage,
  tokenKey = "qb_token"
} = {}) {
  const root = String(baseUrl || "").replace(/\/+$/, "");

  function getToken() {
    try {
      return storage.getItem(tokenKey) || "";
    } catch (error) {
      return "";
    }
  }

  function setToken(token) {
    try {
      if (token) {
        storage.setItem(tokenKey, token);
      } else {
        storage.removeItem(tokenKey);
      }
    } catch (error) {
      /* private mode or storage disabled: keep going without persistence */
    }
  }

  function clearToken() {
    setToken("");
  }

  function isLoggedIn() {
    return Boolean(getToken());
  }

  async function request(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    const token = getToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }

    let response;
    try {
      response = await fetchImpl(`${root}${path}`, { ...options, headers });
    } catch (error) {
      const failure = new Error("Could not reach the server. Please check your connection and try again.");
      failure.cause = error;
      throw failure;
    }

    let data = null;
    try {
      data = await response.json();
    } catch (error) {
      data = null;
    }

    if (!response.ok) {
      const detail = data && typeof data.detail === "string" ? data.detail : "";
      const message = detail || `Request failed (${response.status}). Please try again.`;
      const failure = new Error(message);
      failure.status = response.status;
      throw failure;
    }
    return data;
  }

  async function login(customerId, last4) {
    const data = await request("/api/login", {
      method: "POST",
      body: JSON.stringify({ customer_id: customerId, last4 })
    });
    if (data && data.token) {
      setToken(data.token);
    }
    return data;
  }

  async function logout() {
    try {
      if (getToken()) {
        await request("/api/logout", { method: "POST" });
      }
    } catch (error) {
      /* logging out locally always succeeds */
    } finally {
      clearToken();
    }
    return { ok: true };
  }

  async function sendChat(chatId, message) {
    return request("/api/chat", {
      method: "POST",
      body: JSON.stringify({ chat_id: chatId, message })
    });
  }

  async function getTickets() {
    const data = await request("/api/tickets", { method: "GET" });
    return data && Array.isArray(data.tickets) ? data.tickets : [];
  }

  return {
    getToken,
    setToken,
    clearToken,
    isLoggedIn,
    login,
    logout,
    sendChat,
    getTickets
  };
}
