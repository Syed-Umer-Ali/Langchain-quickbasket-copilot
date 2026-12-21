import { test } from "node:test";
import assert from "node:assert/strict";

import {
  escapeHtml,
  newThreadId,
  readPendingApprovals,
  removePendingApproval,
  renderApprovalCard,
  renderMessageBubble,
  renderRefunds,
  renderSummary,
  renderTickets,
  savePendingApproval,
} from "../js/ui.js";

function makeStorage() {
  const map = new Map();
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => {
      map.set(key, String(value));
    },
    removeItem: (key) => {
      map.delete(key);
    },
  };
}

async function withMockStorage(callback) {
  const hadOwn = Object.prototype.hasOwnProperty.call(globalThis, "localStorage");
  const previous = globalThis.localStorage;
  const store = makeStorage();
  Object.defineProperty(globalThis, "localStorage", {
    value: store,
    configurable: true,
    writable: true,
  });
  try {
    await callback(store);
  } finally {
    if (hadOwn) {
      Object.defineProperty(globalThis, "localStorage", {
        value: previous,
        configurable: true,
        writable: true,
      });
    } else {
      delete globalThis.localStorage;
    }
  }
}

test("test_escape_html_blocks_tags", () => {
  assert.equal(
    escapeHtml('<script>alert("x")</script>'),
    "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;"
  );
  assert.equal(escapeHtml("Tom & Jerry's"), "Tom &amp; Jerry&#39;s");
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(undefined), "");
  assert.equal(escapeHtml(520), "520");
});

test("test_render_message_bubble_escapes_and_sets_role_class", () => {
  const user = renderMessageBubble("user", "<b>Hi</b>");
  assert.match(user, /bubble-user/);
  assert.match(user, /&lt;b&gt;Hi&lt;\/b&gt;/);
  assert.doesNotMatch(user, /<b>Hi<\/b>/);

  const bot = renderMessageBubble("bot", "Hello");
  assert.match(bot, /bubble-bot/);
  assert.match(bot, />Hello</);
});

test("test_render_approval_card_shows_refund_details", () => {
  const html = renderApprovalCard({
    thread_id: "t1",
    name: "issue_refund",
    args: { order_id: "QB-1001", sku: "F-102", reason: "damaged" },
    amount: 520,
  });

  assert.match(html, /data-thread-id="t1"/);
  assert.match(html, /QB-1001/);
  assert.match(html, /F-102/);
  assert.match(html, /damaged/);
  assert.match(html, /Rs 520/);
  assert.match(html, /data-decision="approve"/);
  assert.match(html, /data-decision="reject"/);
  assert.match(html, /class="approval-reason"/);
  assert.match(html, /Approve/);
  assert.match(html, /Reject/);
});

test("test_render_approval_card_escapes_customer_text", () => {
  const html = renderApprovalCard({
    thread_id: "t1",
    args: {
      order_id: "<img src=x onerror=1>",
      sku: "F-102",
      reason: "<script>alert(1)</script>",
    },
    amount: 0,
  });

  assert.doesNotMatch(html, /<img/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /Rs 0/);
});

