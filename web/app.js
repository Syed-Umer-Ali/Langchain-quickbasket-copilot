/* QuickBasket customer + staff web UI. Plain JavaScript ES module, no build step. */

import { createApi } from "./api.js";

const config = window.QB_CONFIG || {};
const api = createApi({ baseUrl: config.API_BASE_URL || "" });

const loginView = document.getElementById("login-view");
const loginForm = document.getElementById("login-form");
const customerIdInput = document.getElementById("customer-id");
const last4Input = document.getElementById("last4");
const loginError = document.getElementById("login-error");
const loginButton = document.getElementById("login-button");

const staffLoginForm = document.getElementById("staff-login-form");
const staffUsernameInput = document.getElementById("staff-username");
const staffPasswordInput = document.getElementById("staff-password");
const staffLoginError = document.getElementById("staff-login-error");
const staffLoginButton = document.getElementById("staff-login-button");

const chatView = document.getElementById("chat-view");
const customerName = document.getElementById("customer-name");
const assistantStatus = document.getElementById("assistant-status");
const connectionPill = document.getElementById("connection-pill");
const historyLoading = document.getElementById("history-loading");
const messagesBox = document.getElementById("messages");
const chatForm = document.getElementById("chat-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const newChatButton = document.getElementById("new-chat-button");
const myTicketsButton = document.getElementById("my-tickets-button");
const personButton = document.getElementById("person-button");
const logoutButton = document.getElementById("logout-button");
const ticketsPanel = document.getElementById("tickets-panel");
const ticketsList = document.getElementById("tickets-list");
const ticketsEmpty = document.getElementById("tickets-empty");
const closeTicketsButton = document.getElementById("close-tickets-button");
const suggestionsBox = document.getElementById("suggestions");

const staffView = document.getElementById("staff-view");
const staffName = document.getElementById("staff-name");
const staffRefreshButton = document.getElementById("staff-refresh-button");
const staffLogoutButton = document.getElementById("staff-logout-button");
const staffStats = document.getElementById("staff-stats");
const staffScopeSelect = document.getElementById("staff-scope");
const staffTicketsList = document.getElementById("staff-tickets-list");
const staffTicketsEmpty = document.getElementById("staff-tickets-empty");
const staffDetail = document.getElementById("staff-detail");
const staffTicketId = document.getElementById("staff-ticket-id");
const staffTicketTitle = document.getElementById("staff-ticket-title");
const staffTicketBadge = document.getElementById("staff-ticket-badge");
const staffTicketMeta = document.getElementById("staff-ticket-meta");
const staffTicketSummary = document.getElementById("staff-ticket-summary");
const staffTicketChat = document.getElementById("staff-ticket-chat");
const staffRefundBox = document.getElementById("staff-refund-box");
const staffRefundInfo = document.getElementById("staff-refund-info");
const staffApproveButton = document.getElementById("staff-approve-button");
const staffRejectReason = document.getElementById("staff-reject-reason");
const staffRejectButton = document.getElementById("staff-reject-button");
const staffTicketReply = document.getElementById("staff-ticket-reply");
const staffReplyForm = document.getElementById("staff-reply-form");
const staffReplyInput = document.getElementById("staff-reply-input");
const staffStageSelect = document.getElementById("staff-stage-select");
const staffStageButton = document.getElementById("staff-stage-button");
const staffActionMessage = document.getElementById("staff-action-message");

const NAME_KEY = "qb_name";
const STAFF_NAME_KEY = "qb_staff_name";
const STATUSES = ["open", "in_progress", "waiting_on_customer", "resolved", "closed"];
const state = {
  chatId: makeChatId(),
  sending: false,
  ticketsOpen: false,
  typingTimer: null,
  typingStarted: 0,
  lastFailedText: "",
  staffTickets: [],
  staffSelected: null,
  staffBusy: false,
  staffRefreshTimer: null
};

function makeChatId() {
  const random = Math.random().toString(36).slice(2, 10);
  return `chat-${Date.now().toString(36)}-${random}`;
}

function showLoginError(message) {
  loginError.textContent = message || "";
  loginError.hidden = !message;
}

function showStaffLoginError(message) {
  staffLoginError.textContent = message || "";
  staffLoginError.hidden = !message;
}

function setAssistantStatus(text, busy = false) {
  if (assistantStatus) {
    assistantStatus.textContent = text;
  }
  if (connectionPill) {
    connectionPill.classList.toggle("busy", busy);
    connectionPill.lastChild.textContent = busy ? " Working…" : " Online";
  }
}

function showLogin() {
  stopStaffAutoRefresh();
  stopTyping();
  chatView.hidden = true;
  staffView.hidden = true;
  loginView.hidden = false;
  showLoginError("");
  showStaffLoginError("");
  customerIdInput.focus();
}

function showChat(name) {
  loginView.hidden = true;
  staffView.hidden = true;
  chatView.hidden = false;
  customerName.textContent = name ? `— ${name}` : "";
  setAssistantStatus("Online · replies in seconds");
  messageInput.focus();
  loadChatHistory();
}

function showStaff(username) {
  loginView.hidden = true;
  chatView.hidden = true;
  staffView.hidden = false;
  staffName.textContent = username ? `— ${username}` : "";
  staffActionMessage.textContent = "";
  loadStaffTickets();
  startStaffAutoRefresh();
}

function addMessage(role, text, options = {}) {
  const wrapper = document.createElement("div");
  wrapper.className = `message ${role}`;

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  wrapper.appendChild(bubble);

  const sources = Array.isArray(options.sources) ? options.sources : [];
  if (sources.length > 0) {
    const sourceBox = document.createElement("div");
    sourceBox.className = "sources";
    const label = document.createElement("strong");
    label.textContent = "Sources: ";
    sourceBox.appendChild(label);
    sources.forEach((source, index) => {
      if (index > 0) {
        sourceBox.appendChild(document.createTextNode(" · "));
      }
      sourceBox.appendChild(document.createTextNode(String(source)));
    });
    wrapper.appendChild(sourceBox);
  }

  if (options.ticket && options.ticket.ticket_id) {
    const badge = document.createElement("span");
    badge.className = "ticket-badge";
    badge.textContent = `Ticket ${options.ticket.ticket_id} — ${options.ticket.status || "open"}`;
    wrapper.appendChild(badge);
  }

  messagesBox.appendChild(wrapper);
  messagesBox.scrollTop = messagesBox.scrollHeight;
  return wrapper;
}

function typingMessage(elapsedSeconds) {
  if (elapsedSeconds < 2) {
    return "Checking the QuickBasket help center…";
  }
  if (elapsedSeconds < 5) {
    return "Looking up your details…";
  }
  if (elapsedSeconds < 9) {
    return "Writing a clear answer for you…";
  }
  return "Still working — almost there…";
}

function addTyping() {
  const wrapper = document.createElement("div");
  wrapper.className = "message assistant typing";
  wrapper.dataset.typing = "true";
  wrapper.setAttribute("role", "status");

  const bubble = document.createElement("div");
  bubble.className = "bubble typing-bubble";

  const dots = document.createElement("span");
  dots.className = "typing-dots";
  dots.setAttribute("aria-hidden", "true");
  for (let index = 0; index < 3; index += 1) {
    const dot = document.createElement("span");
    dot.className = "typing-dot";
    dots.appendChild(dot);
  }

  const text = document.createElement("span");
  text.className = "typing-text";
  text.textContent = "typing…";

  const elapsed = document.createElement("span");
  elapsed.className = "typing-elapsed";

  bubble.appendChild(dots);
  bubble.appendChild(text);
  bubble.appendChild(elapsed);
  wrapper.appendChild(bubble);
  messagesBox.appendChild(wrapper);
  messagesBox.scrollTop = messagesBox.scrollHeight;

  state.typingStarted = Date.now();
  state.typingTimer = setInterval(() => {
    if (!wrapper.parentNode) {
      return;
    }
    const seconds = Math.floor((Date.now() - state.typingStarted) / 1000);
    text.textContent = typingMessage(seconds);
    elapsed.textContent = seconds >= 2 ? `${seconds}s` : "";
  }, 1000);
  return wrapper;
}

function stopTyping() {
  if (state.typingTimer) {
    clearInterval(state.typingTimer);
    state.typingTimer = null;
  }
}

function removeTyping() {
  stopTyping();
  messagesBox.querySelectorAll('[data-typing="true"]').forEach((node) => node.remove());
}

async function loadChatHistory() {
  if (!api.isLoggedIn()) {
    return;
  }
  if (historyLoading) {
    historyLoading.hidden = false;
  }
  try {
    const data = await api.getChatHistory();
    if (!api.isLoggedIn() || chatView.hidden) {
      return;
    }
    if (data && data.chat_id) {
      state.chatId = data.chat_id;
    }
    const list = data && Array.isArray(data.messages) ? data.messages : [];
    messagesBox.replaceChildren();
    list.forEach((item) => {
      const role = item.role === "user" ? "user" : "assistant";
      addMessage(role, item.text || "", {
        sources: item.sources || [],
        ticket: item.ticket || null
      });
    });
  } catch (error) {
    if (error && error.status === 401) {
      api.clearToken();
      showLogin();
      showLoginError("Your session ended. Please log in again.");
    }
  } finally {
    if (historyLoading) {
      historyLoading.hidden = true;
    }
  }
}

function addRetryButton(wrapper, text) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "retry-button";
  button.textContent = "Retry";
  button.addEventListener("click", () => {
    wrapper.remove();
    sendMessage(text, { retry: true });
  });
  wrapper.appendChild(button);
}

