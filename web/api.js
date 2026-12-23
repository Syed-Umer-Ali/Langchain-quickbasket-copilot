/* QuickBasket chat API client. No secrets; tokens live in sessionStorage. */

export function createApi({
  baseUrl = "",
  fetchImpl = (...args) => fetch(...args),
  storage = window.sessionStorage,
  tokenKey = "qb_token",
  staffTokenKey = "qb_staff_token"
} = {}) {
  const root = String(baseUrl || "").replace(/\/+$/, "");

  function readToken(key) {
    try {
      return storage.getItem(key) || "";
    } catch (error) {
      return "";
    }
  }

  function writeToken(key, token) {
    try {
      if (token) {
        storage.setItem(key, token);
      } else {
        storage.removeItem(key);
      }
    } catch (error) {
      /* private mode or storage disabled: keep going without persistence */
    }
  }

  function getToken() {
    return readToken(tokenKey);
  }

  function setToken(token) {
    writeToken(tokenKey, token);
  }

  function clearToken() {
    setToken("");
  }

  function isLoggedIn() {
    return Boolean(getToken());
  }

  function getStaffToken() {
    return readToken(staffTokenKey);
  }

  function setStaffToken(token) {
    writeToken(staffTokenKey, token);
  }

  function clearStaffToken() {
    setStaffToken("");
  }

  function isStaffLoggedIn() {
    return Boolean(getStaffToken());
  }

  async function warmup() {
    try {
      await fetchImpl(`${root}/api/health`, { method: "GET" });
      return true;
    } catch (error) {
      return false;
    }
  }

  async function request(path, options = {}, tokenOverride = null) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    const token = tokenOverride !== null ? tokenOverride : getToken();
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

  async function getChatHistory(chatId = "") {
    const query = chatId ? `?chat_id=${encodeURIComponent(chatId)}` : "";
    const data = await request(`/api/chat/history${query}`, { method: "GET" });
    return {
      chat_id: (data && data.chat_id) || null,
      messages: data && Array.isArray(data.messages) ? data.messages : []
    };
  }

  async function staffLogin(username, password) {
    const data = await request(
      "/api/staff/login",
      {
        method: "POST",
        body: JSON.stringify({ username, password })
      },
      ""
    );
    if (data && data.token) {
      setStaffToken(data.token);
    }
    return data;
  }

  async function staffLogout() {
    try {
      if (getStaffToken()) {
        await request("/api/staff/logout", { method: "POST" }, getStaffToken());
      }
    } catch (error) {
      /* logging out locally always succeeds */
    } finally {
      clearStaffToken();
    }
    return { ok: true };
  }

  function staffRequest(path, options = {}) {
    return request(path, options, getStaffToken());
  }

  async function getStaffTickets(scope = "all") {
    const data = await staffRequest(`/api/staff/tickets?scope=${encodeURIComponent(scope)}`, {
      method: "GET"
    });
    return data && Array.isArray(data.tickets) ? data.tickets : [];
  }

  async function staffTicket(ticketId) {
    return staffRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}`, {
      method: "GET"
    });
  }

  async function staffReply(ticketId, text) {
    return staffRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}/reply`, {
      method: "POST",
      body: JSON.stringify({ text })
    });
  }

  async function staffStage(ticketId, status) {
    return staffRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}/stage`, {
      method: "POST",
      body: JSON.stringify({ status })
    });
  }

  async function staffRefund(ticketId, action, reason = "") {
    return staffRequest(`/api/staff/tickets/${encodeURIComponent(ticketId)}/refund`, {
      method: "POST",
      body: JSON.stringify({ action, reason })
    });
  }

  return {
    warmup,
    getToken,
    setToken,
    clearToken,
    isLoggedIn,
    login,
    logout,
    sendChat,
    getTickets,
    getChatHistory,
    getStaffToken,
    setStaffToken,
    clearStaffToken,
    isStaffLoggedIn,
    staffLogin,
    staffLogout,
    getStaffTickets,
    staffTicket,
    staffReply,
    staffStage,
    staffRefund
  };
}
