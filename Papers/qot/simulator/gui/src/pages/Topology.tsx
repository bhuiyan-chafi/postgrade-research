import { useCallback, useEffect, useRef, useState } from "react";
import { drag as d3Drag } from "d3-drag";
import {
  forceCenter,
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type Simulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import { select } from "d3-selection";
import { zoom as d3Zoom, zoomIdentity, type ZoomBehavior } from "d3-zoom";
import { Maximize2, RefreshCw, ZoomIn, ZoomOut } from "lucide-react";
import { api } from "../api";
import type { TopologyEdge, TopologyNode } from "../types";

interface SimNode extends TopologyNode, SimulationNodeDatum {}

interface SimLink extends Omit<TopologyEdge, "source" | "target">, SimulationLinkDatum<SimNode> {
  source: string | SimNode;
  target: string | SimNode;
}

const RAINBOW_STOPS = [
  { offset: "0%", color: "#dc4c4c" },
  { offset: "20%", color: "#e08b36" },
  { offset: "40%", color: "#d4b738" },
  { offset: "60%", color: "#3b9d72" },
  { offset: "80%", color: "#3d7ec2" },
  { offset: "100%", color: "#7a5ac2" },
];

type SelectedItem =
  | { kind: "node"; data: TopologyNode }
  | { kind: "edge"; data: TopologyEdge }
  | null;

export default function Topology() {
  const [nodes, setNodes] = useState<TopologyNode[]>([]);
  const [edges, setEdges] = useState<TopologyEdge[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<SelectedItem>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const zoomRef = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setSelected(null);
    try {
      const data = await api.getTopology();
      setNodes(data.nodes || []);
      setEdges(data.edges || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load topology");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const svgEl = svgRef.current;
    const box = containerRef.current;
    if (!svgEl || !box || !nodes.length) return;

    const width = box.clientWidth || 960;
    const height = box.clientHeight || 600;

    const simNodes: SimNode[] = nodes.map((n) => ({ ...n }));
    const simLinks: SimLink[] = edges.map((e) => ({ ...e }));

    const svg = select(svgEl);
    svg.selectAll("*").remove();

    const defs = svg.append("defs");

    // Rainbow gradient for multiplexer (ROADM) nodes
    const nodeGrad = defs
      .append("linearGradient")
      .attr("id", "node-rainbow-grad")
      .attr("x1", "0%")
      .attr("y1", "0%")
      .attr("x2", "100%")
      .attr("y2", "100%");
    RAINBOW_STOPS.forEach((s) => {
      nodeGrad.append("stop").attr("offset", s.offset).attr("stop-color", s.color);
    });

    // Per-edge userSpaceOnUse gradients for multiplexer <-> multiplexer links
    const edgeGradients = defs
      .selectAll<SVGLinearGradientElement, SimLink>("linearGradient.edge-grad")
      .data(simLinks.filter((l) => l.category === "multiplexer-multiplexer"))
      .enter()
      .append("linearGradient")
      .attr("class", "edge-grad")
      .attr("id", (_, i) => `edge-rainbow-${i}`)
      .attr("gradientUnits", "userSpaceOnUse");

    edgeGradients.each(function () {
      const g = select(this);
      RAINBOW_STOPS.forEach((s) => {
        g.append("stop").attr("offset", s.offset).attr("stop-color", s.color);
      });
    });

    const gradIdByEdge = new Map<string, string>();
    let gIdx = 0;
    simLinks.forEach((l) => {
      if (l.category === "multiplexer-multiplexer") {
        gradIdByEdge.set(l.id, `url(#edge-rainbow-${gIdx++})`);
      }
    });

    const viewport = svg.append("g").attr("class", "viewport");

    const zoomBehavior = d3Zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.25, 4])
      .on("zoom", (event) => {
        viewport.attr("transform", event.transform.toString());
      });

    svg.call(zoomBehavior);
    svg.on("click", (event) => {
      if (event.target === svgEl) setSelected(null);
    });
    zoomRef.current = zoomBehavior;

    // Edges layer
    const linkGroup = viewport.append("g").attr("class", "links");
    const linkLines = linkGroup
      .selectAll<SVGLineElement, SimLink>("line")
      .data(simLinks)
      .enter()
      .append("line")
      .attr("stroke", (d) =>
        d.category === "terminal-multiplexer"
          ? "#cf3a3a"
          : d.category === "multiplexer-multiplexer"
          ? gradIdByEdge.get(d.id) || "#3d5a80"
          : "#94a3b8"
      )
      .attr("stroke-width", (d) => (d.category === "multiplexer-multiplexer" ? 4 : 2.5))
      .attr("stroke-linecap", "round")
      .style("cursor", "pointer")
      .on("click", (event, d) => {
        event.stopPropagation();
        const orig = edges.find((e) => e.id === d.id);
        if (orig) setSelected({ kind: "edge", data: orig });
      });

    // Edge Nx badges
    const edgeLabels = viewport
      .append("g")
      .attr("class", "edge-labels")
      .selectAll<SVGGElement, SimLink>("g")
      .data(simLinks)
      .enter()
      .append("g")
      .style("cursor", "pointer")
      .on("click", (event, d) => {
        event.stopPropagation();
        const orig = edges.find((e) => e.id === d.id);
        if (orig) setSelected({ kind: "edge", data: orig });
      });

    edgeLabels
      .append("rect")
      .attr("rx", 6)
      .attr("ry", 6)
      .attr("height", 20)
      .attr("y", -10)
      .attr("fill", "#ffffff")
      .attr("stroke", (d) =>
        d.category === "terminal-multiplexer" ? "#e8b4b4" : "#cbd5e1"
      )
      .attr("stroke-width", 1);

    edgeLabels
      .append("text")
      .attr("text-anchor", "middle")
      .attr("dy", "0.35em")
      .attr("font-size", "11px")
      .attr("font-family", "ui-monospace, SFMono-Regular, Menlo, monospace")
      .attr("font-weight", "600")
      .attr("fill", (d) =>
        d.category === "terminal-multiplexer" ? "#b42b2b" : "#334155"
      )
      .text((d) =>
        d.distance_km > 0 ? `${d.label} · ${d.distance_km}km` : d.label
      );

    // Size each pill rect to its text width
    edgeLabels.each(function () {
      const grp = select(this);
      const txt = grp.select<SVGTextElement>("text").node();
      const w = (txt ? txt.getComputedTextLength() : 28) + 12;
      grp.select("rect").attr("width", w).attr("x", -w / 2);
    });

    // Nodes layer
    const nodeGroup = viewport
      .append("g")
      .attr("class", "nodes")
      .selectAll<SVGGElement, SimNode>("g")
      .data(simNodes)
      .enter()
      .append("g")
      .style("cursor", "grab")
      .on("click", (event, d) => {
        event.stopPropagation();
        const orig = nodes.find((n) => n.id === d.id);
        if (orig) setSelected({ kind: "node", data: orig });
      });

    // Outer subtle ring
    nodeGroup
      .append("circle")
      .attr("r", (d) => (d.category === "multiplexer" ? 24 : 20))
      .attr("fill", (d) =>
        d.category === "terminal" ? "#94a3b8" : "url(#node-rainbow-grad)"
      )
      .attr("stroke", (d) => (d.category === "terminal" ? "#475569" : "#ffffff"))
      .attr("stroke-width", (d) => (d.category === "terminal" ? 2 : 3))
      .style("filter", "drop-shadow(0 1px 2px rgba(15, 23, 42, 0.16))");

    // Inner role tag
    nodeGroup
      .append("text")
      .attr("text-anchor", "middle")
      .attr("dy", "0.35em")
      .attr("font-size", "10px")
      .attr("font-weight", "700")
      .attr("fill", "#ffffff")
      .style("pointer-events", "none")
      .text((d) => (d.category === "terminal" ? "TRX" : "RDM"));

    // Node name label below circle
    nodeGroup
      .append("text")
      .attr("text-anchor", "middle")
      .attr("y", (d) => (d.category === "multiplexer" ? 39 : 35))
      .attr("font-size", "12px")
      .attr("font-family", "ui-monospace, SFMono-Regular, Menlo, monospace")
      .attr("font-weight", "600")
      .attr("fill", "#1e293b")
      .style("pointer-events", "none")
      .text((d) => d.name);

    const simulation: Simulation<SimNode, SimLink> = forceSimulation<SimNode>(simNodes)
      .force(
        "link",
        forceLink<SimNode, SimLink>(simLinks)
          .id((d) => d.id)
          .distance((d) => (d.category === "terminal-multiplexer" ? 130 : 220))
      )
      .force("charge", forceManyBody().strength(-580))
      .force("center", forceCenter(width / 2, height / 2))
      .force("collide", forceCollide<SimNode>(52))
      .force("x", forceX(width / 2).strength(0.05))
      .force("y", forceY(height / 2).strength(0.05));

    const dragBehavior = d3Drag<SVGGElement, SimNode>()
      .on("start", (event, d) => {
        if (!event.active) simulation.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
      })
      .on("drag", (event, d) => {
        d.fx = event.x;
        d.fy = event.y;
      })
      .on("end", (event, d) => {
        if (!event.active) simulation.alphaTarget(0);
        d.fx = null;
        d.fy = null;
      });

    nodeGroup.call(dragBehavior);

    simulation.on("tick", () => {
      linkLines
        .attr("x1", (d) => (d.source as SimNode).x ?? 0)
        .attr("y1", (d) => (d.source as SimNode).y ?? 0)
        .attr("x2", (d) => (d.target as SimNode).x ?? 0)
        .attr("y2", (d) => (d.target as SimNode).y ?? 0);

      edgeGradients
        .attr("x1", (d) => (d.source as SimNode).x ?? 0)
        .attr("y1", (d) => (d.source as SimNode).y ?? 0)
        .attr("x2", (d) => (d.target as SimNode).x ?? 0)
        .attr("y2", (d) => (d.target as SimNode).y ?? 0);

      edgeLabels.attr("transform", (d) => {
        const s = d.source as SimNode;
        const t = d.target as SimNode;
        const mx = ((s.x ?? 0) + (t.x ?? 0)) / 2;
        const my = ((s.y ?? 0) + (t.y ?? 0)) / 2;
        return `translate(${mx}, ${my})`;
      });

      nodeGroup.attr("transform", (d) => `translate(${d.x ?? 0}, ${d.y ?? 0})`);
    });

    return () => {
      simulation.stop();
    };
  }, [nodes, edges]);

  const handleZoom = (factor: number) => {
    if (!svgRef.current || !zoomRef.current) return;
    select(svgRef.current).call(zoomRef.current.scaleBy, factor);
  };

  const handleReset = () => {
    if (!svgRef.current || !zoomRef.current) return;
    select(svgRef.current).call(zoomRef.current.transform, zoomIdentity);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-bold font-mono text-slate-800">Topology</h1>
          <span className="text-xs font-mono px-2.5 py-1 rounded-md bg-white border border-slate-200 text-slate-500">
            {nodes.length} nodes &middot; {edges.length} link bundles
          </span>
        </div>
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

      <div
        ref={containerRef}
        className="relative w-full h-[calc(100vh-13rem)] min-h-[520px] bg-white border border-slate-200 rounded-xl overflow-hidden"
        style={{
          backgroundImage: "radial-gradient(#dbe2ea 1px, transparent 1px)",
          backgroundSize: "22px 22px",
        }}
      >
        <svg ref={svgRef} className="w-full h-full select-none" />

        {/* Zoom Controls */}
        <div className="absolute top-3 right-3 flex flex-col gap-1 bg-white/95 border border-slate-200 rounded-lg p-1 shadow-xs">
          <button
            type="button"
            onClick={() => handleZoom(1.25)}
            title="Zoom in"
            className="p-1.5 rounded text-slate-600 hover:bg-slate-100 cursor-pointer"
          >
            <ZoomIn className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => handleZoom(0.8)}
            title="Zoom out"
            className="p-1.5 rounded text-slate-600 hover:bg-slate-100 cursor-pointer"
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={handleReset}
            title="Reset view"
            className="p-1.5 rounded text-slate-600 hover:bg-slate-100 cursor-pointer"
          >
            <Maximize2 className="w-4 h-4" />
          </button>
        </div>

        {/* Selected Inspector */}
        {selected && (
          <div className="absolute top-3 left-3 max-w-xs bg-white/95 border border-slate-200 rounded-lg px-3.5 py-2.5 shadow-xs text-xs space-y-1">
            {selected.kind === "node" ? (
              <>
                <div className="font-mono font-bold text-slate-800">{selected.data.name}</div>
                <div className="text-slate-500">
                  {selected.data.type} &middot; <code className="text-slate-700">{selected.data.model}</code>
                </div>
                <div className="font-mono text-slate-600">
                  Endpoints: {selected.data.total_endpoints} (Terminal {selected.data.och_count}, Multiplexer {selected.data.oms_count})
                </div>
              </>
            ) : (
              <>
                <div className="font-mono font-bold text-slate-800">
                  {selected.data.source} &harr; {selected.data.target}
                </div>
                <div className="font-mono text-slate-600">
                  Parallel: {selected.data.label}
                  {selected.data.distance_km > 0 ? ` · ${selected.data.distance_km} km` : ""}
                </div>
                <div className="font-mono text-slate-500">
                  FSUs: {selected.data.available_fsus} / {selected.data.total_fsus}
                </div>
              </>
            )}
          </div>
        )}

        {/* Legend */}
        <div className="absolute bottom-3 left-3 flex flex-wrap items-center gap-4 bg-white/95 border border-slate-200 rounded-lg px-3.5 py-2 text-xs text-slate-600 shadow-xs">
          <div className="flex items-center gap-1.5">
            <span className="w-3.5 h-3.5 rounded-full bg-[#94a3b8] border border-[#475569]" />
            <span>Terminal</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span
              className="w-3.5 h-3.5 rounded-full"
              style={{
                background:
                  "linear-gradient(135deg, #dc4c4c, #e08b36, #d4b738, #3b9d72, #3d7ec2, #7a5ac2)",
              }}
            />
            <span>ROADM / Multiplexer</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-5 h-0.5 bg-[#cf3a3a] rounded" />
            <span>Terminal &harr; Multiplexer</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span
              className="w-5 h-1 rounded"
              style={{
                background:
                  "linear-gradient(90deg, #dc4c4c, #e08b36, #d4b738, #3b9d72, #3d7ec2, #7a5ac2)",
              }}
            />
            <span>Multiplexer &harr; Multiplexer</span>
          </div>
        </div>
      </div>
    </div>
  );
}