function sendMessage(rawText, options = {}) {
  const text = String(rawText || "").trim();
  if (!text || state.sending) {
    return Promise.resolve();
  }
  if (!api.isLoggedIn()) {
    showLogin();
    return Promise.resolve();
  }

  state.sending = true;
  sendButton.disabled = true;
  if (!options.retry) {
    addMessage("user", text);
  }
  messageInput.value = "";
  const typing = addTyping();
  setAssistantStatus("Assistant is typing…", true);

  return (async () => {
    try {
      const result = await api.sendChat(state.chatId, text);
      removeTyping();
      addMessage("assistant", result.reply || "", {
        sources: result.sources || [],
        ticket: result.ticket || null
      });
    } catch (error) {
      removeTyping();
      if (error && error.status === 401) {
        api.clearToken();
        showLogin();
        showLoginError("Your session ended. Please log in again.");
      } else {
        const message = (error && error.message) || "Something went wrong. Please try again.";
        const bubble = addMessage("assistant", message);
        addRetryButton(bubble, text);
      }
    } finally {
      if (typing.parentNode) {
        typing.remove();
      }
      state.sending = false;
      sendButton.disabled = false;
      setAssistantStatus("Online · replies in seconds");
      messageInput.focus();
    }
  })();
}

function ticketListItem(ticket) {
  const item = document.createElement("li");
  item.className = "ticket-item";

  const top = document.createElement("div");
  top.className = "ticket-top";
  const number = document.createElement("strong");
  number.textContent = ticket.ticket_id || "Ticket";
  const status = document.createElement("span");
  status.className = "ticket-badge";
  status.textContent = ticket.status || "open";
  top.appendChild(number);
  top.appendChild(status);

  const summary = document.createElement("p");
  summary.className = "ticket-summary";
  summary.textContent = ticket.summary || "";

  const reply = document.createElement("p");
  reply.className = "ticket-reply";
  reply.textContent = ticket.staff_reply
    ? `Staff reply: ${ticket.staff_reply}`
    : "No reply yet.";

  item.appendChild(top);
  item.appendChild(summary);
  item.appendChild(reply);
  return item;
}

