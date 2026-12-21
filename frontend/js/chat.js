import { getPublicConfig } from "./config.js";
import { createApiClient } from "./api.js";
import { getSessionToken, initClerk, signOutAndGoHome } from "./auth.js";
import {
  newThreadId,
  removePendingApproval,
  renderApprovalCard,
  renderMessageBubble,
  savePendingApproval,
} from "./ui.js";

const THREAD_KEY = "qb_thread_id";

const messagesEl = document.getElementById("chat-messages");
const formEl = document.getElementById("chat-form");
const inputEl = document.getElementById("chat-input");
const sendBtn = document.getElementById("send-btn");
const newChatBtn = document.getElementById("new-chat-btn");
const errorEl = document.getElementById("chat-error");
const userEmailEl = document.getElementById("user-email");
const signOutBtn = document.getElementById("sign-out-btn");

let client = null;

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = false;
}

function clearError() {
  errorEl.textContent = "";
  errorEl.hidden = true;
}

function getThreadId() {
  let id = null;
  try {
    id = sessionStorage.getItem(THREAD_KEY);
  } catch (error) {
    id = null;
  }
  if (!id) {
    id = newThreadId();
    setThreadId(id);
  }
  return id;
}

function setThreadId(id) {
  try {
    sessionStorage.setItem(THREAD_KEY, id);
  } catch (error) {
    // Session storage may be blocked; the current page still keeps working.
  }
}

function addBubble(role, text) {
  const wrapper = document.createElement("div");
  wrapper.innerHTML = renderMessageBubble(role, text);
  messagesEl.appendChild(wrapper.firstElementChild);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function handleResult(result) {
  if (!result) return;
  if (result.status === "approval_required") {
    const actions = Array.isArray(result.action_requests)
      ? result.action_requests
      : [];
    actions.forEach((action) => {
      const approval = {
        thread_id: result.thread_id,
        name: action.name,
        args: action.args || {},
        amount: action.amount ?? 0,
      };
      savePendingApproval(approval);
      addApprovalCard(approval);
    });
    return;
  }
  addBubble("bot", result.reply || "(empty reply)");
}

function addApprovalCard(approval) {
  const wrapper = document.createElement("div");
  wrapper.innerHTML = renderApprovalCard(approval);
  const card = wrapper.firstElementChild;
  messagesEl.appendChild(card);
  messagesEl.scrollTop = messagesEl.scrollHeight;

  const buttons = Array.from(card.querySelectorAll("button[data-decision]"));
  buttons.forEach((button) => {
    button.addEventListener("click", async () => {
      const reason = card.querySelector(".approval-reason")?.value.trim() || "";
      const decision = button.dataset.decision;
      buttons.forEach((item) => {
        item.disabled = true;
      });
      clearError();
      try {
        const result = await client.approve(approval.thread_id, decision, reason);
        removePendingApproval(approval.thread_id);
        card.remove();
        handleResult(result);
      } catch (error) {
        showError(error.message || "Approval failed.");
        buttons.forEach((item) => {
          item.disabled = false;
        });
      }
    });
  });
}

async function main() {
  let config;
  try {
    config = await getPublicConfig();
  } catch (error) {
    showError("Could not load public configuration from the server.");
    return;
  }

  if (!config.clerkPublishableKey) {
    showError(
      "Sign-in is not configured. Add CLERK_PUBLISHABLE_KEY to the server .env file."
    );
    return;
  }

  let clerk;
  try {
    clerk = await initClerk(config.clerkPublishableKey);
  } catch (error) {
    showError(error.message || "Could not start sign-in.");
    return;
  }

  if (!clerk || !(clerk.user || clerk.isSignedIn)) {
    showError("Please sign in from the landing page to use the chat.");
    formEl.querySelectorAll("input, button").forEach((element) => {
      element.disabled = true;
    });
    newChatBtn.disabled = true;
    return;
  }

  if (userEmailEl) {
    userEmailEl.textContent =
      clerk.user.primaryEmailAddress?.emailAddress ||
      clerk.user.fullName ||
      "Signed in";
  }

  client = createApiClient({
    getToken: () => getSessionToken(clerk),
    baseUrl: config.apiBaseUrl,
  });

  formEl.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = inputEl.value.trim();
    if (!text) return;
    clearError();
    addBubble("user", text);
    inputEl.value = "";
    sendBtn.disabled = true;
    try {
      const result = await client.chat(getThreadId(), text);
      if (result.thread_id) setThreadId(result.thread_id);
      handleResult(result);
    } catch (error) {
      showError(error.message || "Message failed.");
    } finally {
      sendBtn.disabled = false;
      inputEl.focus();
    }
  });

  newChatBtn.addEventListener("click", () => {
    setThreadId(newThreadId());
    messagesEl.innerHTML = "";
    clearError();
    addBubble("bot", "New chat started. How can I help?");
  });

  if (signOutBtn) {
    signOutBtn.addEventListener("click", () => signOutAndGoHome(clerk));
  }

  addBubble("bot", "Hello! Ask me about a QuickBasket order, product, delivery or refund.");
}

main();
