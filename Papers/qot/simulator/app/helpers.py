import logging
import itertools
import uuid
from typing import Dict, List, Optional, Any, Tuple
import networkx as nx

from . import db
from .enums import (
    min_slot_granularity,
    slots,
    link_status,
    multiplexer_types,
)
from .qot import deep_size_bytes, probe_qot_on_node_candidates, quality_of_transmission

logger = logging.getLogger("helpers.py")

TOPOLOGY_GRAPH: Optional[nx.MultiGraph] = None
CACHED_TOPOLOGY_PATHS: List[List[str]] = []
link_hash_map: Dict[Tuple[str, str], int] = {}


def make_link_key(src: str, dst: str) -> Tuple[str, str]:
    """Return canonical undirected endpoint 2-tuple key."""
    return (src, dst) if src <= dst else (dst, src)


def build_link_hash_map(G: Optional[nx.MultiGraph] = None) -> Dict[Tuple[str, str], int]:
    """Build global link_hash_map in place from the topology graph."""
    graph = G if G is not None else TOPOLOGY_GRAPH
    if graph is None:
        raise ValueError("NetworkX graph is not initialized.")

    link_hash_map.clear()
    for _, _, _, data in graph.edges(keys=True, data=True):
        key = make_link_key(
            f"{data['src_device']}:{data['src_port']}",
            f"{data['dst_device']}:{data['dst_port']}",
        )
        link_hash_map[key] = int(data["bitmap"])

    size_bytes = deep_size_bytes(link_hash_map)
    logger.info(
        "Initiated link_hash_map: %d entries (%d bytes)",
        len(link_hash_map),
        size_bytes,
    )
    return link_hash_map


def _line_status(avail_slots: int) -> str:
    if avail_slots == 0:
        return link_status["full"]
    if avail_slots == slots:
        return link_status["free"]
    return link_status["used"]


def create_graph_networkx() -> nx.MultiGraph:
    global TOPOLOGY_GRAPH
    devices = db.get_devices()
    links = db.get_links()
    G = nx.MultiGraph()
    for d in devices:
        G.add_node(
            d["name"],
            uuid=d["uuid"],
            type=d["type"],
            model=d["model"],
            total_endpoints=d["total_endpoints"],
        )

    for l in links:
        src = l["src_device"]
        dst = l["dst_device"]
        src_port = l["src_endpoint"]
        dst_port = l["dst_endpoint"]
        link_bitmap = int(l["bitmap"]) if l.get(
            "bitmap") is not None else (1 << slots) - 1
        link_slots = bin(link_bitmap).count("1")
        status = _line_status(link_slots)
        edge_key = f"{src_port}-{dst_port}"
        l_key = make_link_key(f"{src}:{src_port}", f"{dst}:{dst_port}")
        G.add_edge(
            src,
            dst,
            key=edge_key,
            uuid=l["uuid"],
            name=l["name"],
            type=l["link_type"],
            length=float(l.get("length", 0)),
            src_device=src,
            dst_device=dst,
            src_port=src_port,
            dst_port=dst_port,
            link_key=l_key,
            slots=link_slots,
            bitmap=link_bitmap,
            status=status,
        )

    TOPOLOGY_GRAPH = G
    size_bytes = deep_size_bytes(TOPOLOGY_GRAPH)
    logger.info(
        "Initiated TOPOLOGY_GRAPH: %d nodes, %d edges (%d bytes)",
        G.number_of_nodes(),
        G.number_of_edges(),
        size_bytes,
    )
    return TOPOLOGY_GRAPH


