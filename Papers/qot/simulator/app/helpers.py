import logging
import itertools
import time
import uuid
from typing import Dict, List, Optional, Any, Tuple
import networkx as nx

from . import db
from .enums import (
    f_min,
    min_slot_granularity,
    slots,
    link_status,
    input_port_types,
    load_in_percentage,
    terminal_types,
)
from .qot import quality_of_transmission, reset_device_type_cache
from telemetry.helpers import get_path_load

logger = logging.getLogger("helpers.py")

TOPOLOGY_GRAPH: Optional[nx.MultiGraph] = None
CACHED_TOPOLOGY_PATHS: List[List[str]] = []


def create_graph_networkx() -> nx.MultiGraph:
    global TOPOLOGY_GRAPH
    devices = db.get_devices()
    links = db.get_links()
    start_time = time.perf_counter()
    G = nx.MultiGraph()
    # Add devices as nodes
    for d in devices:
        G.add_node(
            d["name"],
            uuid=d["uuid"],
            type=d["type"],
            model=d["model"],
            total_endpoints=d["total_endpoints"],
            och_count=d.get("och_count", 0),
            oms_count=d.get("oms_count", 0)
        )

    # Add edges as links
    for l in links:
        src = l["src_device"]
        dst = l["dst_device"]
        src_port = l["src_endpoint"]
        dst_port = l["dst_endpoint"]
        link_bitmap = int(l["bitmap"]) if l.get(
            "bitmap") is not None else (1 << slots) - 1
        link_slots = bin(link_bitmap).count("1")
        if (l["link_type"] or "").lower() in input_port_types:
            status = link_status["full"] if link_slots < slots else link_status["free"]
        else:
            status = (
                link_status["full"] if link_slots == 0
                else (link_status["free"] if link_slots == slots else link_status["used"])
            )

        edge_key = f"{src_port}-{dst_port}"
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
            slots=link_slots,
            bitmap=link_bitmap,
            status=status
        )

    # cache the networkX graph
    TOPOLOGY_GRAPH = G
    elapsed_ms = (time.perf_counter() - start_time) * 1000
    logger.info(f"Initiated NetworkX Graph: {G} in ({elapsed_ms:.2f} ms)")
    return TOPOLOGY_GRAPH

# this method is called mostly from the simulation phase to update the graph based on specified percentage of network load


def update_graph_from_db() -> nx.MultiGraph:
    global TOPOLOGY_GRAPH
    reset_device_type_cache()
    if TOPOLOGY_GRAPH is None:
        return create_graph_networkx()

    links_by_uuid = {str(l["uuid"]): l for l in db.get_links()}
    for _, _, _, data in TOPOLOGY_GRAPH.edges(keys=True, data=True):
        link = links_by_uuid.get(str(data["uuid"]))
        if not link:
            continue
        link_bitmap = int(link["bitmap"]) if link.get(
            "bitmap") is not None else (1 << slots) - 1
        link_slots = bin(link_bitmap).count("1")
        if (link["link_type"] or "").lower() in input_port_types:
            status = link_status["full"] if link_slots < slots else link_status["free"]
        else:
            status = (
                link_status["full"] if link_slots == 0
                else (link_status["free"] if link_slots == slots else link_status["used"])
            )
        data["bitmap"] = link_bitmap
        data["slots"] = link_slots
        data["status"] = status

    return TOPOLOGY_GRAPH


def get_terminal_nodes(G: Optional[nx.MultiGraph] = None) -> List[str]:
    graph = G if G is not None else TOPOLOGY_GRAPH
    if graph is None:
        return []
    return sorted(
        node
        for node, data in graph.nodes(data=True)
        if (data.get("type") or "").lower() in terminal_types
    )


