/**
 * Clerk browser SDK loader and auth helpers.
 * Uses Clerk's official script-tag setup (Clerk JS v6 + UI bundle) loaded
 * from the Frontend API domain encoded in the publishable key.
 * No npm build step is needed.
 */

let clerkPromise = null;

/** Decode the Frontend API domain from a Clerk publishable key. */
export function clerkDomainFromKey(publishableKey) {
  const part = String(publishableKey || "").split("_")[2];
  if (!part) throw new Error("Clerk publishable key is not valid.");
  const decoded = atob(part);
  return decoded.endsWith("$") ? decoded.slice(0, -1) : decoded;
}

function loadScript(src, attributes = {}) {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.crossOrigin = "anonymous";
    for (const [name, value] of Object.entries(attributes)) {
      script.setAttribute(name, value);
    }
    script.onload = () => resolve();
    script.onerror = () =>
      reject(new Error("Could not load Clerk sign-in script."));
    document.head.appendChild(script);
  });
}

export async function loadClerkScript(publishableKey) {
  if (
    typeof window !== "undefined" &&
    window.Clerk &&
    window.__internal_ClerkUICtor
  ) {
    return window.Clerk;
  }

  const domain = clerkDomainFromKey(publishableKey);
  if (!window.__internal_ClerkUICtor) {
    await loadScript(`https://${domain}/npm/@clerk/ui@1/dist/ui.browser.js`);
  }
  if (!window.Clerk) {
    await loadScript(
      `https://${domain}/npm/@clerk/clerk-js@6/dist/clerk.browser.js`,
      { "data-clerk-publishable-key": publishableKey }
    );
  }
  if (!window.Clerk) throw new Error("Clerk sign-in is not available.");
  return window.Clerk;
}

export async function initClerk(publishableKey) {
  if (!publishableKey) return null;
  if (clerkPromise) return clerkPromise;

  clerkPromise = (async () => {
    const clerk = await loadClerkScript(publishableKey);
    if (typeof clerk.load === "function" && !clerk.loaded) {
      await clerk.load({
        ui: { ClerkUI: window.__internal_ClerkUICtor },
      });
    }
    return clerk;
  })();

  try {
    return await clerkPromise;
  } catch (error) {
    clerkPromise = null;
    throw error;
  }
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