def update_graph_from_db() -> nx.MultiGraph:
    global TOPOLOGY_GRAPH
    if TOPOLOGY_GRAPH is None:
        graph = create_graph_networkx()
        build_link_hash_map(graph)
        return graph

    links_by_uuid = {str(l["uuid"]): l for l in db.get_links()}
    for _, _, _, data in TOPOLOGY_GRAPH.edges(keys=True, data=True):
        link = links_by_uuid.get(str(data["uuid"]))
        if not link:
            continue
        link_bitmap = int(link["bitmap"]) if link.get(
            "bitmap") is not None else (1 << slots) - 1
        link_slots = bin(link_bitmap).count("1")
        data["bitmap"] = link_bitmap
        data["slots"] = link_slots
        data["status"] = _line_status(link_slots)
        l_key = data.get("link_key") or make_link_key(
            f"{data['src_device']}:{data['src_port']}",
            f"{data['dst_device']}:{data['dst_port']}",
        )
        link_hash_map[l_key] = link_bitmap

    return TOPOLOGY_GRAPH


def get_topology_nodes(G: Optional[nx.MultiGraph] = None) -> List[str]:
    graph = G if G is not None else TOPOLOGY_GRAPH
    if graph is None:
        return []
    return sorted(
        node
        for node, data in graph.nodes(data=True)
        if (data.get("type") or "").lower() in multiplexer_types
    )


def get_node_pair_permutations(
    G: Optional[nx.MultiGraph] = None,
) -> List[Tuple[str, str]]:
    graph = G if G is not None else TOPOLOGY_GRAPH
    if graph is None:
        return []

    nodes = get_topology_nodes(graph)
    pairs: List[Tuple[str, str]] = []
    seen: set[Tuple[str, str]] = set()
    for src, dst in itertools.permutations(nodes, 2):
        key = (src, dst) if src <= dst else (dst, src)
        if key in seen:
            continue
        seen.add(key)
        pairs.append((src, dst))
    return pairs


def initialize_topology_paths(
    G: Optional[nx.MultiGraph] = None,
) -> List[List[str]]:
    global CACHED_TOPOLOGY_PATHS
    graph = G if G is not None else TOPOLOGY_GRAPH
    if graph is None:
        CACHED_TOPOLOGY_PATHS = []
        return CACHED_TOPOLOGY_PATHS

    simple_G = nx.Graph(graph)
    hop_min_len: Dict[Tuple[str, str], float] = {}
    for u, v in simple_G.edges():
        min_len = min(float(d.get("length", 0.0))
                      for d in graph[u][v].values())
        hop_min_len[(u, v)] = min_len
        hop_min_len[(v, u)] = min_len

    paths: List[List[str]] = []
    for src, dst in get_node_pair_permutations(graph):
        try:
            shortest_node_path = nx.shortest_path(
                simple_G, source=src, target=dst)
        except nx.NetworkXNoPath:
            continue
        max_hops = (len(shortest_node_path) - 1) + 1
        candidates = list(
            nx.all_simple_paths(simple_G, source=src,
                                target=dst, cutoff=max_hops)
        )
        if not candidates:
            continue
        best_path = min(
            candidates,
            key=lambda p: (
                round(
                    sum(hop_min_len[(p[i], p[i + 1])]
                        for i in range(len(p) - 1)),
                    2,
                ),
                len(p) - 1,
                p,
            ),
        )
        paths.append(best_path)

    CACHED_TOPOLOGY_PATHS = paths
    size_bytes = deep_size_bytes(CACHED_TOPOLOGY_PATHS)
    logger.info(
        "Initiated CACHED_TOPOLOGY_PATHS: %d entries (%d bytes)",
        len(CACHED_TOPOLOGY_PATHS),
        size_bytes,
    )
    return CACHED_TOPOLOGY_PATHS


def get_cached_topology_paths() -> List[List[str]]:
    if not CACHED_TOPOLOGY_PATHS and TOPOLOGY_GRAPH is not None:
        return initialize_topology_paths(TOPOLOGY_GRAPH)
    return CACHED_TOPOLOGY_PATHS


def print_graph() -> None:
    G = TOPOLOGY_GRAPH
    if G is None:
        logger.info("Cached graph is not initialized.")
        return
    logger.info(f"Cached Graph: {G}")
    for _, _, _, data in G.edges(keys=True, data=True):
        bm_str = format(int(data.get("bitmap", 0)), f"0{slots}b")
        logger.info(
            f"  [{data.get('type')}] {data.get('src_device')}:{data.get('src_port')} -> "
            f"{data.get('dst_device')}:{data.get('dst_port')} | "
            f"status={data.get('status')} | slots={data.get('slots')}/{slots} | bitmap={bm_str}"
        )