def get_terminal_pair_permutations(
    G: Optional[nx.MultiGraph] = None,
) -> List[Tuple[str, str]]:
    graph = G if G is not None else TOPOLOGY_GRAPH
    if graph is None:
        return []

    terminal_nodes = get_terminal_nodes(graph)
    pairs: List[Tuple[str, str]] = []
    seen: set[Tuple[str, str]] = set()
    for src, dst in itertools.permutations(terminal_nodes, 2):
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
        min_len = min(float(d.get("length", 0.0)) for d in graph[u][v].values())
        hop_min_len[(u, v)] = min_len
        hop_min_len[(v, u)] = min_len

    paths: List[List[str]] = []
    for src, dst in get_terminal_pair_permutations(graph):
        try:
            shortest_node_path = nx.shortest_path(simple_G, source=src, target=dst)
        except nx.NetworkXNoPath:
            continue
        max_hops = (len(shortest_node_path) - 1) + 1
        candidates = list(
            nx.all_simple_paths(simple_G, source=src, target=dst, cutoff=max_hops)
        )
        if not candidates:
            continue
        best_path = min(
            candidates,
            key=lambda p: (
                round(
                    sum(hop_min_len[(p[i], p[i + 1])] for i in range(len(p) - 1)),
                    2,
                ),
                len(p) - 1,
                p,
            ),
        )
        paths.append(best_path)

    CACHED_TOPOLOGY_PATHS = paths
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


def expand_node_path_to_parallel_paths(node_path: List[str]) -> List[Dict[str, Any]]:

    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError(f"NetworkX graph is not initialized.")
    # Collect parallel link options for each hop
    hops_link_options: List[List[Dict[str, Any]]] = []

    for i in range(len(node_path) - 1):
        u = node_path[i]
        v = node_path[i + 1]

        if not G.has_edge(u, v):
            raise ValueError(f"Links not found between nodes: {u}->{v}")

        parallel_edges = G[u][v]
        hop_links: List[Dict[str, Any]] = []

        for edge_key, data in parallel_edges.items():
            if data.get("status") == link_status["full"]:
                continue
            # align port directionality with traversal direction (u -> v)
            if data.get("src_device") == u:
                from_port = data["src_port"]
                to_port = data["dst_port"]
            else:
                from_port = data["dst_port"]
                to_port = data["src_port"]

            link_info = {
                "uuid": data["uuid"],
                "name": data["name"],
                "type": data["type"],
                "length": float(data.get("length", 80.0)),
                "src_device": u,
                "dst_device": v,
                "from_port": from_port,
                "to_port": to_port,
                "slots": data.get("slots", slots),
                "status": data.get("status", link_status["free"])
            }
            hop_links.append(link_info)

        hops_link_options.append(hop_links)

    if any(not hl for hl in hops_link_options):
        return []

    if len(hops_link_options) >= 2:
        end_pairs = list(zip(hops_link_options[0], hops_link_options[-1]))[:8]
        mid_combos = list(itertools.product(*hops_link_options[1:-1]))
        all_combinations = [
            (s_link, *mid, d_link)
            for s_link, d_link in end_pairs
            for mid in mid_combos
        ]
    else:
        all_combinations = [(l,) for l in hops_link_options[0]]

    parallel_paths: List[Dict[str, Any]] = []

    for idx, combo in enumerate(all_combinations, start=1):
        bottleneck_slots = min(link["slots"] for link in combo)
        total_length = sum(link.get("length", 0.0) for link in combo)
        parallel_paths.append({
            "path_id": idx,
            "node_path": node_path,
            "hops_count": len(combo),
            "total_length": round(total_length, 2),
            "hops": list(combo),
            "bottleneck_slots": bottleneck_slots,
        })

    return parallel_paths


