import logging
import itertools
import sys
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
    multiplexer_types,
)
from .qot import quality_of_transmission, reset_device_type_cache

logger = logging.getLogger("helpers.py")

TOPOLOGY_GRAPH: Optional[nx.MultiGraph] = None
CACHED_TOPOLOGY_PATHS: List[List[str]] = []
link_hash_map: Dict[Tuple[str, str], int] = {}


def make_link_key(src: str, dst: str) -> Tuple[str, str]:
    """Return canonical undirected endpoint 2-tuple key."""
    return (src, dst) if src <= dst else (dst, src)


def _link_hash_map_bytes(data: Dict[Tuple[str, str], int]) -> int:
    """Compute deep byte size of link_hash_map deduplicated by object id."""
    seen: set[int] = set()
    stack: List[Any] = [data]
    total = 0
    while stack:
        obj = stack.pop()
        oid = id(obj)
        if oid in seen:
            continue
        seen.add(oid)
        total += sys.getsizeof(obj)
        if isinstance(obj, dict):
            for k, v in obj.items():
                stack.append(k)
                stack.append(v)
        elif isinstance(obj, tuple):
            stack.extend(obj)
    return total


def build_link_hash_map(G: Optional[nx.MultiGraph] = None) -> Dict[Tuple[str, str], int]:
    """Build global link_hash_map in place from the topology graph."""
    graph = G if G is not None else TOPOLOGY_GRAPH
    if graph is None:
        raise ValueError("NetworkX graph is not initialized.")

    start_time = time.perf_counter()
    link_hash_map.clear()
    for _, _, _, data in graph.edges(keys=True, data=True):
        key = make_link_key(
            f"{data['src_device']}:{data['src_port']}",
            f"{data['dst_device']}:{data['dst_port']}",
        )
        link_hash_map[key] = int(data["bitmap"])

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    size_bytes = _link_hash_map_bytes(link_hash_map)
    logger.info(
        "Initiated link_hash_map: %d entries in %.3f ms (%d bytes)",
        len(link_hash_map),
        elapsed_ms,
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
    start_time = time.perf_counter()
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
    elapsed_ms = (time.perf_counter() - start_time) * 1000
    logger.info(f"Initiated NetworkX Graph: {G} in ({elapsed_ms:.2f} ms)")
    return TOPOLOGY_GRAPH


def update_graph_from_db() -> nx.MultiGraph:
    global TOPOLOGY_GRAPH
    reset_device_type_cache()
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
        min_len = min(float(d.get("length", 0.0)) for d in graph[u][v].values())
        hop_min_len[(u, v)] = min_len
        hop_min_len[(v, u)] = min_len

    paths: List[List[str]] = []
    for src, dst in get_node_pair_permutations(graph):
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
                "link_key": data.get("link_key") or make_link_key(
                    f"{u}:{from_port}", f"{v}:{to_port}"
                ),
                "slots": data.get("slots", slots),
                "status": data.get("status", link_status["free"]),
            }
            hop_links.append(link_info)

        hops_link_options.append(hop_links)

    if any(not hl for hl in hops_link_options):
        return []

    all_combinations = list(itertools.product(*hops_link_options))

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


def _get_hop_bitmap(
    hop: Dict[str, Any],
    staged_bitmaps: Optional[Dict[str, int]] = None,
) -> int:
    link_id = str(hop["uuid"])
    if staged_bitmaps is not None and link_id in staged_bitmaps:
        return staged_bitmaps[link_id]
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


def intersect_path_bitmaps(
    selected_path: Dict[str, Any],
    staged_bitmaps: Optional[Dict[str, int]] = None,
) -> str:
    """Intersect slot bitmaps across all hops of a resolved path."""
    combined_bitmap = (1 << slots) - 1
    for h in selected_path.get("hops", []):
        combined_bitmap &= _get_hop_bitmap(h, staged_bitmaps=staged_bitmaps)
        if combined_bitmap == 0:
            break
    return format(combined_bitmap, f"0{slots}b")


