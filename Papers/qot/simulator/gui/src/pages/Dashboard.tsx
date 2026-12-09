import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Cable,
  CheckCircle2,
  Cpu,
  Gauge,
  GitFork,
  Layers,
  PauseCircle,
  Radio,
  RefreshCw,
  Router,
  Search,
  X,
  XCircle,
  Zap,
} from "lucide-react";
import { api, subscribeTelemetry } from "../api";
import type { DashboardStats, PathLoadItem, TelemetryData } from "../types";

function findInTopPaths(
  paths: PathLoadItem[],
  src: string,
  dst: string
): PathLoadItem | null {
  for (const p of paths) {
    if (p.source === src && p.destination === dst) return p;
    if (p.source === dst && p.destination === src) {
      return {
        ...p,
        source: src,
        destination: dst,
        node_path: [...p.node_path].reverse(),
      };
    }
  }
  return null;
}

export default function Dashboard() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [srcInput, setSrcInput] = useState("");
  const [dstInput, setDstInput] = useState("");
  const [activeSearch, setActiveSearch] = useState<{
    src: string;
    dst: string;
    seq: number;
  } | null>(null);
  const [fetchedSearchPath, setFetchedSearchPath] =
    useState<PathLoadItem | null>(null);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statsRes, telemetryRes] = await Promise.all([
        api.getStats(),
        api.getTelemetry(),
      ]);
      setStats(statsRes);
      setTelemetry(telemetryRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load stats");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return subscribeTelemetry(setTelemetry);
  }, [load]);

  const topPaths = telemetry?.top_loaded_paths ?? [];
  const terminalNodes = telemetry?.terminal_nodes ?? [];
  const localSearchMatch = activeSearch
    ? findInTopPaths(topPaths, activeSearch.src, activeSearch.dst)
    : null;

  useEffect(() => {
    if (!activeSearch || !telemetry) return;
    const inTop = findInTopPaths(
      telemetry.top_loaded_paths ?? [],
      activeSearch.src,
      activeSearch.dst
    );
    if (inTop) {
      setFetchedSearchPath(null);
      setSearchLoading(false);
      setSearchError(null);
      return;
    }

    let cancelled = false;
    setSearchLoading(true);
    api
      .getPathLoad(activeSearch.src, activeSearch.dst)
      .then((item) => {
        if (cancelled) return;
        setFetchedSearchPath(item);
        setSearchError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        setFetchedSearchPath(null);
        setSearchError(
          err instanceof Error ? err.message : "Failed to fetch path load"
        );
      })
      .finally(() => {
        if (!cancelled) setSearchLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeSearch, telemetry]);

  const handleSourceChange = (val: string) => {
    setSrcInput(val);
    if (val && val === dstInput) {
      setDstInput("");
    }
  };

  const handleSearch = () => {
    if (!srcInput || !dstInput || srcInput === dstInput) return;
    setSearchError(null);
    if (
      !activeSearch ||
      activeSearch.src !== srcInput ||
      activeSearch.dst !== dstInput
    ) {
      setFetchedSearchPath(null);
    }
    setActiveSearch((prev) => ({
      src: srcInput,
      dst: dstInput,
      seq: (prev?.seq ?? 0) + 1,
    }));
  };

  const handleClearSearch = () => {
    setSrcInput("");
    setDstInput("");
    setActiveSearch(null);
    setFetchedSearchPath(null);
    setSearchError(null);
    setSearchLoading(false);
  };

  const displayedPaths: PathLoadItem[] = activeSearch
    ? localSearchMatch
      ? [localSearchMatch]
      : fetchedSearchPath
      ? [fetchedSearchPath]
      : []
    : topPaths;

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold font-mono text-slate-800">
            Network Topology &amp; Simulator State
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Topology inventory and spectrum state across the London–Paris
            corridor.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 cursor-pointer disabled:opacity-50"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`}
          />
          Refresh
        </button>
      </div>

      {error && (
        <div className="px-4 py-2.5 rounded-lg bg-[#f8e9e9] border border-[#e6c5c5] text-[#8b2626] text-xs">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Optical Devices
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              {stats?.devices_count ?? "-"}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {stats
                ? `${stats.transponders_count} Transponders, ${stats.roadms_count} ROADMs`
                : "Loading..."}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#eaf0f6] text-[#3d5a80]">
            <Router className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Device Endpoints
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              {stats?.endpoints_count ?? "-"}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {stats
                ? `${stats.och_endpoints_count} Terminal, ${stats.oms_endpoints_count} Multiplexer Ports`
                : "Loading..."}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#e7f3ee] text-[#276749]">
            <Cable className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Total Links
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              {stats?.links_count ?? "-"}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {stats
                ? `${stats.och_links_count} Terminal, ${stats.oms_links_count} Multiplexer`
                : "Loading..."}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#f9f1e1] text-[#8a5a18]">
            <GitFork className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Spectrum Band
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              4.8 THz
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              384 FSUs @ 12.5 GHz (C-Band)
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#edf1f5] text-[#475569]">
            <Activity className="w-5 h-5" />
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Total Topological Capacity
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              {telemetry
                ? `${telemetry.total_topological_capacity_thz} THz`
                : "-"}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {telemetry
                ? `${telemetry.total_line_links} Line Links @ 4.8 THz`
                : "Loading..."}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#efeaf6] text-[#5b3d80]">
            <Gauge className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Consumed Capacity
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              {telemetry ? `${telemetry.consumed_capacity_thz} THz` : "-"}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {telemetry
                ? `${telemetry.consumed_capacity_pct}% of total`
                : "Loading..."}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#fceee8] text-[#9c4221]">
            <Zap className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Flex Slots Status
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              {telemetry
                ? `${telemetry.blocked_slots} / ${telemetry.total_slots}`
                : "-"}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {telemetry ? "In Use / Total FSUs" : "Loading..."}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#e6f4f6] text-[#1d6b78]">
            <Layers className="w-5 h-5" />
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Physical Resources
            </div>
            <div className="text-2xl font-bold text-slate-800 mt-1">
              {telemetry
                ? `${telemetry.used_transceivers} / ${telemetry.total_transceivers}`
                : "-"}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {telemetry ? "In Use / Total Transceivers" : "Loading..."}
            </div>
          </div>
          <div className="p-2.5 rounded-lg bg-[#faeaf0] text-[#9b2c59]">
            <Cpu className="w-5 h-5" />
          </div>
        </div>
      </div>

      <div className="space-y-3">
        <h2 className="text-sm font-bold font-mono text-slate-700">
          Live Statistics of Media Channels
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Active
              </div>
              <div className="text-2xl font-bold text-slate-800 mt-1">
                {telemetry ? telemetry.active_lightpaths : "-"}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                {telemetry ? "Provisioned & Transmitting" : "Loading..."}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#e7f3ee] text-[#276749]">
              <CheckCircle2 className="w-5 h-5" />
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Inactive
              </div>
              <div className="text-2xl font-bold text-slate-800 mt-1">
                {telemetry ? telemetry.inactive_lightpaths : "-"}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                {telemetry ? "Torn Down" : "Loading..."}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#edf1f5] text-[#475569]">
              <PauseCircle className="w-5 h-5" />
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Blocked
              </div>
              <div className="text-2xl font-bold text-slate-800 mt-1">
                {telemetry ? telemetry.blocked_lightpaths : "-"}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                {telemetry ? "Failed Requests" : "Loading..."}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#f8e9e9] text-[#9b2c2c]">
              <XCircle className="w-5 h-5" />
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-4 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Total Provisioned Bitrate
              </div>
              <div className="text-2xl font-bold text-slate-800 mt-1">
                {telemetry ? `${telemetry.active_bitrate_tbps} Tbps` : "-"}
              </div>
              <div className="text-xs text-slate-500 mt-0.5">
                {telemetry
                  ? `${telemetry.active_bitrate_gbps} Gbps Active`
                  : "Loading..."}
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-[#eaf0f6] text-[#3d5a80]">
              <Radio className="w-5 h-5" />
            </div>
          </div>
        </div>
      </div>

      <div className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-sm font-bold font-mono text-slate-700">
            Top 20 Paths by Current Load
          </h2>
          <span className="text-xs font-mono text-slate-500">
            {telemetry
              ? activeSearch
                ? localSearchMatch
                  ? `Filtered from Top 20 (${activeSearch.src} -> ${activeSearch.dst})`
                  : `Fetched path (${activeSearch.src} -> ${activeSearch.dst})`
                : `Showing ${topPaths.length} of ${telemetry.total_cached_paths} paths`
              : "Loading..."}
          </span>
        </div>

        <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={srcInput}
                onChange={(e) => handleSourceChange(e.target.value)}
                aria-label="Source node"
                className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs text-slate-800 focus:outline-none focus:border-[#3d5a80]"
              >
                <option value="">Select Source...</option>
                {terminalNodes.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
              <span className="text-xs text-slate-400">&rarr;</span>
              <select
                value={dstInput}
                onChange={(e) => setDstInput(e.target.value)}
                aria-label="Destination node"
                className="bg-white border border-slate-300 rounded-lg px-2.5 py-1.5 text-xs text-slate-800 focus:outline-none focus:border-[#3d5a80]"
              >
                <option value="">Select Destination...</option>
                {terminalNodes.map((n) => (
                  <option key={n} value={n} disabled={n === srcInput}>
                    {n}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleSearch}
                disabled={!srcInput || !dstInput || srcInput === dstInput}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-[#3d5a80] text-white hover:bg-[#324b6b] cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <Search className="w-3.5 h-3.5" />
                Search
              </button>
              {(activeSearch || srcInput || dstInput) && (
                <button
                  type="button"
                  onClick={handleClearSearch}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                  Clear
                </button>
              )}
            </div>
            {searchError && (
              <span className="text-xs text-[#9b2c2c]">{searchError}</span>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#f4f6f8] text-[11px] uppercase tracking-wider text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-2.5 font-semibold w-12">#</th>
                  <th className="px-4 py-2.5 font-semibold">
                    Source &rarr; Destination
                  </th>
                  <th className="px-4 py-2.5 font-semibold">Node Path</th>
                  <th className="px-4 py-2.5 font-semibold">Consumed FSUs</th>
                  <th className="px-4 py-2.5 font-semibold min-w-[160px]">
                    Current Load
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {!telemetry ||
                (activeSearch && searchLoading && !displayedPaths.length) ? (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-6 text-center text-slate-400 text-xs"
                    >
                      Loading...
                    </td>
                  </tr>
                ) : searchError && activeSearch ? (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-6 text-center text-[#9b2c2c] text-xs"
                    >
                      {searchError}
                    </td>
                  </tr>
                ) : displayedPaths.length ? (
                  displayedPaths.map((p, idx) => (
                    <tr
                      key={`${p.source}-${p.destination}`}
                      className="hover:bg-slate-50/80"
                    >
                      <td className="px-4 py-2.5 font-mono text-xs text-slate-500">
                        {p.rank ?? idx + 1}
                      </td>
                      <td className="px-4 py-2.5 font-semibold text-slate-800 whitespace-nowrap">
                        {p.source} &rarr; {p.destination}
                      </td>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-mono font-semibold px-2 py-0.5 rounded bg-[#edf1f5] text-slate-700 shrink-0">
                            {p.hops_count} hops
                          </span>
                          <span className="font-mono text-xs text-slate-600">
                            {p.node_path.join(" -> ")}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        <span className="text-xs font-mono font-medium px-2 py-0.5 rounded bg-[#edf1f5] text-slate-700">
                          {p.consumed_slots} / {p.total_slots}
                        </span>
                      </td>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2">
                          <div className="flex-1 h-1.5 rounded bg-slate-200 overflow-hidden">
                            <div
                              className={`h-full rounded ${
                                p.load_pct >= 60
                                  ? "bg-[#9c4221]"
                                  : "bg-[#3d5a80]"
                              }`}
                              style={{
                                width: `${Math.min(100, p.load_pct)}%`,
                              }}
                            />
                          </div>
                          <span className="text-xs font-mono text-slate-600 w-12 text-right">
                            {p.load_pct}%
                          </span>
                        </div>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td
                      colSpan={5}
                      className="px-4 py-6 text-center text-slate-400 text-xs"
                    >
                      No cached paths available.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