test("test_render_tickets_refunds_summary_empty_states", () => {
  assert.match(renderTickets([]), /No tickets yet\./);
  assert.match(renderTickets(null), /No tickets yet\./);
  assert.match(renderRefunds([]), /No refunds yet\./);

  const ticketsHtml = renderTickets([
    {
      ticket_id: "T-0001",
      summary: "Order QB-1005 is late",
      category: "delivery_problem",
      priority: "high",
      order_id: "QB-1005",
    },
    {
      ticket_id: "T-0002",
      summary: "General question",
      category: "other",
      priority: "low",
      order_id: null,
    },
  ]);
  assert.match(ticketsHtml, /T-0001/);
  assert.match(ticketsHtml, /Order QB-1005 is late/);
  assert.match(ticketsHtml, /delivery_problem/);
  assert.match(ticketsHtml, /high/);
  assert.match(ticketsHtml, /QB-1005/);
  assert.match(ticketsHtml, /T-0002/);
  assert.match(ticketsHtml, /Order: none/);

  const refundsHtml = renderRefunds([
    {
      refund_id: "RF-0001",
      order_id: "QB-1001",
      sku: "F-102",
      reason: "damaged",
      amount: 520,
    },
  ]);
  assert.match(refundsHtml, /RF-0001/);
  assert.match(refundsHtml, /QB-1001/);
  assert.match(refundsHtml, /F-102/);
  assert.match(refundsHtml, /damaged/);
  assert.match(refundsHtml, /Rs 520/);

  const emptySummary = renderSummary({});
  assert.equal((emptySummary.match(/class="summary-item"/g) || []).length, 8);

  const summary = renderSummary({
    messages_in: 2,
    messages_out: 3,
    tool_calls: 4,
    tool_errors: 5,
    blocked: 6,
    refunds_approved: 7,
    refunds_rejected: 8,
    errors: 9,
  });
  for (const label of [
    "Messages in",
    "Messages out",
    "Tool calls",
    "Tool errors",
    "Blocked",
    "Refunds approved",
    "Refunds rejected",
    "Errors",
  ]) {
    assert.match(summary, new RegExp(label));
  }
  for (const count of [2, 3, 4, 5, 6, 7, 8, 9]) {
    assert.match(summary, new RegExp(`<dd>${count}</dd>`));
  }
});

test("test_pending_approval_storage_helpers", async () => {
  await withMockStorage(() => {
    assert.deepEqual(readPendingApprovals(), []);

    savePendingApproval({
      thread_id: "t1",
      name: "issue_refund",
      args: { order_id: "QB-1001", sku: "F-102", reason: "damaged" },
      amount: 520,
    });
    let list = readPendingApprovals();
    assert.equal(list.length, 1);
    assert.equal(list[0].thread_id, "t1");
    assert.equal(list[0].amount, 520);

    // Saving the same thread replaces the old approval.
    savePendingApproval({
      thread_id: "t1",
      name: "issue_refund",
      args: { order_id: "QB-1001", sku: "F-102", reason: "damaged" },
      amount: 480,
    });
    list = readPendingApprovals();
    assert.equal(list.length, 1);
    assert.equal(list[0].amount, 480);

    savePendingApproval({ thread_id: "t2", args: {}, amount: 100 });
    list = readPendingApprovals();
    assert.equal(list.length, 2);

    const remaining = removePendingApproval("t1");
    assert.deepEqual(
      remaining.map((item) => item.thread_id),
      ["t2"]
    );
    assert.deepEqual(
      readPendingApprovals().map((item) => item.thread_id),
      ["t2"]
    );
    removePendingApproval("missing");
    assert.equal(readPendingApprovals().length, 1);

    globalThis.localStorage.setItem("qb_pending_approvals", "{not json");
    assert.deepEqual(readPendingApprovals(), []);
  });
});

test("test_pending_approval_storage_works_without_local_storage", () => {
  const hadOwn = Object.prototype.hasOwnProperty.call(globalThis, "localStorage");
  const previous = globalThis.localStorage;
  try {
    delete globalThis.localStorage;
    assert.deepEqual(readPendingApprovals(), []);
    assert.doesNotThrow(() =>
      savePendingApproval({ thread_id: "t1", args: {}, amount: 10 })
    );
    assert.doesNotThrow(() => removePendingApproval("t1"));
  } finally {
    if (hadOwn) {
      Object.defineProperty(globalThis, "localStorage", {
        value: previous,
        configurable: true,
        writable: true,
      });
    }
  }
});

test("test_new_thread_id_is_unique", () => {
  const ids = new Set();
  for (let index = 0; index < 50; index += 1) {
    const id = newThreadId();
    assert.equal(typeof id, "string");
    assert.ok(id.length > 0);
    ids.add(id);
  }
  assert.equal(ids.size, 50);
});
