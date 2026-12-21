import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { getPublicConfig } from "../js/config.js";
import { ApiError, createApiClient } from "../js/api.js";
import { clerkDomainFromKey } from "../js/auth.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = path.resolve(HERE, "..");

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

test("test_config_reads_public_fields", async () => {
  const calls = [];
  const config = await getPublicConfig(async (url, options) => {
    calls.push({ url, options });
    return jsonResponse({
      clerk_publishable_key: "pk_test_x",
      api_base_url: "http://127.0.0.1:8000",
    });
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/api/config");
  assert.deepEqual(config, {
    clerkPublishableKey: "pk_test_x",
    apiBaseUrl: "http://127.0.0.1:8000",
  });
});

test("test_config_defaults_missing_fields_to_empty_strings", async () => {
  const config = await getPublicConfig(async () => jsonResponse({}));
  assert.deepEqual(config, { clerkPublishableKey: "", apiBaseUrl: "" });
});

test("test_client_adds_bearer_token_and_base_url", async () => {
  const calls = [];
  const client = createApiClient({
    getToken: async () => "token123",
    baseUrl: "http://127.0.0.1:8000/",
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      return jsonResponse({
        status: "reply",
        thread_id: "t1",
        reply: "Your order is out for delivery.",
      });
    },
  });

  const data = await client.chat("t1", "Where is my order QB-1005?");

  assert.equal(data.status, "reply");
  assert.equal(calls[0].url, "http://127.0.0.1:8000/chat");
  assert.equal(calls[0].options.method, "POST");
  assert.equal(calls[0].options.headers.Authorization, "Bearer token123");
  assert.equal(calls[0].options.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    thread_id: "t1",
    message: "Where is my order QB-1005?",
  });
});

test("test_client_empty_base_url_uses_same_origin_and_no_token_header", async () => {
  const calls = [];
  const client = createApiClient({
    getToken: async () => null,
    baseUrl: "",
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      return jsonResponse([]);
    },
  });

  const tickets = await client.tickets();

  assert.deepEqual(tickets, []);
  assert.equal(calls[0].url, "/tickets");
  assert.equal(calls[0].options.method, "GET");
  assert.equal("Authorization" in calls[0].options.headers, false);
});

test("test_client_401_asks_sign_in_again", async () => {
  const client = createApiClient({
    getToken: async () => "expired",
    fetchImpl: async () => jsonResponse({ detail: "Invalid token" }, 401),
  });

  await assert.rejects(
    () => client.tickets(),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 401);
      assert.match(error.message, /sign in again/i);
      return true;
    }
  );
});

test("test_client_500_uses_detail", async () => {
  const client = createApiClient({
    getToken: async () => "token123",
    fetchImpl: async () =>
      jsonResponse(
        { detail: "Model configuration error: GROQ_API_KEY is not set" },
        503
      ),
  });

  await assert.rejects(
    () => client.chat("t1", "Hello"),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 503);
      assert.match(error.message, /GROQ_API_KEY/);
      return true;
    }
  );
});

test("test_client_network_failure_is_readable", async () => {
  const client = createApiClient({
    getToken: async () => "token123",
    fetchImpl: async () => {
      throw new TypeError("fetch failed");
    },
  });

  await assert.rejects(
    () => client.chat("t1", "Hello"),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 0);
      assert.match(error.message, /reach the server/i);
      return true;
    }
  );
});

test("test_chat_and_approve_call_right_endpoints", async () => {
  const calls = [];
  const client = createApiClient({
    getToken: async () => "token123",
    baseUrl: "http://127.0.0.1:8000",
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      return jsonResponse({ status: "reply", thread_id: "t1", reply: "Done." });
    },
  });

  await client.chat("t1", "Refund milk in QB-1001");
  await client.approve("t1", "approve", "checked");

  assert.equal(calls[0].url, "http://127.0.0.1:8000/chat");
  assert.equal(calls[1].url, "http://127.0.0.1:8000/approve");
  assert.equal(calls[1].options.method, "POST");
  assert.equal(calls[1].options.headers.Authorization, "Bearer token123");
  assert.deepEqual(JSON.parse(calls[1].options.body), {
    thread_id: "t1",
    decision: "approve",
    reason: "checked",
  });
});

