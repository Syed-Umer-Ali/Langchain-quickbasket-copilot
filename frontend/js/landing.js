import { getPublicConfig } from "./config.js";
import { initClerk } from "./auth.js";

const statusEl = document.getElementById("config-status");
const errorEl = document.getElementById("auth-error");
const signInEl = document.getElementById("clerk-signin");

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = false;
}

async function main() {
  let config;
  try {
    config = await getPublicConfig();
  } catch (error) {
    statusEl.textContent = "";
    showError("Could not load public configuration from the server.");
    return;
  }

  if (!config.clerkPublishableKey) {
    statusEl.textContent =
      "Sign-in is not configured. Add CLERK_PUBLISHABLE_KEY to the server .env file.";
    return;
  }

  try {
    const clerk = await initClerk(config.clerkPublishableKey);
    if (clerk.user) {
      window.location.href = "/chat.html";
      return;
    }
    statusEl.textContent = "Sign in to open the chat workspace and staff panel.";
    if (typeof clerk.mountSignIn === "function") {
      clerk.mountSignIn(signInEl, {
        withSignUp: true,
        fallbackRedirectUrl: "/chat.html",
        signUpFallbackRedirectUrl: "/chat.html",
      });
    } else {
      signInEl.innerHTML =
        '<button id="clerk-signin-btn" class="btn btn-primary" type="button">Sign in</button>';
      document
        .getElementById("clerk-signin-btn")
        .addEventListener("click", () => clerk.openSignIn());
    }
    if (typeof clerk.addListener === "function") {
      clerk.addListener((resources) => {
        if ((resources && resources.user) || clerk.user) {
          window.location.href = "/chat.html";
        }
      });
    }
  } catch (error) {
    statusEl.textContent = "";
    showError(error.message || "Could not start sign-in.");
  }
}

main();