async function openTickets() {
  ticketsPanel.hidden = false;
  state.ticketsOpen = true;
  ticketsList.replaceChildren();
  ticketsEmpty.hidden = true;

  try {
    const tickets = await api.getTickets();
    ticketsList.replaceChildren();
    if (tickets.length === 0) {
      ticketsEmpty.textContent = "No tickets yet.";
      ticketsEmpty.hidden = false;
      return;
    }
    tickets.forEach((ticket) => {
      ticketsList.appendChild(ticketListItem(ticket));
    });
  } catch (error) {
    if (error && error.status === 401) {
      api.clearToken();
      showLogin();
      showLoginError("Your session ended. Please log in again.");
      return;
    }
    ticketsEmpty.hidden = false;
    ticketsEmpty.textContent = (error && error.message) || "Could not load your tickets.";
  }
}

function closeTickets() {
  ticketsPanel.hidden = true;
  state.ticketsOpen = false;
}

function startNewChat() {
  state.chatId = makeChatId();
  messagesBox.replaceChildren();
  closeTickets();
  messageInput.focus();
}

async function logout() {
  await api.logout();
  try {
    window.sessionStorage.removeItem(NAME_KEY);
  } catch (error) {
    /* ignore */
  }
  messagesBox.replaceChildren();
  closeTickets();
  state.chatId = makeChatId();
  customerIdInput.value = "";
  last4Input.value = "";
  messageInput.value = "";
  customerName.textContent = "";
  showLogin();
}

/* ---------- Staff desk ---------- */

function setStaffMessage(message) {
  staffActionMessage.textContent = message || "";
}