def expand_node_to_parallel_for_spectrum_check(
    node_path: List[str],
    required_slots: int,
    path_id: int = 1,
) -> Optional[Dict[str, Any]]:
    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError("NetworkX graph is not initialized.")
    if required_slots <= 0 or required_slots > slots or len(node_path) < 2:
        return None

    # Build bitmap matrix B (C columns, R_c rows in column c) and Equation (1) column-wise OR
    matrix_cols: List[List[Dict[str, Any]]] = []
    col_or_bitmaps: List[int] = []

    for i in range(len(node_path) - 1):
        u = node_path[i]
        v = node_path[i + 1]
        if not G.has_edge(u, v):
            raise ValueError(f"Links not found between nodes: {u}->{v}")

        col_rows: List[Dict[str, Any]] = []
        for _, data in G[u][v].items():
            if data.get("src_device") == u:
                from_port = data["src_port"]
                to_port = data["dst_port"]
            else:
                from_port = data["dst_port"]
                to_port = data["src_port"]

            hop_info = {
                "uuid": data["uuid"],
                "name": data["name"],
                "type": data["type"],
                "length": float(data.get("length", 80.0)),
                "src_device": u,
                "dst_device": v,
                "from_port": from_port,
                "to_port": to_port,
                "link_key": data.get("link_key") or make_link_key(
                    f"{u}:{from_port}", f"{v}:{to_port}"
                ),
                "slots": data.get("slots", slots),
                "status": data.get("status", link_status["free"]),
            }
            bm = _get_hop_bitmap(hop_info)
            col_rows.append({
                "hop": hop_info,
                "bitmap": bm,
                "bm_str": format(bm, f"0{slots}b"),
            })

        if not col_rows:
            return None

        col_rows.sort(key=lambda r: r["hop"]["length"])

        # Equation (1): H_c = OR_{r=1..R_c} B_{r,c}
        h_c = col_rows[0]["bitmap"]
        for row in col_rows[1:]:
            h_c |= row["bitmap"]

        matrix_cols.append(col_rows)
        col_or_bitmaps.append(h_c)

    # Equation (2): P = AND_{c=1..C} H_c
    end_to_end_bm = col_or_bitmaps[0]
    for h_c in col_or_bitmaps[1:]:
        end_to_end_bm &= h_c

    p_str = format(end_to_end_bm, f"0{slots}b")
    h_strs = [format(h_c, f"0{slots}b") for h_c in col_or_bitmaps]

    num_cols = len(matrix_cols)
    or_ops = sum(len(col_rows) - 1 for col_rows in matrix_cols)
    and_ops = num_cols - 1
    total_reduce_ops = or_ops + and_ops

    logger.info(
        "Fibers Check in %s (Hops=%d, k=%d)",
        " -> ".join(node_path),
        num_cols,
        required_slots,
    )
    for c_idx, (col_rows, h_c_str) in enumerate(
        zip(matrix_cols, h_strs), start=1
    ):
        # u_c = node_path[c_idx - 1]
        # v_c = node_path[c_idx]
        # logger.info(
        #     "[Eq.1 OR] Col %d/%d (%s -> %s, R_%d=%d):",
        #     c_idx,
        #     num_cols,
        #     u_c,
        #     v_c,
        #     c_idx,
        #     len(col_rows),
        # )
        for r_idx, row in enumerate(col_rows, start=1):
            h = row["hop"]
            # logger.info(
            #     "Row %d = %s:%s -> %s:%s (free=%d/%d)",
            #     r_idx,
            #     h["src_device"],
            #     h["from_port"],
            #     h["dst_device"],
            #     h["to_port"],
            #     row["bitmap"].bit_count(),
            #     slots,
            # )
        # for r_idx, row in enumerate(col_rows, start=1):
        #     tag = f"B[{r_idx},{c_idx}]"
            # logger.info("%-6s : %s", tag, row["bm_str"])
        # final bitmap of Column[i] or H[i]
        # h_tag = f"H[{c_idx}]"
        # logger.info("%-6s : %s", h_tag, h_c_str)

    # h_chain = " & ".join(f"H[{c_idx}]" for c_idx in range(1, num_cols + 1))
    # logger.info(
    #     "[Eq.2-3 AND] P = %s | reduce_ops=%d (%d OR + %d AND), free=%d/%d:",
    #     h_chain,
    #     total_reduce_ops,
    #     or_ops,
    #     and_ops,
    #     end_to_end_bm.bit_count(),
    #     slots,
    # )
    for c_idx, h_c_str in enumerate(h_strs, start=1):
        h_tag = f"H[{c_idx}]"
        # logger.info("  %-6s : %s", h_tag, h_c_str)
    # logger.info("%-6s : %s", "P", p_str)

    if end_to_end_bm == 0:
        logger.info(
            "[BitOps] Candidate[%d]: P is all zeros -> no contiguous %d-slot window possible.",
            path_id,
            required_slots,
        )
        return None

    # Equations (4) & (5): Lazy step-1 sliding-window candidate tuples T + linear column verification
    target = "1" * required_slots
    tuple_starts: List[int] = []
    pos = p_str.find(target, 0)
    while pos != -1:
        tuple_starts.append(pos)
        pos = p_str.find(target, pos + 1)

    if not tuple_starts:
        logger.info(
            "[Eq.4 Tuples] |T|=0 (no %d contiguous free slots in P) -> Candidate[%d] blocked.",
            required_slots,
            path_id,
        )
        return None

    # tuples_full_str = ", ".join(
    #     f"({s}..{s + required_slots - 1})" for s in tuple_starts
    # )
    # logger.info(
    #     "[Eq.4 Tuples] |T|=%d sliding %d-slot window(s) in P:",
    #     len(tuple_starts),
    #     required_slots,
    # )
    # logger.info("  [%s]", tuples_full_str)

    tuples_checked = 0
    slice_checks = 0

    for s in tuple_starts:
        tuples_checked += 1
        end_s = s + required_slots - 1
        selected_hops: List[Dict[str, Any]] = []

        logger.info("Starting slot indices match from (%d..%d):", s, end_s)

        for c_idx, col_rows in enumerate(matrix_cols, start=1):
            matched_hop: Optional[Dict[str, Any]] = None
            for r_idx, row in enumerate(col_rows, start=1):
                slice_checks += 1
                h = row["hop"]
                port_label = f"{h['src_device']}:{h['from_port']}->{h['dst_device']}:{h['to_port']}"
                is_match = row["bm_str"].startswith(target, s)
                b_slice = row["bm_str"][s: s + required_slots]
                op = "==" if is_match else "!="
                verdict = "MATCH" if is_match else "miss"
                # logger.info(
                #     "  Col %d Row %d (%s): B[%d..%d] = %s %s %s -> %s",
                #     c_idx,
                #     r_idx,
                #     port_label,
                #     s,
                #     end_s,
                #     b_slice,
                #     op,
                #     target,
                #     verdict,
                # )
                if is_match:
                    matched_hop = h
                    break

            if matched_hop is None:
                logger.info(
                    "  [Eq.5 Abort] tuple=(%d..%d) failed at Col %d; advancing.",
                    s,
                    end_s,
                    c_idx,
                )
                break
            selected_hops.append(matched_hop)

        if len(selected_hops) == num_cols:
            # logger.info(
            #     "[BitOps Summary] Candidate[%d] matched tuple=(%d..%d) | reduce_ops=%d | tuples_checked=%d/%d | slice_checks=%d",
            #     path_id,
            #     s,
            #     end_s,
            #     total_reduce_ops,
            #     tuples_checked,
            #     len(tuple_starts),
            #     slice_checks,
            # )
            total_length = round(
                sum(h.get("length", 0.0) for h in selected_hops), 2
            )
            bottleneck_slots = min(h["slots"] for h in selected_hops)
            hop_str = ", ".join(
                f"{h['src_device']}:{h['from_port']}->{h['dst_device']}:{h['to_port']}"
                for h in selected_hops
            )
            logger.info(
                "Selected Path[%d]: [%s] | d=%.1f km | hops=%d | starting_index=%d | slots=%d",
                path_id,
                hop_str,
                total_length,
                num_cols,
                s,
                required_slots,
            )
            return {
                "path_id": path_id,
                "node_path": list(node_path),
                "hops_count": num_cols,
                "total_length": total_length,
                "hops": selected_hops,
                "bottleneck_slots": bottleneck_slots,
                "starting_index": s,
            }

    logger.info(
        "Candidate[%d] exhausted all %d tuple(s) with no match (cross-fiber blocks) | reduce_ops=%d | slice_checks=%d",
        path_id,
        len(tuple_starts),
        total_reduce_ops,
        slice_checks,
    )
    return None


