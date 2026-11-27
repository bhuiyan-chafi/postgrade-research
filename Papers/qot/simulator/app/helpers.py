import logging
import itertools
import time
from typing import Dict, List, Optional, Any
import networkx as nx

from . import db
from .enums import slots, link_status
from .qot import quality_of_transmission

logger = logging.getLogger("helpers.py")

TOPOLOGY_GRAPH: Optional[nx.MultiGraph] = None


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
        link_slots = slots  # 384 from enums.py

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
            status=link_status.get("free")
        )

    # cache the networkX graph
    TOPOLOGY_GRAPH = G
    elapsed_ms = (time.perf_counter() - start_time) * 1000
    logger.info(f"Initiated NetworkX Graph: {G} in ({elapsed_ms:.2f} ms)")
    return TOPOLOGY_GRAPH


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

    # compute Cartesian product across all hops (generates individual path U*X*V)
    all_combinations = list(itertools.product(*hops_link_options))
    parallel_paths: List[Dict[str, Any]] = []

    for idx, combo in enumerate(all_combinations, start=1):
        # Calculate bottleneck: minimum available slots on any link along this path
        bottleneck_slots = min(link["slots"] for link in combo)
        total_length = sum(link.get("length", 0.0) for link in combo)

        # Build readable display representation
        seg_strs = [
            f"{link['src_device']}:{link['from_port']} -> {link['dst_device']}:{link['to_port']}"
            for link in combo
        ]
        display_str = " | ".join(seg_strs)
        # printing individual path (from parallel links)
        # logger.info(f"parallel-path[{idx}]: {display_str}")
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
        raise ValueError(f"Bottleneck identifier received no path.")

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
    used_och_uuids = {
        h["uuid"] for h in selected_path["hops"] if h["type"] == "och"
    }
    oms_remaining = {
        h["uuid"]: h["slots"] - m_slots
        for h in selected_path["hops"] if h["type"] == "oms"
    }
    primary_oms_uuids = tuple(
        h["uuid"] for h in selected_path["hops"] if h["type"] == "oms"
    )
    max_length = selected_path["total_length"]
    target_node_path = selected_path["node_path"]

    candidates = [
        p for p in all_parallel_paths
        if p["node_path"] == target_node_path and p["total_length"] <= max_length
    ]

    def is_usable(p: Dict[str, Any]) -> bool:
        for h in p["hops"]:
            if h["type"] == "och" and h["uuid"] in used_och_uuids:
                return False
            if h["type"] == "oms" and oms_remaining.get(h["uuid"], h["slots"]) < m_slots:
                return False
        return True

    def rank_key(p: Dict[str, Any]):
        eff_slots = min(
            oms_remaining.get(h["uuid"], h["slots"]
                              ) if h["type"] == "oms" else h["slots"]
            for h in p["hops"]
        )
        return (p["total_length"], -eff_slots, p["hops_count"], p["path_id"])

    additional: List[Dict[str, Any]] = []
    for _ in range(required_transceivers - 1):
        usable = [p for p in candidates if is_usable(p)]
        same_oms = [
            p for p in usable
            if tuple(h["uuid"] for h in p["hops"] if h["type"] == "oms") == primary_oms_uuids
        ]
        pool = same_oms if same_oms else usable
        if not pool:
            # TODO: fail request when fewer than required_transceivers paths are available
            break

        chosen = min(pool, key=rank_key)
        additional.append(chosen)
        for h in chosen["hops"]:
            if h["type"] == "och":
                used_och_uuids.add(h["uuid"])
            elif h["type"] == "oms":
                oms_remaining[h["uuid"]] = oms_remaining.get(
                    h["uuid"], h["slots"]) - m_slots

    return additional


def compute_path(
    src: str,
    dst: str,
    bit_rate: float = 0,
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
        raise ValueError(f"No path found, aborting....")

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
    if selected_path:
        qot_result = quality_of_transmission(
            selected_path=selected_path,
            bit_rate=bit_rate
        )
        selected_path["qot"] = qot_result
        selected_paths.append(selected_path)

        # check how many paths we need based on selected operational mode
        if qot_result.get("is_feasible"):
            required_transceivers = qot_result["metrics"]["required_transceivers"]
            m_slots = qot_result["spectrum_allocation"]["m_slots"]
            if required_transceivers > 1:
                selected_paths.extend(
                    select_additional_paths(
                        selected_path=selected_path,
                        all_parallel_paths=all_parallel_paths,
                        required_transceivers=required_transceivers,
                        m_slots=m_slots,
                    )
                )

    return {
        "source": src,
        "destination": dst,
        "node_paths": node_paths,
        "total_node_paths": len(node_paths),
        "total_parallel_paths": len(all_parallel_paths),
        "selected_path": selected_path,
        "selected_paths": selected_paths,
        "parallel_paths": all_parallel_paths
    }
