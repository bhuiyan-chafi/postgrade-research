import { useCallback, useEffect, useState } from "react";
import { Cpu, GitFork, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { Device, Link } from "../types";

type LinkFilter = "all" | "multiplexer" | "terminal";

const TERMINAL_LINK_TYPES = new Set(["och", "srg", "ingress", "client", "add-drop"]);

function linkCategory(linkType: string): "terminal" | "multiplexer" {
  return TERMINAL_LINK_TYPES.has(linkType.toLowerCase()) ? "terminal" : "multiplexer";
}

export default function DevicesLinks() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [links, setLinks] = useState<Link[]>([]);
  const [filter, setFilter] = useState<LinkFilter>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getDevicesLinks();
      setDevices(data.devices || []);
      setLinks(data.links || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load devices & links");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const multiplexerCount = links.filter((l) => linkCategory(l.link_type) === "multiplexer").length;
  const terminalCount = links.filter((l) => linkCategory(l.link_type) === "terminal").length;
  const visibleLinks =
    filter === "all" ? links : links.filter((l) => linkCategory(l.link_type) === filter);

  const filterBtn = (type: LinkFilter, label: string) => (
    <button
      type="button"
      onClick={() => setFilter(type)}
      className={`px-2.5 py-1 rounded-md text-xs font-medium border cursor-pointer transition-colors ${
        filter === type
          ? "bg-[#3d5a80] text-white border-[#3d5a80]"
          : "bg-white text-slate-600 border-slate-300 hover:bg-slate-50"
      }`}
    >
      {label}
    </button>
  );

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl font-bold font-mono text-slate-800">Devices &amp; Links</h1>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 cursor-pointer disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="px-4 py-2.5 rounded-lg bg-[#f8e9e9] border border-[#e6c5c5] text-[#8b2626] text-xs">
          {error}
        </div>
      )}

      <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
          <Cpu className="w-4 h-4" />
          Provisioned Devices ({devices.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-[#f4f6f8] text-[11px] uppercase tracking-wider text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-2.5 font-semibold">Device Name</th>
                <th className="px-4 py-2.5 font-semibold">Type</th>
                <th className="px-4 py-2.5 font-semibold">Model</th>
                <th className="px-4 py-2.5 font-semibold">Terminal Ports</th>
                <th className="px-4 py-2.5 font-semibold">Multiplexer Ports</th>
                <th className="px-4 py-2.5 font-semibold">Total Endpoints</th>
                <th className="px-4 py-2.5 font-semibold">UUID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && !devices.length ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-slate-400 text-xs">
                    Loading...
                  </td>
                </tr>
              ) : devices.length ? (
                devices.map((d) => (
                  <tr key={d.uuid} className="hover:bg-slate-50/80">
                    <td className="px-4 py-2.5 font-semibold text-slate-800">{d.name}</td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`text-xs font-medium px-2 py-0.5 rounded ${
                          d.type === "optical-transponder"
                            ? "bg-[#eaf0f6] text-[#3d5a80]"
                            : "bg-[#edf1f5] text-slate-700"
                        }`}
                      >
                        {d.type}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-xs text-slate-700">
                      {d.model}
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded bg-[#e0e7ff] text-[#3730a3]">
                        {d.och_count}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="text-xs font-mono font-semibold px-2 py-0.5 rounded bg-[#fef3c7] text-[#92400e]">
                        {d.oms_count}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 font-semibold font-mono text-slate-800">
                      {d.total_endpoints}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-xs text-slate-400">
                      {d.uuid}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-slate-400 text-xs">
                    No devices found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
            <GitFork className="w-4 h-4" />
            Optical Links &amp; Spectrum Status ({visibleLinks.length})
          </div>
          <div className="flex items-center gap-1.5">
            {filterBtn("all", `All (${links.length})`)}
            {filterBtn("multiplexer", `Multiplexer (${multiplexerCount})`)}
            {filterBtn("terminal", `Terminal (${terminalCount})`)}
          </div>
        </div>

        <div className="overflow-x-auto max-h-[520px] overflow-y-auto">
          <table className="w-full text-sm text-left">
            <thead className="sticky top-0 z-10 bg-[#f4f6f8] text-[11px] uppercase tracking-wider text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-2.5 font-semibold">Link Name</th>
                <th className="px-4 py-2.5 font-semibold">Type</th>
                <th className="px-4 py-2.5 font-semibold">Length</th>
                <th className="px-4 py-2.5 font-semibold">Source</th>
                <th className="px-4 py-2.5 font-semibold">Destination</th>
                <th className="px-4 py-2.5 font-semibold">Available FSUs</th>
                <th className="px-4 py-2.5 font-semibold">Occupancy</th>
                <th className="px-4 py-2.5 font-semibold">UUID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && !links.length ? (
                <tr>
                  <td colSpan={8} className="px-4 py-6 text-center text-slate-400 text-xs">
                    Loading...
                  </td>
                </tr>
              ) : visibleLinks.length ? (
                visibleLinks.map((l) => (
                  <tr key={l.uuid} className="hover:bg-slate-50/80">
                    <td className="px-4 py-2.5 font-semibold text-slate-800">{l.name}</td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`text-xs font-semibold uppercase px-2 py-0.5 rounded ${
                          linkCategory(l.link_type) === "multiplexer"
                            ? "bg-[#fef3c7] text-[#92400e]"
                            : "bg-[#eaf0f6] text-[#3d5a80]"
                        }`}
                      >
                        {linkCategory(l.link_type)}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-xs text-slate-600">
                      {l.length} km
                    </td>
                    <td className="px-4 py-2.5 text-xs">
                      <strong className="text-slate-800">{l.src_device}</strong>:
                      <code className="text-slate-600">{l.src_endpoint}</code>
                    </td>
                    <td className="px-4 py-2.5 text-xs">
                      <strong className="text-slate-800">{l.dst_device}</strong>:
                      <code className="text-slate-600">{l.dst_endpoint}</code>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="text-xs font-mono font-medium px-2 py-0.5 rounded bg-[#e7f3ee] text-[#276749]">
                        {l.available_fsus} / {l.total_fsus}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 min-w-[140px]">
                      <div className="flex items-center gap-2">
                        <div className="flex-1 h-1.5 rounded bg-slate-200 overflow-hidden">
                          <div
                            className="h-full bg-[#3d5a80] rounded"
                            style={{ width: `${Math.min(100, l.occupancy_pct)}%` }}
                          />
                        </div>
                        <span className="text-xs font-mono text-slate-500 w-10 text-right">
                          {l.occupancy_pct}%
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-xs text-slate-400">
                      {l.uuid}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={8} className="px-4 py-6 text-center text-slate-400 text-xs">
                    No links found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
