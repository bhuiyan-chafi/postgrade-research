import type {
  DashboardStats,
  DevicesLinksResponse,
  HealthStatus,
  LightpathDetail,
  LightpathStats,
  LightpathSummary,
  PathLoadItem,
  TelemetryData,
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
  getTelemetry: () => requestJson<TelemetryData>("/api/telemetry"),
  getPathLoad: (src: string, dst: string) =>
    requestJson<PathLoadItem>(
      `/api/telemetry/path-load?src=${encodeURIComponent(src)}&dst=${encodeURIComponent(dst)}`
    ),
};

export function subscribeTelemetry(
  onMessage: (data: TelemetryData) => void
): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;

  const connect = () => {
    if (closed) return;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${protocol}//${window.location.host}/api/telemetry/ws`);
    ws.onmessage = (event) => {
      try {
        onMessage(JSON.parse(event.data) as TelemetryData);
      } catch {
        // ignore malformed payload
      }
    };
    ws.onclose = () => {
      if (!closed) {
        retryTimer = setTimeout(connect, 2000);
      }
    };
  };

  connect();

  return () => {
    closed = true;
    if (retryTimer !== null) clearTimeout(retryTimer);
    if (ws) ws.close();
  };
}
