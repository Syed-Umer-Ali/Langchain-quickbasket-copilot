/**
 * Clerk browser SDK loader and auth helpers.
 * The script is loaded from its CDN; no npm build step is needed.
 */
const CLERK_SCRIPT_URL =
  "https://cdn.jsdelivr.net/npm/@clerk/clerk-js@5/dist/clerk.browser.js";

let clerkPromise = null;

export function loadClerkScript(publishableKey) {
  if (typeof window !== "undefined" && window.Clerk) {
    return Promise.resolve(window.Clerk);
  }
  if (clerkPromise) return clerkPromise;

  clerkPromise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = CLERK_SCRIPT_URL;
    script.async = true;
    script.crossOrigin = "anonymous";
    script.setAttribute("data-clerk-publishable-key", publishableKey);
    script.onload = () => resolve(window.Clerk);
    script.onerror = () => reject(new Error("Could not load Clerk sign-in script."));
    document.head.appendChild(script);
  });
  return clerkPromise;
}

export async function initClerk(publishableKey) {
  if (!publishableKey) return null;
  const clerk = await loadClerkScript(publishableKey);
  if (!clerk) throw new Error("Clerk sign-in is not available.");
  if (typeof clerk.load === "function") await clerk.load();
  return clerk;
}

export async function getSessionToken(clerk) {
  if (!clerk || !clerk.session) return null;
  if (typeof clerk.session.getToken === "function") {
    return clerk.session.getToken();
  }
  return null;
}

export function signOutAndGoHome(clerk) {
  if (clerk && typeof clerk.signOut === "function") {
    return clerk.signOut().finally(() => {
      window.location.href = "/";
    });
  }
  window.location.href = "/";
  return Promise.resolve();
}