def select_least_bottleneck_path(parallel_paths: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not parallel_paths:
        return None

    # selection logic: minimum distance, then maximum available slots, then minimum hops
    final_path = min(
        parallel_paths,
        key=lambda p: (p["total_length"], -p["bottleneck_slots"],
                       p["hops_count"], p["path_id"])
    )

    logger.info(
        f"Selected Path[{final_path['path_id']}]: {' -> '.join(final_path['node_path'])}, distance: {final_path['total_length']}km, hops: {final_path['hops_count']}, slots:{final_path['bottleneck_slots']}")
    return final_path


def select_additional_paths(
    selected_path: Dict[str, Any],
    all_parallel_paths: List[Dict[str, Any]],
    required_transceivers: int,
    m_slots: int,
) -> List[Dict[str, Any]]:
    def mid_key(p: Dict[str, Any]):
        return tuple(h["uuid"] for h in p["hops"][1:-1])
    # add-drop links
    used_ends = {
        selected_path["hops"][0]["uuid"],
        selected_path["hops"][-1]["uuid"],
    }
    # preferring the existing intermediate links
    primary_mid = mid_key(selected_path)
    mid_usage = {primary_mid: 1}

    candidates = [
        p for p in all_parallel_paths
        if p["node_path"] == selected_path["node_path"]
        and p["total_length"] <= selected_path["total_length"]
    ]

    additional: List[Dict[str, Any]] = []
    for _ in range(required_transceivers - 1):
        usable = [
            p for p in candidates
            if p["hops"][0]["uuid"] not in used_ends
            and p["hops"][-1]["uuid"] not in used_ends
            and p["bottleneck_slots"] >= (mid_usage.get(mid_key(p), 0) + 1) * m_slots
        ]
        same_mid = [p for p in usable if mid_key(p) == primary_mid]
        pool = same_mid if same_mid else usable
        if not pool:
            break

        chosen = min(
            pool,
            key=lambda p: (
                p["total_length"],
                -(p["bottleneck_slots"] - mid_usage.get(mid_key(p), 0) * m_slots),
                p["hops_count"],
                p["path_id"],
            ),
        )
        additional.append(chosen)
        used_ends.update((chosen["hops"][0]["uuid"],
                         chosen["hops"][-1]["uuid"]))
        chosen_mid = mid_key(chosen)
        mid_usage[chosen_mid] = mid_usage.get(chosen_mid, 0) + 1

    return additional


def _has_free_endpoint_hops(G: nx.MultiGraph, node_path: List[str]) -> bool:
    for i in range(len(node_path) - 1):
        edges = G[node_path[i]][node_path[i + 1]].values()
        is_client_hop = any(
            (d.get("type") or "").lower() in input_port_types for d in edges
        )
        if is_client_hop and not any(
            d.get("status") != link_status["full"] for d in edges
        ):
            return False
    return True


def _get_path_hop_edges(
    selected_path: Dict[str, Any],
) -> List[Tuple[str, Dict[str, Any]]]:
    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError("Graph is not initialized...")
    hop_edges: List[Tuple[str, Dict[str, Any]]] = []
    for h in selected_path.get("hops", []):
        link_id = h["uuid"]
        edge_data = next(
            (
                d
                for d in G[h["src_device"]][h["dst_device"]].values()
                if d["uuid"] == link_id
            ),
            None,
        )
        if edge_data is None:
            raise ValueError(f"Link '{link_id}' not found in topology graph.")
        hop_edges.append((link_id, edge_data))
    return hop_edges


def intersect_path_bitmaps(
    selected_path: Dict[str, Any],
    staged_bitmaps: Optional[Dict[str, int]] = None,
) -> str:
    """Intersect slot bitmaps across all hops of a resolved path."""
    combined_bitmap = (1 << slots) - 1
    for link_id, edge_data in _get_path_hop_edges(selected_path):
        link_bitmap = (
            staged_bitmaps.get(link_id, int(edge_data["bitmap"]))
            if staged_bitmaps is not None
            else int(edge_data["bitmap"])
        )
        combined_bitmap &= link_bitmap
    return format(combined_bitmap, f"0{slots}b")


def resolve_candidate_paths(
    selected_path: Dict[str, Any],
    all_parallel_paths: List[Dict[str, Any]],
    required_transceivers: int,
    m_slots: int,
) -> Dict[str, Any]:
    """Select k parallel paths and reserve sequential slot blocks across staged bitmaps."""
    cand_paths: List[Dict[str, Any]] = [selected_path]
    if required_transceivers > 1:
        additional = select_additional_paths(
            selected_path=selected_path,
            all_parallel_paths=all_parallel_paths,
            required_transceivers=required_transceivers,
            m_slots=m_slots,
        )
        if len(additional) < required_transceivers - 1:
            trx_only = select_additional_paths(
                selected_path=selected_path,
                all_parallel_paths=all_parallel_paths,
                required_transceivers=required_transceivers,
                m_slots=0,
            )
            reason = (
                "path"
                if len(trx_only) < required_transceivers - 1
                else "spectrum"
            )
            return {
                "ok": False,
                "blocking_reason": reason,
                "error": (
                    f"Insufficient parallel paths: required {required_transceivers}, "
                    f"available {1 + len(additional)}."
                ),
                "allocations": [],
            }
        cand_paths.extend(additional)

    staged_bitmaps: Dict[str, int] = {}
    allocations: List[Dict[str, Any]] = []
    for idx, p in enumerate(cand_paths, start=1):
        hop_edges = _get_path_hop_edges(p)
        final_bitmap = intersect_path_bitmaps(p, staged_bitmaps=staged_bitmaps)
        starting_index = final_bitmap.find("1" * m_slots)
        if starting_index == -1:
            return {
                "ok": False,
                "blocking_reason": "spectrum",
                "error": f"No {m_slots} contiguous slots available for path {idx}.",
                "allocations": [],
            }
        starting_freq_hz = f_min + starting_index * min_slot_granularity
        central_freq_hz = (
            f_min + (starting_index + m_slots / 2.0) * min_slot_granularity
        )
        allocations.append({
            "path_index": idx,
            "path": p,
            "starting_index": starting_index,
            "starting_frequency_hz": starting_freq_hz,
            "central_frequency_hz": central_freq_hz,
            "starting_frequency_thz": round(starting_freq_hz / 1e12, 4),
            "central_frequency_thz": round(central_freq_hz / 1e12, 4),
        })
        slot_mask = ((1 << m_slots) - 1) << (slots - (starting_index + m_slots))
        for link_id, edge_data in hop_edges:
            prev_bm = staged_bitmaps.get(link_id, int(edge_data["bitmap"]))
            staged_bitmaps[link_id] = prev_bm & ~slot_mask

    return {
        "ok": True,
        "blocking_reason": None,
        "error": None,
        "allocations": allocations,
    }


def _strip_internal_qot_keys(qot_dict: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(qot_dict, dict):
        return qot_dict
    qot_dict.pop("_resolved_paths", None)
    for alt in qot_dict.get("evaluated_modes", []) or []:
        if isinstance(alt, dict):
            alt.pop("_resolved_paths", None)
    return qot_dict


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


def compute_path(
    src: str,
    dst: str,
    bit_rate: float = 0,
    test_case: str = "economic",
) -> Dict[str, Any]:
    G = TOPOLOGY_GRAPH
    if G is None:
        raise ValueError(f"NetworkX graph is not initialized.")

    # Validate endpoints exist in graph
    if src not in G or dst not in G:
        raise ValueError(
            f"Source/Destination node '{src}/{dst}' not found in topology graph.")
    # compute shortest path candidates within allowed hops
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
            "fallback_paths": [],
            "parallel_paths": [],
            "blocking_reason": "path",
        }

    shortest_hops = len(shortest_node_path) - 1
    max_hops = shortest_hops + 1
    simple_G = nx.Graph(G)
    node_paths = list(nx.all_simple_paths(
        simple_G, source=src, target=dst, cutoff=max_hops))
    logger.info(
        f"Total {len(node_paths)} candiate paths found within {max_hops} hops)")

    # printing the candidate paths
    # for index, path in enumerate(node_paths, start=1):
    #     logger.info("Node Path [%02d]: %s (hops: %d)",
    #                 index, " -> ".join(path), len(path) - 1)

    # expand each candidate path to its parallel links
    all_parallel_paths: List[Dict[str, Any]] = []

    for node_path in node_paths:
        expanded = expand_node_path_to_parallel_paths(node_path)
        all_parallel_paths.extend(expanded)

    # select the least bottleneck path within minimum hop
    "we are selecting a path based on minimum distance and then highest number of available slots"
    selected_path = select_least_bottleneck_path(all_parallel_paths)

    # evaluate QoT with GNPy
    selected_paths: List[Dict[str, Any]] = []
    fallback_paths: List[Dict[str, Any]] = []
    blocking_reason: Optional[str] = None
    if selected_path:
        final_bitmap = intersect_path_bitmaps(selected_path)
        qot_result = quality_of_transmission(
            selected_path=selected_path,
            bit_rate=bit_rate,
            final_bitmap=final_bitmap,
            path_resolver=lambda k, m: resolve_candidate_paths(
                selected_path=selected_path,
                all_parallel_paths=all_parallel_paths,
                required_transceivers=k,
                m_slots=m,
            ),
        )
        resolved_primary = qot_result.pop("_resolved_paths", None)
        selected_path["qot"] = qot_result

        # check how many paths we need based on selected operational mode
        if qot_result.get("is_feasible"):
            required_transceivers = qot_result["metrics"]["required_transceivers"]
            m_slots = qot_result["spectrum_allocation"]["m_slots"]
            primary_feasible = True
            if isinstance(resolved_primary, list) and len(resolved_primary) == required_transceivers:
                selected_paths = _attach_path_qots(resolved_primary, qot_result)
            else:
                selected_paths.append(selected_path)
                if required_transceivers > 1:
                    additional = select_additional_paths(
                        selected_path=selected_path,
                        all_parallel_paths=all_parallel_paths,
                        required_transceivers=required_transceivers,
                        m_slots=m_slots,
                    )
                    if len(additional) < required_transceivers - 1:
                        primary_feasible = False
                    else:
                        selected_paths.extend(additional)

            if test_case == "resourceful":
                path_load = get_path_load(selected_path)
                if path_load["load_pct"] >= load_in_percentage["high"]:
                    req_hz = int(round(bit_rate))
                    primary_hz = int(round(float(qot_result["selected_mode"].get(
                        "achieved_bit_rate_hz",
                        float(qot_result["selected_mode"]["achieved_bit_rate_gbps"]) * 1e9,
                    ))))
                    primary_total_slots = required_transceivers * m_slots

                    alt_candidates = []
                    for alt in qot_result.get("evaluated_modes", []):
                        if not alt.get("is_feasible"):
                            continue
                        alt_hz = int(round(float(alt["selected_mode"].get(
                            "achieved_bit_rate_hz",
                            float(alt["selected_mode"]["achieved_bit_rate_gbps"]) * 1e9,
                        ))))
                        if alt_hz <= 0 or alt_hz >= primary_hz or req_hz % alt_hz != 0:
                            continue
                        k = req_hz // alt_hz
                        alt_m_slots = int(alt["spectrum_allocation"]["m_slots"])
                        if k * alt_m_slots < primary_total_slots:
                            alt_candidates.append((k * alt_m_slots, k, alt_m_slots, alt))

                    alt_candidates.sort(key=lambda item: (item[0], item[1]))
                    for _, k, alt_m_slots, alt in alt_candidates:
                        alt_resolved = alt.get("_resolved_paths")
                        if isinstance(alt_resolved, list) and len(alt_resolved) == k:
                            alt_chosen_paths = alt_resolved
                        else:
                            if selected_path["bottleneck_slots"] < alt_m_slots:
                                continue
                            alt_additional = select_additional_paths(
                                selected_path=selected_path,
                                all_parallel_paths=all_parallel_paths,
                                required_transceivers=k,
                                m_slots=alt_m_slots,
                            )
                            if len(alt_additional) != k - 1:
                                continue
                            alt_chosen_paths = [selected_path, *alt_additional]

                        if primary_feasible:
                            fallback_paths = [
                                {**selected_paths[0], "qot": qot_result},
                                *selected_paths[1:],
                            ]
                        alt_qot = {
                            **alt,
                            "metrics": {**alt["metrics"], "required_transceivers": k},
                            "evaluated_modes": qot_result.get("evaluated_modes", []),
                        }
                        _strip_internal_qot_keys(alt_qot)
                        selected_path["qot"] = alt_qot
                        selected_paths = _attach_path_qots(alt_chosen_paths, alt_qot)
                        primary_feasible = True
                        break

            if not primary_feasible:
                trx_only_additional = select_additional_paths(
                    selected_path=selected_path,
                    all_parallel_paths=all_parallel_paths,
                    required_transceivers=required_transceivers,
                    m_slots=0,
                )
                blocking_reason = (
                    "path"
                    if len(trx_only_additional) < required_transceivers - 1
                    else "spectrum"
                )
                qot_result["is_feasible"] = False
                qot_result["error"] = (
                    f"Insufficient parallel paths: required {required_transceivers}, "
                    f"available {len(selected_paths)}."
                )
        else:
            selected_paths.append(selected_path)
            blocking_reason = qot_result.get("blocking_reason") or "path"

        _strip_internal_qot_keys(qot_result)
        if selected_paths:
            _strip_internal_qot_keys(selected_paths[0].get("qot"))
        if fallback_paths:
            _strip_internal_qot_keys(fallback_paths[0].get("qot"))
    else:
        blocking_reason = (
            "spectrum"
            if node_paths and any(_has_free_endpoint_hops(G, np) for np in node_paths)
            else "path"
        )

    return {
        "source": src,
        "destination": dst,
        "node_paths": node_paths,
        "total_node_paths": len(node_paths),
        "total_parallel_paths": len(all_parallel_paths),
        "selected_path": selected_path,
        "selected_paths": selected_paths,
        "fallback_paths": fallback_paths,
        "parallel_paths": all_parallel_paths,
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

    m_slots = int(qot_data["spectrum_allocation"]["m_slots"])
    required_gsnr = float(
        qot_data["selected_mode"]["required_gsnr_threshold_db"])
    calculated_gsnr = float(qot_data["metrics"]["final_gsnr_01nm_db"])
    requested_bitrate_gbps = float(qot_data["requested_bit_rate_gbps"])

    staged_bitmaps: Dict[str, int] = {}
    staged_edges: Dict[str, Dict[str, Any]] = {}
    path_records: List[Dict[str, Any]] = []

    for idx, sp in enumerate(selected_paths, start=1):
        hops = sp["hops"]
        if len(hops) >= 3:
            parts = [
                f"{hops[0]['src_device']}:{hops[0]['from_port']}",
                *[f"{h['src_device']}:{h['from_port']}" for h in hops[1:-1]],
                f"{hops[-2]['dst_device']}:{hops[-2]['to_port']}",
                f"{hops[-1]['dst_device']}:{hops[-1]['to_port']}",
            ]
        else:
            parts = [
                *[f"{h['src_device']}:{h['from_port']}" for h in hops],
                f"{hops[-1]['dst_device']}:{hops[-1]['to_port']}",
            ]

        # bitmap generation and intersection for this path-links
        hop_edges = _get_path_hop_edges(sp)
        final_bitmap = intersect_path_bitmaps(sp, staged_bitmaps=staged_bitmaps)
        # logger.info(f"Path[{idx}] final bitmap: {final_bitmap}")
        # the first available bit in the final_bitmap
        starting_index = final_bitmap.find("1" * m_slots)
        if starting_index == -1:
            return {
                "allocated": False,
                "error": f"No {m_slots} contiguous slots available for path {idx}.",
            }

        bandwidth_hz = m_slots * min_slot_granularity
        central_freq_hz = f_min + \
            (starting_index + m_slots / 2.0) * min_slot_granularity
        bandwidth_ghz = round(bandwidth_hz / 1e9, 2)
        central_freq_thz = round(central_freq_hz / 1e12, 4)
        logger.info(
            f"Path[{idx}] spectrum: starting_index={starting_index}, slots={m_slots}, "
            f"bandwidth={bandwidth_ghz} GHz, central_frequency={central_freq_thz} THz"
        )

        slot_mask = ((1 << m_slots) - 1) << (slots -
                                             (starting_index + m_slots))
        for link_id, edge_data in hop_edges:
            prev_bm = staged_bitmaps.get(link_id, int(edge_data["bitmap"]))
            staged_bitmaps[link_id] = prev_bm & ~slot_mask
            staged_edges[link_id] = edge_data

        path_qot = sp.get("path_qot") or {}
        path_calculated_gsnr = float(
            path_qot.get("final_gsnr_01nm_db", calculated_gsnr)
        )
        path_records.append({
            "source": parts[0],
            "destination": parts[-1],
            "path": parts,
            "slots": m_slots,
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
        if (edge_data["type"] or "").lower() in input_port_types:
            edge_data["status"] = link_status["full"]
        else:
            edge_data["status"] = (
                link_status["full"] if avail_slots == 0
                else (link_status["free"] if avail_slots == slots else link_status["used"])
            )
    # printing the graph to verify the cache update
    # print_graph()
    return {
        "allocated": True,
        "channel_uuid": channel_uuid,
        "name": channel_name,
        "total_slots": total_slots,
        "total_bandwidth_ghz": total_bandwidth_ghz,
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
        if (edge_data["type"] or "").lower() in input_port_types:
            edge_data["status"] = link_status["full"] if avail_slots < slots else link_status["free"]
        else:
            edge_data["status"] = (
                link_status["full"] if avail_slots == 0
                else (link_status["free"] if avail_slots == slots else link_status["used"])
            )

    return {"released": True, "channel_uuid": channel_uuid}
