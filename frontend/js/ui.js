/**
 * Shared UI helpers: escaping, rendering and browser storage.
 * These are pure functions so Node's test runner can test them directly.
 */
const PENDING_KEY = "qb_pending_approvals";

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => {
    switch (ch) {
      case "&":
        return "&amp;";
      case "<":
        return "&lt;";
      case ">":
        return "&gt;";
      case '"':
        return "&quot;";
      case "'":
        return "&#39;";
      default:
        return ch;
    }
  });
}

export function newThreadId() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `t-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function renderMessageBubble(role, text) {
  const cls = role === "user" ? "bubble bubble-user" : "bubble bubble-bot";
  return `<div class="${cls}">${escapeHtml(text)}</div>`;
}

export function renderApprovalCard(approval) {
  const args = approval && approval.args ? approval.args : {};
  const orderId = escapeHtml(args.order_id || "—");
  const sku = escapeHtml(args.sku || "—");
  const reason = escapeHtml(args.reason || "—");
  const amount = Number.isFinite(Number(approval?.amount))
    ? Number(approval.amount)
    : 0;
  const threadId = escapeHtml(approval?.thread_id || "");
  return `<div class="approval-card" data-thread-id="${threadId}">
  <h3>Refund approval needed</h3>
  <dl class="approval-details">
    <div><dt>Order</dt><dd>${orderId}</dd></div>
    <div><dt>SKU</dt><dd>${sku}</dd></div>
    <div><dt>Reason</dt><dd>${reason}</dd></div>
    <div><dt>Amount</dt><dd>Rs ${amount}</dd></div>
  </dl>
  <label class="approval-reason-label">Reason for decision
    <input class="approval-reason" type="text" placeholder="Why approve or reject?" />
  </label>
  <div class="approval-actions">
    <button type="button" class="btn btn-approve" data-decision="approve">Approve</button>
    <button type="button" class="btn btn-reject" data-decision="reject">Reject</button>
  </div>
</div>`;
}

export function renderTickets(tickets) {
  const list = Array.isArray(tickets) ? tickets : [];
  if (list.length === 0) {
    return '<p class="empty">No tickets yet.</p>';
  }
  return `<ul class="record-list">${list
    .map(
      (ticket) => `<li class="record-card">
  <div class="record-head"><strong>${escapeHtml(ticket.ticket_id)}</strong>
  <span class="pill">${escapeHtml(ticket.priority)}</span></div>
  <p>${escapeHtml(ticket.summary)}</p>
  <p class="muted">Category: ${escapeHtml(ticket.category)} · Order: ${escapeHtml(
    ticket.order_id || "none"
  )}</p>
</li>`
    )
    .join("")}</ul>`;
}

export function renderRefunds(refunds) {
  const list = Array.isArray(refunds) ? refunds : [];
  if (list.length === 0) {
    return '<p class="empty">No refunds yet.</p>';
  }
  return `<ul class="record-list">${list
    .map(
      (refund) => `<li class="record-card">
  <div class="record-head"><strong>${escapeHtml(refund.refund_id)}</strong>
  <span class="pill">Rs ${escapeHtml(refund.amount)}</span></div>
  <p>Order ${escapeHtml(refund.order_id)} · SKU ${escapeHtml(refund.sku)}</p>
  <p class="muted">Reason: ${escapeHtml(refund.reason)}</p>
</li>`
    )
    .join("")}</ul>`;
}

const SUMMARY_LABELS = [
  ["messages_in", "Messages in"],
  ["messages_out", "Messages out"],
  ["tool_calls", "Tool calls"],
  ["tool_errors", "Tool errors"],
  ["blocked", "Blocked"],
  ["refunds_approved", "Refunds approved"],
  ["refunds_rejected", "Refunds rejected"],
  ["errors", "Errors"],
];

export function renderSummary(summary) {
  const data = summary && typeof summary === "object" ? summary : {};
  return `<dl class="summary-grid">${SUMMARY_LABELS.map(
    ([key, label]) =>
      `<div class="summary-item"><dt>${label}</dt><dd>${Number(data[key] || 0)}</dd></div>`
  ).join("")}</dl>`;
}

function storage(name) {
  try {
    return globalThis[name] || null;
  } catch (error) {
    return null;
  }
}

export function readPendingApprovals() {
  const store = storage("localStorage");
  if (!store) return [];
  try {
    const raw = store.getItem(PENDING_KEY);
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch (error) {
    return [];
  }
}

export function savePendingApproval(approval) {
  const list = readPendingApprovals().filter(
    (item) => item.thread_id !== approval.thread_id
  );
  list.push(approval);
  const store = storage("localStorage");
  if (store) {
    try {
      store.setItem(PENDING_KEY, JSON.stringify(list));
    } catch (error) {
      // Storage may be full or blocked; the chat still works in memory.
    }
  }
  return list;
}

export function removePendingApproval(threadId) {
  const list = readPendingApprovals().filter(
    (item) => item.thread_id !== threadId
  );
  const store = storage("localStorage");
  if (store) {
    try {
      store.setItem(PENDING_KEY, JSON.stringify(list));
    } catch (error) {
      // Ignore storage errors.
    }
  }
  return list;
}