function staffHandleAuthError(error) {
  if (error && error.status === 401) {
    api.clearStaffToken();
    showLogin();
    showStaffLoginError("Staff session ended. Please log in again.");
    return true;
  }
  return false;
}

function metaItem(label, value) {
  const box = document.createElement("div");
  box.className = "meta-item";
  const name = document.createElement("span");
  name.textContent = label;
  const text = document.createElement("div");
  text.textContent = value === null || value === undefined || value === "" ? "—" : String(value);
  box.appendChild(name);
  box.appendChild(text);
  return box;
}

function renderStaffStats(tickets) {
  const open = tickets.filter((ticket) => ticket.status === "open").length;
  const urgent = tickets.filter((ticket) => ticket.priority === "urgent" && ticket.status !== "resolved" && ticket.status !== "closed").length;
  const refunds = tickets.filter((ticket) => ticket.reason === "refund_review" && ticket.status !== "resolved" && ticket.status !== "closed").length;
  const resolved = tickets.filter((ticket) => ticket.status === "resolved" || ticket.status === "closed").length;
  const cards = [
    ["Total", tickets.length],
    ["Open", open],
    ["Urgent", urgent],
    ["Refund review", refunds]
  ];
  staffStats.replaceChildren();
  cards.forEach(([label, value]) => {
    const card = document.createElement("div");
    card.className = "stat-card";
    const strong = document.createElement("strong");
    strong.textContent = String(value);
    const span = document.createElement("span");
    span.textContent = label;
    card.appendChild(strong);
    card.appendChild(span);
    staffStats.appendChild(card);
  });
  if (resolved > 0 && staffStats.childElementCount > 0) {
    staffStats.dataset.resolved = String(resolved);
  }
}

function renderStaffList(tickets) {
  staffTicketsList.replaceChildren();
  if (tickets.length === 0) {
    staffTicketsEmpty.hidden = false;
    return;
  }
  staffTicketsEmpty.hidden = true;
  tickets.forEach((ticket) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "staff-ticket-button";
    if (state.staffSelected && state.staffSelected.ticket_id === ticket.ticket_id) {
      button.classList.add("active");
    }

    const top = document.createElement("div");
    top.className = "ticket-top";
    const number = document.createElement("strong");
    number.textContent = ticket.ticket_id || "Ticket";
    const badge = document.createElement("span");
    badge.className = "ticket-badge";
    badge.textContent = `${ticket.priority || "normal"} · ${ticket.status || "open"}`;
    top.appendChild(number);
    top.appendChild(badge);

    const summary = document.createElement("p");
    summary.className = "ticket-summary";
    summary.textContent = ticket.summary || "";

    button.appendChild(top);
    button.appendChild(summary);
    button.addEventListener("click", () => selectStaffTicket(ticket.ticket_id));
    item.appendChild(button);
    staffTicketsList.appendChild(item);
  });
}

function renderStaffDetail(ticket) {
  if (!ticket) {
    staffDetail.hidden = true;
    return;
  }
  staffDetail.hidden = false;
  staffTicketId.textContent = ticket.ticket_id || "";
  staffTicketTitle.textContent = ticket.category || "Ticket";
  staffTicketBadge.textContent = `${ticket.priority || "normal"} · ${ticket.status || "open"}`;
  staffTicketSummary.textContent = ticket.summary || "";
  staffTicketChat.textContent = ticket.chat_summary
    ? `Chat summary: ${ticket.chat_summary}`
    : "";
  staffTicketReply.textContent = ticket.staff_reply
    ? `Current reply: ${ticket.staff_reply}`
    : "No staff reply yet.";

  staffTicketMeta.replaceChildren(
    metaItem("Customer", ticket.customer_id),
    metaItem("Order", ticket.order_id),
    metaItem("Reason", ticket.reason),
    metaItem("Needs human", ticket.needs_human ? "yes" : "no"),
    metaItem("Created", ticket.created_at),
    metaItem("Internal note", ticket.internal_note)
  );

  const isRefundTicket = ticket.reason === "refund_review"
    || ticket.reason === "refund_paid"
    || Boolean(ticket.refund_sku);
  const canReview = ticket.reason === "refund_review"
    && ticket.status !== "resolved"
    && ticket.status !== "closed";
  staffRefundBox.hidden = !isRefundTicket;
  staffApproveButton.hidden = !canReview;
  staffRejectButton.hidden = !canReview;
  staffRejectReason.hidden = !canReview;
  if (isRefundTicket) {
    const amount = ticket.refund_amount === null || ticket.refund_amount === undefined
      ? "—"
      : `Rs ${Number(ticket.refund_amount).toLocaleString("en-PK")}`;
    const label = ticket.reason === "refund_paid" ? "Paid automatically" : "Pending review";
    const extra = ticket.reason === "refund_paid" && ticket.staff_reply
      ? ` · ${ticket.staff_reply}`
      : "";
    staffRefundInfo.textContent = `${label} · SKU ${ticket.refund_sku || "—"} · ${amount} · ${ticket.refund_reason || "customer refund request"}${extra}`;
  }

  staffStageSelect.replaceChildren();
  STATUSES.forEach((status) => {
    const option = document.createElement("option");
    option.value = status;
    option.textContent = status.replace(/_/g, " ");
    if (status === ticket.status) {
      option.selected = true;
    }
    staffStageSelect.appendChild(option);
  });
}