def _get_path_hop_edges(
    selected_path: Dict[str, Any],
) -> List[Tuple[str, Dict[str, Any]]]:
    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError("Graph is not initialized...")
    hop_edges: List[Tuple[str, Dict[str, Any]]] = []
    for h in selected_path.get("hops", []):
        link_id = str(h["uuid"])
        edge_data = next(
            (
                d
                for d in G[h["src_device"]][h["dst_device"]].values()
                if str(d["uuid"]) == link_id
            ),
            None,
        )
        if edge_data is None:
            raise ValueError(f"Link '{link_id}' not found in topology graph.")
        hop_edges.append((link_id, edge_data))
    return hop_edges


def _get_hop_bitmap(hop: Dict[str, Any]) -> int:
    link_id = str(hop["uuid"])
    key = hop.get("link_key") or make_link_key(
        f"{hop['src_device']}:{hop['from_port']}",
        f"{hop['dst_device']}:{hop['to_port']}",
    )
    if key in link_hash_map:
        return link_hash_map[key]
    G = TOPOLOGY_GRAPH
    if G is not None:
        for d in G[hop["src_device"]][hop["dst_device"]].values():
            if str(d["uuid"]) == link_id:
                return int(d["bitmap"])
    raise ValueError(f"Link '{link_id}' bitmap not found.")


