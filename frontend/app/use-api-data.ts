import { useEffect, useState } from "react";

export function useApiData<T>(path: string | null, revision = 0, refreshMs = 0) {
  const [request, setRequest] = useState<{ path: string; revision: number; data?: T; error?: string }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    const endpoint = path;
    let loading = false;

    async function load() {
      if (loading || controller.signal.aborted) return;
      loading = true;
      try {
        const staff = window.location.pathname.startsWith("/office") || window.location.pathname.startsWith("/operations");
        const response = await fetch(endpoint, {
          cache: "no-store", signal: controller.signal, headers: staff ? {"X-Rapid-Portal": "staff"} : {},
        });
        if (!response.ok) throw new Error(response.status === 401 ? "Your session has expired. Sign in again." : "Couldn’t load this data. Refresh and try again.");
        const data: T = await response.json();
        if (!controller.signal.aborted) setRequest({ path: endpoint, revision, data });
      } catch (error) {
        if (!controller.signal.aborted) {
          setRequest({ path: endpoint, revision, error: error instanceof Error ? error.message : "Request failed." });
        }
      } finally {
        loading = false;
      }
    }

    void load();
    const interval = refreshMs > 0 ? window.setInterval(() => void load(), refreshMs) : undefined;
    return () => {
      controller.abort();
      window.clearInterval(interval);
    };
  }, [path, revision, refreshMs]);
  return request?.path === path && request.revision === revision ? request : undefined;
}
