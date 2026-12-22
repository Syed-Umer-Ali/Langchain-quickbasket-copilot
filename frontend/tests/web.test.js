import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { createApi } from "../../web/api.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WEB_DIR = path.resolve(HERE, "..", "..", "web");

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

function memoryStorage() {
  const data = new Map();
  return {
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: (key) => data.delete(key),
  };
}

test("test_W1_login_stores_token_and_parses_error", async () => {
  const storage = memoryStorage();
  const calls = [];
  const api = createApi({
    baseUrl: "https://api.example.test/",
    storage,
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      if (url.endsWith("/api/login") && JSON.parse(options.body).last4 === "0000") {
        return jsonResponse({ detail: "Wrong customer ID or digits." }, 401);
      }
      return jsonResponse({ token: "tok123", customer_id: "C-101", name: "Ayesha" });
    }
  });

  assert.equal(api.isLoggedIn(), false);
  const data = await api.login("C-101", "4567");
  assert.equal(data.token, "tok123");
  assert.equal(api.getToken(), "tok123");
  assert.equal(api.isLoggedIn(), true);
  assert.equal(calls[0].url, "https://api.example.test/api/login");
  assert.equal(calls[0].options.method, "POST");
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    customer_id: "C-101",
    last4: "4567"
  });

  await assert.rejects(
    () => api.login("C-101", "0000"),
    (error) => error.message === "Wrong customer ID or digits." && error.status === 401
  );
});

test("test_W2_W4_sendChat_adds_bearer_and_returns_reply_ticket", async () => {
  const storage = memoryStorage();
  storage.setItem("qb_token", "tok123");
  let captured = null;
  const api = createApi({
    storage,
    fetchImpl: async (url, options) => {
      captured = { url, options };
      return jsonResponse({
        chat_id: "chat-1",
        reply: "From: Refund policy",
        sources: ["Refund policy › Fresh items"],
        ticket: { ticket_id: "T-0001", status: "open" }
      });
    }
  });
  const result = await api.sendChat("chat-1", "refund milk?");
  assert.equal(captured.url, "/api/chat");
  assert.equal(captured.options.headers.Authorization, "Bearer tok123");
  assert.deepEqual(JSON.parse(captured.options.body), {
    chat_id: "chat-1",
    message: "refund milk?"
  });
  assert.equal(result.reply, "From: Refund policy");
  assert.deepEqual(result.sources, ["Refund policy › Fresh items"]);
  assert.equal(result.ticket.ticket_id, "T-0001");
});

test("test_W5_getTickets_returns_list", async () => {
  const storage = memoryStorage();
  storage.setItem("qb_token", "tok123");
  const api = createApi({
    storage,
    fetchImpl: async (url) => {
      assert.equal(url, "/api/tickets");
      return jsonResponse({
        tickets: [
          {
            ticket_id: "T-0001",
            status: "waiting_on_customer",
            summary: "Late order",
            staff_reply: "We are checking"
          }
        ]
      });
    }
  });
  const tickets = await api.getTickets();
  assert.equal(tickets.length, 1);
  assert.equal(tickets[0].staff_reply, "We are checking");
});

test("test_W7_logout_clears_token_even_when_request_fails", async () => {
  const storage = memoryStorage();
  storage.setItem("qb_token", "tok123");
  let called = false;
  const api = createApi({
    storage,
    fetchImpl: async () => {
      called = true;
      throw new Error("offline");
    }
  });
  await api.logout();
  assert.equal(called, true);
  assert.equal(api.getToken(), "");
  assert.equal(api.isLoggedIn(), false);
});

test("test_staff_login_and_staff_calls_use_staff_token", async () => {
  const storage = memoryStorage();
  const calls = [];
  const api = createApi({
    storage,
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      if (url.endsWith("/api/staff/login")) {
        return jsonResponse({ token: "stafftok", username: "admin", role: "staff" });
      }
      if (url.includes("/refund")) {
        return jsonResponse({ ok: true, ticket: { ticket_id: "T-0001", status: "resolved" } });
      }
      return jsonResponse({ tickets: [{ ticket_id: "T-0001", status: "open" }] });
    }
  });

  const data = await api.staffLogin("admin", "admin123");
  assert.equal(data.role, "staff");
  assert.equal(api.isStaffLoggedIn(), true);
  assert.equal(api.getStaffToken(), "stafftok");
  assert.equal(calls[0].options.headers.Authorization, undefined);

  const tickets = await api.getStaffTickets("all");
  assert.equal(tickets.length, 1);
  assert.equal(calls[1].url, "/api/staff/tickets?scope=all");
  assert.equal(calls[1].options.headers.Authorization, "Bearer stafftok");

  await api.staffRefund("T-0001", "approve");
  assert.equal(calls[2].options.headers.Authorization, "Bearer stafftok");
  assert.deepEqual(JSON.parse(calls[2].options.body), { action: "approve", reason: "" });

  await api.staffLogout();
  assert.equal(api.isStaffLoggedIn(), false);
});

test("test_staff_token_is_separate_from_customer_token", async () => {
  const storage = memoryStorage();
  storage.setItem("qb_token", "custtok");
  const api = createApi({ storage, fetchImpl: async () => jsonResponse({ ok: true }) });
  assert.equal(api.isLoggedIn(), true);
  assert.equal(api.isStaffLoggedIn(), false);
  api.setStaffToken("stafftok");
  assert.equal(api.getToken(), "custtok");
  assert.equal(api.getStaffToken(), "stafftok");
});

test("test_network_error_is_friendly", async () => {
  const api = createApi({
    storage: memoryStorage(),
    fetchImpl: async () => {
      throw new Error("offline");
    }
  });
  await assert.rejects(
    () => api.login("C-101", "4567"),
    (error) => error.message.includes("Could not reach the server")
  );
});

test("test_W8_web_files_no_keys_and_no_local_storage", async () => {
  const files = await readdir(WEB_DIR);
  assert.ok(files.includes("index.html"));
  assert.ok(files.includes("styles.css"));
  assert.ok(files.includes("config.js"));
  assert.ok(files.includes("api.js"));
  assert.ok(files.includes("app.js"));

  const keyPatterns = [/AIza/, /sk-/, /gsk_/, /GROQ_API_KEY/, /GOOGLE_API_KEY/, /QDRANT_API_KEY/, /QDRANT_URL/];
  for (const name of files) {
    if (!/\.(html|css|js)$/.test(name)) continue;
    const text = await readFile(path.join(WEB_DIR, name), "utf8");
    for (const pattern of keyPatterns) {
      assert.equal(pattern.test(text), false, `${pattern} found in ${name}`);
    }
    assert.equal(/localStorage/.test(text), false, `localStorage used in ${name}`);
  }

  const app = await readFile(path.join(WEB_DIR, "app.js"), "utf8");
  const html = await readFile(path.join(WEB_DIR, "index.html"), "utf8");
  assert.match(app, /typing…/);
  assert.match(html, /Talk to a person/);
  assert.match(html, /New chat/);
  assert.match(html, /My tickets/);
  assert.match(html, /Log out/);
  assert.match(app, /I want to talk to a person\./);
  assert.match(app, /ticket_id/);
  assert.match(app, /sources/);
  assert.equal(/innerHTML/.test(app), false);

  const styles = await readFile(path.join(WEB_DIR, "styles.css"), "utf8");
  assert.match(styles, /@media/);
  assert.match(styles, /max-width/);
});