def _attach_path_qots(
    paths: List[Dict[str, Any]],
    qot_dict: Dict[str, Any],
) -> List[Dict[str, Any]]:
    paths_qot = qot_dict.get("paths_qot") or []
    attached: List[Dict[str, Any]] = []
    for i, p in enumerate(paths):
        p_copy = {**p}
        if i < len(paths_qot):
            p_copy["path_qot"] = paths_qot[i]
        attached.append(p_copy)
    if attached:
        attached[0]["qot"] = qot_dict
    return attached


def _build_sorted_node_candidates(
    G: nx.MultiGraph,
    node_paths: List[List[str]],
) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    for node_path in node_paths:
        hops: List[Dict[str, Any]] = []
        for i in range(len(node_path) - 1):
            u, v = node_path[i], node_path[i + 1]
            min_len = min(
                float(d.get("length", 80.0)) for d in G[u][v].values()
            )
            hops.append({
                "src_device": u,
                "dst_device": v,
                "length": min_len,
            })
        candidates.append({
            "node_path": node_path,
            "hops_count": len(hops),
            "total_length": round(sum(h["length"] for h in hops), 2),
            "hops": hops,
        })
    candidates.sort(
        key=lambda c: (c["total_length"], c["hops_count"], c["node_path"])
    )
    for idx, cand in enumerate(candidates, start=1):
        cand["path_id"] = idx
    return candidates


