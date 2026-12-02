import type {
  DashboardStats,
  DevicesLinksResponse,
  HealthStatus,
  LightpathDetail,
  LightpathStats,
  LightpathSummary,
  TopologyResponse,
} from "./types";

async function requestJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || `HTTP ${res.status}`);
  }
  return data as T;
}

export const api = {
  getHealth: async (): Promise<HealthStatus> => {
    const res = await fetch("/api/health", { headers: { Accept: "application/json" } });
    return (await res.json()) as HealthStatus;
  },
  getStats: () => requestJson<DashboardStats>("/api/stats"),
  getTopology: () => requestJson<TopologyResponse>("/api/topology"),
  getDevicesLinks: () => requestJson<DevicesLinksResponse>("/api/devices-links"),
  getLightpathStats: () => requestJson<LightpathStats>("/api/lightpaths/stats"),
  searchLightpaths: async (q: string): Promise<LightpathSummary[]> => {
    const data = await requestJson<{ items: LightpathSummary[] }>(
      `/api/lightpaths/search?q=${encodeURIComponent(q)}`
    );
    return data.items || [];
  },
  getLightpathDetail: (uuid: string) =>
    requestJson<LightpathDetail>(`/api/lightpaths/${encodeURIComponent(uuid)}`),
};