function mergeSelectedTicket() {
  if (!state.staffSelected) {
    return;
  }
  const fresh = state.staffTickets.find(
    (ticket) => ticket.ticket_id === state.staffSelected.ticket_id
  );
  if (fresh) {
    state.staffSelected = fresh;
  }
}

async function loadStaffTickets({ silent = false } = {}) {
  const scope = staffScopeSelect.value || "all";
  if (!silent) {
    setStaffMessage("Refreshing tickets…");
    staffRefreshButton.disabled = true;
    staffRefreshButton.textContent = "Refreshing…";
  }
  try {
    const tickets = await api.getStaffTickets(scope);
    state.staffTickets = tickets;
    renderStaffStats(tickets);
    renderStaffList(tickets);
    mergeSelectedTicket();
    if (state.staffSelected) {
      renderStaffDetail(state.staffSelected);
    } else {
      staffDetail.hidden = true;
    }
    const stamp = new Date().toLocaleTimeString();
    const count = tickets.length === 1 ? "1 ticket" : `${tickets.length} tickets`;
    setStaffMessage(
      tickets.length === 0 ? `No tickets yet. Checked at ${stamp}.` : `Updated ${count} at ${stamp}.`
    );
  } catch (error) {
    if (staffHandleAuthError(error)) {
      return;
    }
    setStaffMessage((error && error.message) || "Could not load tickets.");
  } finally {
    if (!silent) {
      staffRefreshButton.disabled = false;
      staffRefreshButton.textContent = "Refresh";
    }
  }
}

function stopStaffAutoRefresh() {
  if (state.staffRefreshTimer) {
    clearInterval(state.staffRefreshTimer);
    state.staffRefreshTimer = null;
  }
}

function startStaffAutoRefresh() {
  stopStaffAutoRefresh();
  state.staffRefreshTimer = setInterval(() => {
    if (!staffView.hidden && api.isStaffLoggedIn() && !state.staffBusy) {
      loadStaffTickets({ silent: true });
    }
  }, 15000);
}

async function selectStaffTicket(ticketId) {
  setStaffMessage("");
  try {
    const data = await api.staffTicket(ticketId);
    state.staffSelected = data && data.ticket ? data.ticket : null;
    renderStaffList(state.staffTickets);
    renderStaffDetail(state.staffSelected);
  } catch (error) {
    if (staffHandleAuthError(error)) {
      return;
    }
    setStaffMessage((error && error.message) || "Could not load the ticket.");
  }
}

async function refreshStaffAfterAction(result) {
  if (result && result.ticket) {
    const index = state.staffTickets.findIndex(
      (ticket) => ticket.ticket_id === result.ticket.ticket_id
    );
    if (index >= 0) {
      state.staffTickets[index] = result.ticket;
    }
    state.staffSelected = result.ticket;
    renderStaffStats(state.staffTickets);
    renderStaffList(state.staffTickets);
    renderStaffDetail(state.staffSelected);
  }
  await loadStaffTickets();
}

async function runStaffAction(action, successMessage) {
  if (!state.staffSelected || state.staffBusy) {
    return;
  }
  state.staffBusy = true;
  staffApproveButton.disabled = true;
  staffRejectButton.disabled = true;
  staffStageButton.disabled = true;
  setStaffMessage("Working…");
  try {
    const result = await action(state.staffSelected.ticket_id);
    await refreshStaffAfterAction(result);
    setStaffMessage(successMessage);
  } catch (error) {
    if (staffHandleAuthError(error)) {
      return;
    }
    setStaffMessage((error && error.message) || "Action failed.");
  } finally {
    state.staffBusy = false;
    staffApproveButton.disabled = false;
    staffRejectButton.disabled = false;
    staffStageButton.disabled = false;
  }
}