def path_computation_and_qot(
    src: str,
    dst: str,
    bit_rate: float = 0,
) -> Dict[str, Any]:
    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError("NetworkX graph is not initialized.")

    if src not in G or dst not in G:
        raise ValueError(
            f"Source/Destination node '{src}/{dst}' not found in topology graph.")

    try:
        shortest_node_path = nx.shortest_path(G, source=src, target=dst)
    except nx.NetworkXNoPath:
        return {
            "source": src,
            "destination": dst,
            "node_paths": [],
            "total_node_paths": 0,
            "total_parallel_paths": 0,
            "selected_path": None,
            "selected_paths": [],
            "parallel_paths": [],
            "blocking_reason": "path",
        }

    shortest_hops = len(shortest_node_path) - 1
    max_hops = shortest_hops + 1
    simple_G = nx.Graph(G)
    node_paths = list(nx.all_simple_paths(
        simple_G, source=src, target=dst, cutoff=max_hops))
    node_candidates = _build_sorted_node_candidates(G, node_paths)
    node_paths = [c["node_path"] for c in node_candidates]
    logger.info(
        "%d node paths within %d hops:",
        len(node_candidates),
        max_hops,
    )
    # for cand in node_candidates:
    #     logger.info(
    #         "[%d]: %s | d=%.1f km | hops=%d",
    #         cand["path_id"],
    #         " -> ".join(cand["node_path"]),
    #         cand["total_length"],
    #         cand["hops_count"],
    #     )

    selected_path: Optional[Dict[str, Any]] = None
    matched_candidate: Optional[Dict[str, Any]] = None
    qot_feasible_count = 0

    for cand in probe_qot_on_node_candidates(node_candidates, bit_rate):
        qot_feasible_count += 1
        resolved = expand_node_to_parallel_for_spectrum_check(
            node_path=cand["node_path"],
            required_slots=int(cand["probe_m_slots"]),
            path_id=cand["path_id"],
        )
        if resolved is not None:
            selected_path = resolved
            matched_candidate = cand
            break

    if qot_feasible_count == 0:
        return {
            "source": src,
            "destination": dst,
            "node_paths": node_paths,
            "total_node_paths": len(node_paths),
            "total_parallel_paths": 0,
            "selected_path": None,
            "selected_paths": [],
            "parallel_paths": [],
            "blocking_reason": "path",
        }

    if selected_path is None or matched_candidate is None:
        logger.info(
            "Spectrum block for %s->%s (%gG): none of the %d QoT-feasible node path(s) has contiguous spectrum.",
            src,
            dst,
            bit_rate / 1e9,
            qot_feasible_count,
        )
        return {
            "source": src,
            "destination": dst,
            "node_paths": node_paths,
            "total_node_paths": len(node_paths),
            "total_parallel_paths": 0,
            "selected_path": None,
            "selected_paths": [],
            "parallel_paths": [],
            "blocking_reason": "spectrum",
        }

    selected_paths: List[Dict[str, Any]] = []
    blocking_reason: Optional[str] = None
    qot_result = quality_of_transmission(
        selected_path=selected_path,
        starting_index=int(selected_path["starting_index"]),
        bit_rate=bit_rate,
        mode_format=matched_candidate.get("probe_mode"),
    )
    resolved_primary = qot_result.pop("_resolved_paths", None)
    selected_path["qot"] = qot_result

    if qot_result.get("is_feasible") and resolved_primary:
        selected_paths = _attach_path_qots(resolved_primary, qot_result)
    else:
        selected_paths.append(selected_path)
        blocking_reason = qot_result.get("blocking_reason") or "path"

    return {
        "source": src,
        "destination": dst,
        "node_paths": node_paths,
        "total_node_paths": len(node_paths),
        "total_parallel_paths": 1,
        "selected_path": selected_path,
        "selected_paths": selected_paths,
        "parallel_paths": [selected_path],
        "blocking_reason": blocking_reason,
    }


