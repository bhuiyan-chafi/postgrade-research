import { useEffect, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Gauge,
  GitFork,
  Network,
  Server,
  Share2,
} from "lucide-react";
import { api } from "../api";
import type { HealthStatus } from "../types";

export default function Layout() {
  const [health, setHealth] = useState<HealthStatus | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getHealth()
      .then((h) => {
        if (active) setHealth(h);
      })
      .catch((err: unknown) => {
        if (active) {
          setHealth({
            healthy: false,
            database: "",
            error: err instanceof Error ? err.message : "Healthcheck failed",
          });
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
      isActive
        ? "bg-slate-800 text-white"
        : "text-slate-300 hover:text-white hover:bg-slate-800/60"
    }`;

  return (
    <div className="min-h-screen flex flex-col bg-[#f6f8fa] text-slate-800">
      <header className="sticky top-0 z-30 bg-slate-900 text-white border-b border-slate-800">
        <div className="w-full px-6 h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <NavLink
              to="/"
              className="flex items-center gap-2 font-bold tracking-tight"
            >
              <Network className="w-5 h-5 text-sky-400" />
              <span>QoT Simulator</span>
            </NavLink>

            <nav className="flex items-center gap-1">
              <NavLink to="/" end className={navClass}>
                <Gauge className="w-4 h-4" />
                Dashboard
              </NavLink>
              <NavLink to="/topology" className={navClass}>
                <Share2 className="w-4 h-4" />
                Topology
              </NavLink>
              <NavLink to="/devices-links" className={navClass}>
                <Server className="w-4 h-4" />
                Devices &amp; Links
              </NavLink>
              <NavLink to="/lightpaths" className={navClass}>
                <GitFork className="w-4 h-4" />
                Lightpaths
              </NavLink>
            </nav>
          </div>

          <div>
            {health?.healthy ? (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-md bg-[#1f4d3a] text-[#c6ebd9]">
                <CheckCircle2 className="w-3.5 h-3.5" />
                DB Connected: {health.database}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-md bg-[#6b2626] text-[#f8d7d7]">
                <AlertTriangle className="w-3.5 h-3.5" />
                {health ? "DB Disconnected" : "Checking DB..."}
              </span>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1 w-full px-6 py-6">
        {health && !health.healthy && health.error && (
          <div className="mb-4 px-4 py-3 rounded-lg bg-[#f8e9e9] border border-[#e6c5c5] text-[#8b2626] text-sm flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{health.error}</span>
          </div>
        )}
        <Outlet />
      </main>

      <footer className="border-t border-slate-200 bg-white text-slate-500 text-xs">
        <div className="w-full px-6 py-3 flex flex-wrap justify-between items-center gap-2">
          <div>
            <strong className="text-slate-700">
              Optical Network Simulator
            </strong>{" "}
            — C-Band (4.8 THz / 384 FSUs @ 12.5 GHz)
          </div>
        </div>
      </footer>
    </div>
  );
}