async function staffLogout() {
  stopStaffAutoRefresh();
  await api.staffLogout();
  try {
    window.sessionStorage.removeItem(STAFF_NAME_KEY);
  } catch (error) {
    /* ignore */
  }
  state.staffSelected = null;
  state.staffTickets = [];
  staffUsernameInput.value = "";
  staffPasswordInput.value = "";
  staffTicketsList.replaceChildren();
  staffStats.replaceChildren();
  staffDetail.hidden = true;
  staffName.textContent = "";
  showLogin();
}

/* ---------- Event wiring ---------- */

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  showLoginError("");
  const customerId = customerIdInput.value.trim();
  const last4 = last4Input.value.trim();
  if (!customerId || !last4) {
    showLoginError("Enter your customer ID and the last 4 digits of your phone number.");
    return;
  }

  loginButton.disabled = true;
  try {
    const data = await api.login(customerId, last4);
    try {
      window.sessionStorage.setItem(NAME_KEY, data.name || "");
    } catch (error) {
      /* ignore */
    }
    last4Input.value = "";
    showChat(data.name || "");
  } catch (error) {
    showLoginError((error && error.message) || "Login failed. Please try again.");
  } finally {
    loginButton.disabled = false;
  }
});

staffLoginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  showStaffLoginError("");
  const username = staffUsernameInput.value.trim();
  const password = staffPasswordInput.value;
  if (!username || !password) {
    showStaffLoginError("Enter the staff username and password.");
    return;
  }

  staffLoginButton.disabled = true;
  try {
    const data = await api.staffLogin(username, password);
    try {
      window.sessionStorage.setItem(STAFF_NAME_KEY, data.username || username);
    } catch (error) {
      /* ignore */
    }
    staffPasswordInput.value = "";
    showStaff(data.username || username);
  } catch (error) {
    showStaffLoginError((error && error.message) || "Staff login failed.");
  } finally {
    staffLoginButton.disabled = false;
  }
});

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(messageInput.value);
});

personButton.addEventListener("click", () => {
  sendMessage("I want to talk to a person.");
});

newChatButton.addEventListener("click", startNewChat);
logoutButton.addEventListener("click", logout);
myTicketsButton.addEventListener("click", () => {
  if (state.ticketsOpen) {
    closeTickets();
  } else {
    openTickets();
  }
});
closeTicketsButton.addEventListener("click", closeTickets);

if (suggestionsBox) {
  suggestionsBox.addEventListener("click", (event) => {
    const target = event.target;
    if (!target || !target.dataset || !target.dataset.question) {
      return;
    }
    sendMessage(target.dataset.question);
  });
}

staffRefreshButton.addEventListener("click", () => loadStaffTickets());
staffLogoutButton.addEventListener("click", staffLogout);
staffScopeSelect.addEventListener("change", () => loadStaffTickets());

staffReplyForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = staffReplyInput.value.trim();
  if (!text || !state.staffSelected) {
    setStaffMessage("Pick a ticket and write a reply first.");
    return;
  }
  await runStaffAction(
    (ticketId) => api.staffReply(ticketId, text),
    "Reply sent to the customer."
  );
  staffReplyInput.value = "";
});

staffStageButton.addEventListener("click", () => {
  const status = staffStageSelect.value;
  runStaffAction(
    (ticketId) => api.staffStage(ticketId, status),
    `Status updated to ${status}.`
  );
});

staffApproveButton.addEventListener("click", () => {
  runStaffAction(
    (ticketId) => api.staffRefund(ticketId, "approve"),
    "Refund approved and paid."
  );
});

staffRejectButton.addEventListener("click", () => {
  const reason = staffRejectReason.value.trim();
  runStaffAction(
    (ticketId) => api.staffRefund(ticketId, "reject", reason),
    "Refund rejected."
  );
  staffRejectReason.value = "";
});

if (api.isLoggedIn()) {
  let savedName = "";
  try {
    savedName = window.sessionStorage.getItem(NAME_KEY) || "";
  } catch (error) {
    savedName = "";
  }
  showChat(savedName);
} else if (api.isStaffLoggedIn()) {
  let savedStaff = "";
  try {
    savedStaff = window.sessionStorage.getItem(STAFF_NAME_KEY) || "";
  } catch (error) {
    savedStaff = "";
  }
  showStaff(savedStaff);
} else {
  showLogin();
}

api.warmup();