def spectrum_assignment(selected_paths: List[Dict[str, Any]]) -> Dict[str, Any]:

    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError("Graph is not initialized...")
    if not selected_paths:
        return {"allocated": False, "error": "No paths provided for spectrum assignment."}

    qot_data = selected_paths[0].get("qot", {})
    if not qot_data.get("is_feasible"):
        return {"allocated": False, "error": "QoT is not feasible."}

    spec_alloc = qot_data["spectrum_allocation"]
    m_slots = int(spec_alloc["m_slots"])
    bandwidth_ghz = float(spec_alloc["total_channel_width_ghz"])
    required_gsnr = float(
        qot_data["selected_mode"]["required_gsnr_threshold_db"])
    calculated_gsnr = float(qot_data["metrics"]["final_gsnr_01nm_db"])
    requested_bitrate_gbps = float(qot_data["requested_bit_rate_gbps"])

    staged_bitmaps: Dict[str, int] = {}
    staged_edges: Dict[str, Dict[str, Any]] = {}
    path_records: List[Dict[str, Any]] = []

    for idx, sp in enumerate(selected_paths, start=1):
        hops = sp["hops"]
        parts = [
            *[f"{h['src_device']}:{h['from_port']}" for h in hops],
            f"{hops[-1]['dst_device']}:{hops[-1]['to_port']}",
        ]

        path_qot = sp.get("path_qot") or {}
        raw_start = path_qot.get("starting_index")
        raw_cf = path_qot.get("central_frequency_thz")
        if raw_start is None or raw_cf is None:
            return {
                "allocated": False,
                "error": f"Missing QoT spectrum allocation for path {idx}.",
            }
        starting_index = int(raw_start)
        central_freq_thz = float(raw_cf)

        hop_edges = _get_path_hop_edges(sp)
        slot_mask = ((1 << m_slots) - 1) << (slots -
                                             (starting_index + m_slots))
        for link_id, edge_data in hop_edges:
            prev_bm = staged_bitmaps.get(link_id, int(edge_data["bitmap"]))
            if (prev_bm & slot_mask) != slot_mask:
                return {
                    "allocated": False,
                    "error": f"No {m_slots} contiguous slots available for path {idx}.",
                }
            staged_bitmaps[link_id] = prev_bm & ~slot_mask
            staged_edges[link_id] = edge_data

        # logger.info(
        #     f"Path[{idx}] spectrum: starting_index={starting_index}, slots={m_slots}, "
        #     f"bandwidth={bandwidth_ghz} GHz, central_frequency={central_freq_thz} THz"
        # )

        path_calculated_gsnr = float(
            path_qot.get("final_gsnr_01nm_db", calculated_gsnr)
        )
        path_records.append({
            "source": parts[0],
            "destination": parts[-1],
            "path": parts,
            "hop_count": len(hops),
            "slots": m_slots,
            "fsu_hops": m_slots * len(hops),
            "starting_index": starting_index,
            "bandwidth_ghz": bandwidth_ghz,
            "central_frequency": central_freq_thz,
            "required_gsnr": required_gsnr,
            "calculated_gsnr": path_calculated_gsnr,
        })
    # total calculation for the requested lightpath
    src_node = selected_paths[0]["node_path"][0]
    dst_node = selected_paths[0]["node_path"][-1]
    k = len(selected_paths)
    total_slots = k * m_slots
    total_bandwidth_ghz = round((total_slots * min_slot_granularity) / 1e9, 2)
    hops_count = len(selected_paths[0]["hops"])
    occupied_fsu_hops = m_slots * hops_count
    pluggable_count = int(qot_data["metrics"]["pluggable_count"])
    lightpath_power_w = float(qot_data["metrics"]["lightpath_power_w"])
    channel_name = f"LP-{src_node}-{dst_node}-{int(requested_bitrate_gbps)}G-{uuid.uuid4().hex[:6]}"

    channel_data = {
        "name": channel_name,
        "source": src_node,
        "destination": dst_node,
        "bitrate": requested_bitrate_gbps,
        "slots": total_slots,
        "bandwidth": total_bandwidth_ghz,
        "channel_aggregated": k,
        "status": "active",
    }
    # db update
    channel_uuid = db.commit_lightpath(
        staged_bitmaps, channel_data, path_records)

    for link_id, new_bitmap in staged_bitmaps.items():
        edge_data = staged_edges[link_id]
        avail_slots = bin(new_bitmap).count("1")
        edge_data["bitmap"] = new_bitmap
        edge_data["slots"] = avail_slots
        edge_data["status"] = _line_status(avail_slots)
        l_key = edge_data.get("link_key") or make_link_key(
            f"{edge_data['src_device']}:{edge_data['src_port']}",
            f"{edge_data['dst_device']}:{edge_data['dst_port']}",
        )
        link_hash_map[l_key] = new_bitmap
    logger.info(
        "Allocated %s: paths=%d, slots=%d, fsu_hops=%d, plugs=%d, power_w=%.2f",
        channel_name,
        k,
        total_slots,
        occupied_fsu_hops,
        pluggable_count,
        lightpath_power_w,
    )
    return {
        "allocated": True,
        "channel_uuid": channel_uuid,
        "name": channel_name,
        "total_slots": total_slots,
        "total_bandwidth_ghz": total_bandwidth_ghz,
        "occupied_fsu_hops": occupied_fsu_hops,
        "pluggable_count": pluggable_count,
        "lightpath_power_w": lightpath_power_w,
        "paths": path_records,
    }