test("test_tickets_refunds_summary_endpoints", async () => {
  const summary = {
    messages_in: 2,
    messages_out: 2,
    tool_calls: 1,
    tool_errors: 0,
    blocked: 0,
    refunds_approved: 1,
    refunds_rejected: 0,
    errors: 0,
  };
  const calls = [];
  const client = createApiClient({
    getToken: async () => "token123",
    baseUrl: "http://127.0.0.1:8000",
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      if (url.endsWith("/tickets")) {
        return jsonResponse([
          {
            ticket_id: "T-0001",
            summary: "Late order",
            category: "delivery_problem",
            priority: "normal",
            order_id: "QB-1005",
          },
        ]);
      }
      if (url.endsWith("/refunds")) {
        return jsonResponse([
          {
            refund_id: "RF-0001",
            order_id: "QB-1001",
            sku: "F-102",
            reason: "damaged",
            amount: 520,
          },
        ]);
      }
      return jsonResponse(summary);
    },
  });

  const tickets = await client.tickets();
  const refunds = await client.refunds();
  const logs = await client.logsSummary();

  assert.deepEqual(
    calls.map((call) => call.url),
    [
      "http://127.0.0.1:8000/tickets",
      "http://127.0.0.1:8000/refunds",
      "http://127.0.0.1:8000/logs/summary",
    ]
  );
  assert.ok(calls.every((call) => call.options.method === "GET"));
  assert.ok(
    calls.every((call) => call.options.headers.Authorization === "Bearer token123")
  );
  assert.equal(tickets[0].ticket_id, "T-0001");
  assert.equal(refunds[0].refund_id, "RF-0001");
  assert.equal(logs.refunds_approved, 1);
  assert.deepEqual(Object.keys(logs), Object.keys(summary));
});

test("test_clerk_domain_from_key", () => {
  const key = `pk_test_${btoa("example-app-123.clerk.accounts.dev$")}`;
  assert.equal(clerkDomainFromKey(key), "example-app-123.clerk.accounts.dev");
  assert.throws(() => clerkDomainFromKey("bad"), /not valid/i);
  assert.throws(() => clerkDomainFromKey(""), /not valid/i);
});

async function collectFiles(dir) {
  const entries = await readdir(dir, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "tests" || entry.name === "node_modules") continue;
      files.push(...(await collectFiles(full)));
    } else {
      files.push(full);
    }
  }
  return files;
}

test("test_frontend_files_have_no_server_secrets", async () => {
  const files = await collectFiles(FRONTEND_DIR);
  const forbidden = [
    /sk_test_/,
    /sk_live_/,
    /gsk_/,
    /GROQ_API_KEY/,
    /CLERK_SECRET_KEY/,
    /DATABASE_URL/,
    /postgresql:\/\//,
  ];
  assert.ok(files.length >= 10);
  for (const file of files) {
    const text = await readFile(file, "utf8");
    for (const pattern of forbidden) {
      assert.equal(
        pattern.test(text),
        false,
        `${path.relative(FRONTEND_DIR, file)} matched ${pattern}`
      );
    }
  }

  const apiSource = await readFile(path.join(FRONTEND_DIR, "js", "api.js"), "utf8");
  const configSource = await readFile(
    path.join(FRONTEND_DIR, "js", "config.js"),
    "utf8"
  );
  assert.match(configSource, /\/api\/config/);
  assert.match(apiSource, /Authorization/);
  assert.doesNotMatch(apiSource + configSource, /sk_test_|gsk_|GROQ_API_KEY/);
});
