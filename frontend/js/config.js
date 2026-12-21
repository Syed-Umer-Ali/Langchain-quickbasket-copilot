/**
 * Read the public frontend configuration from the backend.
 * Only the Clerk publishable key and API base URL are public.
 */
export async function getPublicConfig(fetchImpl = globalThis.fetch) {
  const response = await fetchImpl("/api/config", {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error("Could not load public config.");
  }
  const data = await response.json();
  return {
    clerkPublishableKey:
      typeof data.clerk_publishable_key === "string" ? data.clerk_publishable_key : "",
    apiBaseUrl:
      typeof data.api_base_url === "string" ? data.api_base_url : "",
  };
}
