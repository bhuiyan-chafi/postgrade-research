import { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw, Search, X } from "lucide-react";
import { api } from "../api";
import type { LightpathDetail, LightpathStats, LightpathSummary } from "../types";

function fmtNum(n: number, digits = 2): string {
  return Number.isFinite(n) ? n.toFixed(digits).replace(/\.00$/, "") : "-";
}

function StatusPill({ status }: { status: string }) {
  const s = status.toLowerCase();
  const styles =
    s === "active"
      ? "bg-[#e7f3ee] text-[#276749]"
      : s === "failed"
      ? "bg-[#f8e9e9] text-[#9b2c2c]"
      : "bg-[#edf1f5] text-[#475569]";

  return (
    <span
      className={`inline-flex items-center text-[11px] font-semibold uppercase tracking-wide px-2 py-0.5 rounded-md ${styles}`}
    >
      {s}
    </span>
  );
}

export default function Lightpaths() {
  const [stats, setStats] = useState<LightpathStats>({ active: 0, inactive: 0, failed: 0 });
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<LightpathSummary[]>([]);
  const [open, setOpen] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const [detail, setDetail] = useState<LightpathDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingStats, setLoadingStats] = useState(true);

  const wrapRef = useRef<HTMLDivElement>(null);
  const timerRef = useRef<number | null>(null);

  const loadStats = useCallback(async () => {
    setLoadingStats(true);
    setError(null);
    try {
      setStats(await api.getLightpathStats());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load lightpath stats");
    } finally {
      setLoadingStats(false);
    }
  }, []);

  useEffect(() => {
    void loadStats();
  }, [loadStats]);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const fetchOptions = useCallback(async (q: string) => {
    try {
      const items = await api.searchLightpaths(q);
      setOptions(items);
      setActiveIdx(-1);
      setOpen(true);
    } catch {
      setOptions([]);
      setOpen(false);
    }
  }, []);

  const handleInputChange = (value: string) => {
    setQuery(value);
    if (timerRef.current) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      void fetchOptions(value);
    }, 150);
  };

  const selectItem = async (item: LightpathSummary) => {
    setQuery(item.name);
    setOpen(false);
    setError(null);
    try {
      setDetail(await api.getLightpathDetail(item.uuid));
    } catch (err) {
      setDetail(null);
      setError(err instanceof Error ? err.message : "Failed to load lightpath details");
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!open || !options.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIdx((i) => (i + 1) % options.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIdx((i) => (i - 1 + options.length) % options.length);
    } else if (e.key === "Enter" && activeIdx >= 0) {
      e.preventDefault();
      void selectItem(options[activeIdx]);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  };

  const clearSearch = () => {
    setQuery("");
    setDetail(null);
    setOptions([]);
    setOpen(false);
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl font-bold font-mono text-slate-800">Lightpaths</h1>
        <button
          type="button"
          onClick={() => void loadStats()}
          disabled={loadingStats}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 cursor-pointer disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loadingStats ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="px-4 py-2.5 rounded-lg bg-[#f8e9e9] border border-[#e6c5c5] text-[#8b2626] text-xs">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl px-5 py-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Active
            </div>
            <div className="text-3xl font-bold text-slate-800 mt-0.5">{stats.active}</div>
          </div>
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase px-2.5 py-1 rounded-md bg-[#e7f3ee] text-[#276749]">
            <span className="w-2 h-2 rounded-full bg-[#276749]" />
            Active
          </span>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl px-5 py-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Inactive
            </div>
            <div className="text-3xl font-bold text-slate-800 mt-0.5">{stats.inactive}</div>
          </div>
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase px-2.5 py-1 rounded-md bg-[#edf1f5] text-[#475569]">
            <span className="w-2 h-2 rounded-full bg-[#475569]" />
            Inactive
          </span>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl px-5 py-4 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Failed
            </div>
            <div className="text-3xl font-bold text-slate-800 mt-0.5">{stats.failed}</div>
          </div>
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase px-2.5 py-1 rounded-md bg-[#f8e9e9] text-[#9b2c2c]">
            <span className="w-2 h-2 rounded-full bg-[#9b2c2c]" />
            Failed
          </span>
        </div>
      </div>

      <div ref={wrapRef} className="relative">
        <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          type="text"
          value={query}
          onChange={(e) => handleInputChange(e.target.value)}
          onFocus={() => void fetchOptions(query)}
          onKeyDown={handleKeyDown}
          placeholder="Search lightpath by name..."
          autoComplete="off"
          className="w-full bg-white border border-slate-300 rounded-xl pl-10 pr-9 py-2.5 text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none focus:border-[#3d5a80] focus:ring-2 focus:ring-[#3d5a80]/15"
        />
        {query && (
          <button
            type="button"
            onClick={clearSearch}
            aria-label="Clear"
            className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        )}

        {open && (
          <div className="absolute left-0 right-0 top-[calc(100%+4px)] z-20 bg-white border border-slate-200 rounded-xl shadow-md max-h-72 overflow-y-auto divide-y divide-slate-100">
            {options.length ? (
              options.map((it, i) => (
                <button
                  key={it.uuid}
                  type="button"
                  onClick={() => void selectItem(it)}
                  className={`w-full text-left px-4 py-2.5 flex items-center justify-between gap-3 text-sm cursor-pointer ${
                    i === activeIdx ? "bg-[#f4f6f8]" : "hover:bg-[#f4f6f8]"
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-semibold text-slate-800 truncate">{it.name}</span>
                    <span className="text-xs font-mono text-slate-400 truncate">
                      {it.source} &rarr; {it.destination}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="text-xs font-mono text-slate-500">
                      {fmtNum(it.bitrate)} Gbps
                    </span>
                    <StatusPill status={it.status} />
                  </div>
                </button>
              ))
            ) : (
              <div className="px-4 py-3 text-xs text-slate-400">No matching lightpaths</div>
            )}
          </div>
        )}
      </div>

      {detail && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <div className="flex flex-wrap items-start justify-between gap-2 mb-4">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-slate-800">
                    {detail.lightpath.name}
                  </h2>
                  <StatusPill status={detail.lightpath.status} />
                </div>
                <div className="text-xs font-mono text-slate-500 mt-1">
                  {detail.lightpath.source} &rarr; {detail.lightpath.destination}
                </div>
              </div>
              <div className="text-xs font-mono text-slate-400">{detail.lightpath.uuid}</div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
              <div className="bg-[#f4f6f8] rounded-lg px-3.5 py-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Bitrate
                </div>
                <div className="text-sm font-semibold font-mono text-slate-800 mt-0.5">
                  {fmtNum(detail.lightpath.bitrate)} Gbps
                </div>
              </div>
              <div className="bg-[#f4f6f8] rounded-lg px-3.5 py-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Total Slots
                </div>
                <div className="text-sm font-semibold font-mono text-slate-800 mt-0.5">
                  {detail.lightpath.slots}
                </div>
              </div>
              <div className="bg-[#f4f6f8] rounded-lg px-3.5 py-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Bandwidth
                </div>
                <div className="text-sm font-semibold font-mono text-slate-800 mt-0.5">
                  {fmtNum(detail.lightpath.bandwidth)} GHz
                </div>
              </div>
              <div className="bg-[#f4f6f8] rounded-lg px-3.5 py-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Aggregated Paths
                </div>
                <div className="text-sm font-semibold font-mono text-slate-800 mt-0.5">
                  {detail.lightpath.channel_aggregated}
                </div>
              </div>
              <div className="bg-[#f4f6f8] rounded-lg px-3.5 py-2.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Created
                </div>
                <div className="text-xs font-medium text-slate-700 mt-1">
                  {detail.lightpath.created_at
                    ? new Date(detail.lightpath.created_at).toLocaleString()
                    : "-"}
                </div>
              </div>
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <div className="flex items-center justify-between mb-3">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Channel Paths ({detail.paths.length})
              </span>
              <span className="text-[11px] font-mono text-slate-400">C-Band 384 FSUs</span>
            </div>

            {detail.paths.length ? (
              <div className="space-y-3">
                {detail.paths.map((p, idx) => {
                  const endIdx = p.starting_index + p.slots - 1;
                  const leftPct = Math.min(100, (p.starting_index / 384) * 100);
                  const widthPct = Math.max(
                    0.8,
                    Math.min(100 - leftPct, (p.slots / 384) * 100)
                  );
                  const margin = p.calculated_gsnr - p.required_gsnr;

                  return (
                    <div
                      key={p.uuid}
                      className="bg-[#f4f6f8] border border-slate-200 rounded-lg p-4 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-semibold px-2 py-0.5 rounded bg-[#3d5a80] text-white">
                            #{idx + 1}
                          </span>
                          <span className="font-mono text-xs font-semibold text-slate-800">
                            {p.source} &rarr; {p.destination}
                          </span>
                        </div>
                        <span className="font-mono text-[11px] text-slate-400">{p.uuid}</span>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        {p.path.map((hop, hi) => (
                          <span key={`${p.uuid}-${hi}`} className="inline-flex items-center gap-1.5">
                            <span className="bg-white border border-slate-200 rounded px-2 py-0.5 font-mono text-xs text-slate-700">
                              {hop}
                            </span>
                            {hi < p.path.length - 1 && (
                              <span className="text-slate-400 text-xs">&rarr;</span>
                            )}
                          </span>
                        ))}
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5">
                        <div className="bg-white rounded-md px-3 py-2 border border-slate-200/70">
                          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                            Slots
                          </div>
                          <div className="text-sm font-semibold font-mono text-slate-800">
                            {p.slots}
                          </div>
                        </div>
                        <div className="bg-white rounded-md px-3 py-2 border border-slate-200/70">
                          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                            Starting Index
                          </div>
                          <div className="text-sm font-semibold font-mono text-slate-800">
                            {p.starting_index}{" "}
                            <span className="text-xs font-normal text-slate-400">
                              ({p.starting_index}–{endIdx})
                            </span>
                          </div>
                        </div>
                        <div className="bg-white rounded-md px-3 py-2 border border-slate-200/70">
                          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                            Central Freq
                          </div>
                          <div className="text-sm font-semibold font-mono text-slate-800">
                            {fmtNum(p.central_frequency, 4)} THz
                          </div>
                        </div>
                        <div className="bg-white rounded-md px-3 py-2 border border-slate-200/70">
                          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                            Required GSNR
                          </div>
                          <div className="text-sm font-semibold font-mono text-slate-800">
                            {fmtNum(p.required_gsnr)} dB
                          </div>
                        </div>
                        <div className="bg-white rounded-md px-3 py-2 border border-slate-200/70">
                          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                            Calculated GSNR
                          </div>
                          <div className="text-sm font-semibold font-mono text-slate-800 flex items-center gap-1.5">
                            <span>{fmtNum(p.calculated_gsnr)} dB</span>
                            <span
                              className={`text-[11px] font-semibold px-1.5 py-0.5 rounded ${
                                margin >= 0
                                  ? "bg-[#e7f3ee] text-[#276749]"
                                  : "bg-[#f8e9e9] text-[#9b2c2c]"
                              }`}
                            >
                              {margin >= 0 ? "+" : ""}
                              {margin.toFixed(2)}
                            </span>
                          </div>
                        </div>
                      </div>

                      <div
                        className="relative h-1.5 rounded bg-slate-200 overflow-hidden"
                        title={`FSU ${p.starting_index}–${endIdx} / 384`}
                      >
                        <div
                          className="absolute top-0 bottom-0 bg-[#3d5a80] rounded"
                          style={{
                            left: `${leftPct.toFixed(2)}%`,
                            width: `${widthPct.toFixed(2)}%`,
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="text-xs text-slate-400">No channel paths recorded.</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
