import { getPublicConfig } from "./config.js";
import { createApiClient } from "./api.js";
import { getSessionToken, initClerk, signOutAndGoHome } from "./auth.js";
import {
  readPendingApprovals,
  removePendingApproval,
  renderApprovalCard,
  renderRefunds,
  renderSummary,
  renderTickets,
} from "./ui.js";

const pendingEl = document.getElementById("pending-approvals");
const ticketsEl = document.getElementById("tickets-list");
const refundsEl = document.getElementById("refunds-list");
const summaryEl = document.getElementById("log-summary");
const refreshBtn = document.getElementById("refresh-btn");
const errorEl = document.getElementById("staff-error");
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

function renderPending() {
  const pending = readPendingApprovals();
  if (pending.length === 0) {
    pendingEl.innerHTML = '<p class="empty">No refunds waiting for approval.</p>';
    return;
  }
  pendingEl.innerHTML = pending.map((approval) => renderApprovalCard(approval)).join("");
  const cards = Array.from(pendingEl.querySelectorAll(".approval-card"));
  cards.forEach((card, index) => {
    const approval = pending[index];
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
          await client.approve(approval.thread_id, decision, reason);
          removePendingApproval(approval.thread_id);
          await loadData();
        } catch (error) {
          if (error && error.status === 400) {
            removePendingApproval(approval.thread_id);
          } else {
            buttons.forEach((item) => {
              item.disabled = false;
            });
          }
          showError(error.message || "Approval failed.");
          renderPending();
        }
      });
    });
  });
}

async function loadData() {
  clearError();
  refreshBtn.disabled = true;
  renderPending();
  try {
    const [tickets, refunds, summary] = await Promise.all([
      client.tickets(),
      client.refunds(),
      client.logsSummary(),
    ]);
    ticketsEl.innerHTML = renderTickets(tickets);
    refundsEl.innerHTML = renderRefunds(refunds);
    summaryEl.innerHTML = renderSummary(summary);
  } catch (error) {
    showError(error.message || "Could not load the staff panel.");
  } finally {
    refreshBtn.disabled = false;
  }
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
    showError("Please sign in from the landing page to view the staff panel.");
    refreshBtn.disabled = true;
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

  refreshBtn.addEventListener("click", () => loadData());
  if (signOutBtn) {
    signOutBtn.addEventListener("click", () => signOutAndGoHome(clerk));
  }

  await loadData();
}

main();
