/* QuickBasket customer web chat UI. Plain JavaScript ES module, no build step. */

import { createApi } from "./api.js";

const config = window.QB_CONFIG || {};
const api = createApi({ baseUrl: config.API_BASE_URL || "" });

const loginView = document.getElementById("login-view");
const loginForm = document.getElementById("login-form");
const customerIdInput = document.getElementById("customer-id");
const last4Input = document.getElementById("last4");
const loginError = document.getElementById("login-error");
const loginButton = document.getElementById("login-button");

const chatView = document.getElementById("chat-view");
const customerName = document.getElementById("customer-name");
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

const NAME_KEY = "qb_name";
const state = {
  chatId: makeChatId(),
  sending: false,
  ticketsOpen: false
};

function makeChatId() {
  const random = Math.random().toString(36).slice(2, 10);
  return `chat-${Date.now().toString(36)}-${random}`;
}

function showLoginError(message) {
  loginError.textContent = message || "";
  loginError.hidden = !message;
}

function showLogin() {
  chatView.hidden = true;
  loginView.hidden = false;
  showLoginError("");
  customerIdInput.focus();
}

function showChat(name) {
  loginView.hidden = true;
  chatView.hidden = false;
  customerName.textContent = name ? `— ${name}` : "";
  messageInput.focus();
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

function addTyping() {
  const wrapper = document.createElement("div");
  wrapper.className = "message assistant typing";
  wrapper.dataset.typing = "true";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = "typing…";
  wrapper.appendChild(bubble);
  messagesBox.appendChild(wrapper);
  messagesBox.scrollTop = messagesBox.scrollHeight;
  return wrapper;
}

function removeTyping() {
  messagesBox.querySelectorAll('[data-typing="true"]').forEach((node) => node.remove());
}

async function sendMessage(rawText) {
  const text = String(rawText || "").trim();
  if (!text || state.sending) {
    return;
  }
  if (!api.isLoggedIn()) {
    showLogin();
    return;
  }

  state.sending = true;
  sendButton.disabled = true;
  addMessage("user", text);
  messageInput.value = "";
  const typing = addTyping();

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
      addMessage(
        "assistant",
        (error && error.message) || "Something went wrong. Please try again."
      );
    }
  } finally {
    if (typing.parentNode) {
      typing.remove();
    }
    state.sending = false;
    sendButton.disabled = false;
    messageInput.focus();
  }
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
      ticketsEmpty.hidden = false;
      return;
    }
    tickets.forEach((ticket) => {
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
      ticketsList.appendChild(item);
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

if (api.isLoggedIn()) {
  let savedName = "";
  try {
    savedName = window.sessionStorage.getItem(NAME_KEY) || "";
  } catch (error) {
    savedName = "";
  }
  showChat(savedName);
} else {
  showLogin();
}
