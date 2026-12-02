import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Cable,
  Gauge,
  GitFork,
  RefreshCw,
  Router,
  Zap,
} from "lucide-react";
import { api, subscribeTelemetry } from "../api";
import type { DashboardStats, TelemetryData } from "../types";

export default function Dashboard() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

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
      </div>
    </div>
  );
}