def resolve_candidate_paths(
    selected_path: Dict[str, Any],
    all_parallel_paths: List[Dict[str, Any]],
    required_transceivers: int,
    m_slots: int,
) -> Dict[str, Any]:
    """Allocate k slot blocks of m_slots across selected_path and parallel fiber paths."""
    ordered_candidates = [
        selected_path,
        *sorted(
            (p for p in all_parallel_paths if p["path_id"] != selected_path["path_id"]),
            key=lambda p: (
                p["total_length"],
                -p["bottleneck_slots"],
                p["hops_count"],
                p["path_id"],
            ),
        ),
    ]

    staged_bitmaps: Dict[str, int] = {}
    allocations: List[Dict[str, Any]] = []
    target_bits = "1" * m_slots

    for idx in range(1, required_transceivers + 1):
        chosen_path: Optional[Dict[str, Any]] = None
        starting_index = -1
        for p in ordered_candidates:
            final_bitmap = intersect_path_bitmaps(p, staged_bitmaps=staged_bitmaps)
            pos = final_bitmap.find(target_bits)
            if pos != -1:
                chosen_path = p
                starting_index = pos
                break

        if chosen_path is None or starting_index == -1:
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
            "path": chosen_path,
            "starting_index": starting_index,
            "starting_frequency_hz": starting_freq_hz,
            "central_frequency_hz": central_freq_hz,
            "starting_frequency_thz": round(starting_freq_hz / 1e12, 4),
            "central_frequency_thz": round(central_freq_hz / 1e12, 4),
        })
        slot_mask = ((1 << m_slots) - 1) << (slots - (starting_index + m_slots))
        for h in chosen_path.get("hops", []):
            link_id = str(h["uuid"])
            prev_bm = _get_hop_bitmap(h, staged_bitmaps=staged_bitmaps)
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
    logger.info(
        f"Total {len(node_paths)} candiate paths found within {max_hops} hops)")

    all_parallel_paths: List[Dict[str, Any]] = []
    for node_path in node_paths:
        expanded = expand_node_path_to_parallel_paths(node_path)
        all_parallel_paths.extend(expanded)

    selected_path = select_least_bottleneck_path(all_parallel_paths)

    selected_paths: List[Dict[str, Any]] = []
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

        if qot_result.get("is_feasible"):
            required_transceivers = qot_result["metrics"]["required_transceivers"]
            m_slots = qot_result["spectrum_allocation"]["m_slots"]
            if isinstance(resolved_primary, list) and len(resolved_primary) == required_transceivers:
                selected_paths = _attach_path_qots(resolved_primary, qot_result)
            else:
                res = resolve_candidate_paths(
                    selected_path=selected_path,
                    all_parallel_paths=all_parallel_paths,
                    required_transceivers=required_transceivers,
                    m_slots=m_slots,
                )
                if res.get("ok"):
                    selected_paths = _attach_path_qots(
                        [a["path"] for a in res["allocations"]], qot_result
                    )
                else:
                    selected_paths.append(selected_path)
                    blocking_reason = res.get("blocking_reason") or "spectrum"
                    qot_result["is_feasible"] = False
                    qot_result["error"] = res.get("error")
        else:
            selected_paths.append(selected_path)
            blocking_reason = qot_result.get("blocking_reason") or "path"

        _strip_internal_qot_keys(qot_result)
        if selected_paths:
            _strip_internal_qot_keys(selected_paths[0].get("qot"))
    else:
        blocking_reason = "spectrum" if node_paths else "path"

    return {
        "source": src,
        "destination": dst,
        "node_paths": node_paths,
        "total_node_paths": len(node_paths),
        "total_parallel_paths": len(all_parallel_paths),
        "selected_path": selected_path,
        "selected_paths": selected_paths,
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
        edge_data["status"] = _line_status(avail_slots)
        l_key = edge_data.get("link_key") or make_link_key(
            f"{edge_data['src_device']}:{edge_data['src_port']}",
            f"{edge_data['dst_device']}:{edge_data['dst_port']}",
        )
        link_hash_map[l_key] = new_bitmap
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
        edge_data["status"] = _line_status(avail_slots)
        l_key = edge_data.get("link_key") or make_link_key(
            f"{edge_data['src_device']}:{edge_data['src_port']}",
            f"{edge_data['dst_device']}:{edge_data['dst_port']}",
        )
        link_hash_map[l_key] = new_bitmap

    return {"released": True, "channel_uuid": channel_uuid}