def _find_edge_by_endpoint(G: nx.MultiGraph, endpoint_str: str) -> Optional[Dict[str, Any]]:
    if ":" not in endpoint_str:
        return None
    dev, port = endpoint_str.split(":", 1)
    if dev not in G:
        return None
    for nbr_dict in G[dev].values():
        for edge_data in nbr_dict.values():
            if (edge_data["src_device"] == dev and edge_data["src_port"] == port) or (
                edge_data["dst_device"] == dev and edge_data["dst_port"] == port
            ):
                return edge_data
    return None


def teardown_lightpath(channel_uuid: str) -> Dict[str, Any]:
    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError("Graph is not initialized...")

    lp_data = db.get_lightpath_for_teardown(channel_uuid)
    if not lp_data:
        return {"released": False, "not_found": True, "error": "Lightpath not found."}
    if lp_data["status"] != "active":
        return {
            "released": False,
            "error": f"Lightpath '{channel_uuid}' is not active (status={lp_data['status']}).",
        }

    staged_bitmaps: Dict[str, int] = {}
    staged_edges: Dict[str, Dict[str, Any]] = {}

    for rec in lp_data["paths"]:
        m_slots = int(rec["slots"])
        starting_index = int(rec["starting_index"])
        slot_mask = ((1 << m_slots) - 1) << (slots -
                                             (starting_index + m_slots))

        path_links: Dict[str, Dict[str, Any]] = {}
        for ep_str in rec["path"]:
            edge_data = _find_edge_by_endpoint(G, ep_str)
            if edge_data is None:
                raise ValueError(
                    f"Endpoint '{ep_str}' not found in topology graph.")
            path_links[str(edge_data["uuid"])] = edge_data

        for link_id, edge_data in path_links.items():
            prev_bm = staged_bitmaps.get(link_id, int(edge_data["bitmap"]))
            staged_bitmaps[link_id] = prev_bm | slot_mask
            staged_edges[link_id] = edge_data

    db.release_lightpath(channel_uuid, staged_bitmaps)

    for link_id, new_bitmap in staged_bitmaps.items():
        edge_data = staged_edges[link_id]
        avail_slots = bin(new_bitmap).count("1")
        edge_data["bitmap"] = new_bitmap
        edge_data["slots"] = avail_slots
        edge_data["status"] = _line_status(avail_slots)
        l_key = edge_data.get("link_key") or make_link_key(
            f"{edge_data['src_device']}:{edge_data['src_port']}",
            f"{edge_data['dst_device']}:{edge_data['dst_port']}",
        )
        link_hash_map[l_key] = new_bitmap

    return {"released": True, "channel_uuid": channel_uuid}
