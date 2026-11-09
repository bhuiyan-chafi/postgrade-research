"""
Helper module for Optical Network Simulator.
Constructs and maintains the in-memory NetworkX topology graph (acting as the single
cache of the whole topology) and provides path computation, parallel link expansion,
and path selection functions.
"""

import logging
import itertools
from typing import Dict, List, Optional, Tuple, Any
import networkx as nx

from . import db
from .enums import slots
from .qot import quality_of_transmission

logger = logging.getLogger("SimulatorHelpers")

# Single in-memory source of truth and cache for the topology and dynamic link state
TOPOLOGY_GRAPH: Optional[nx.MultiGraph] = None


def create_graph_networkx() -> nx.MultiGraph:
    """Build the NetworkX MultiGraph from the database, acting as the single topology cache.

    Nodes represent devices. Edges represent optical links (including parallel links
    between ROADMs via MultiGraph). Link attributes include port endpoints and available slots.

    Returns:
        nx.MultiGraph: The constructed in-memory NetworkX graph.
    """
    global TOPOLOGY_GRAPH

    logger.info("Initializing NetworkX topology graph (cache) from database...")

    # Fetch topology data from PostgreSQL
    devices = db.get_devices()
    links = db.get_links()

    # Initialize NetworkX MultiGraph to accommodate parallel links between nodes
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

    # Add edges with full physical link metadata and slot capacity (slots = 384)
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
            length=float(l.get("length", 80.0)),
            src_device=src,
            dst_device=dst,
            src_port=src_port,
            dst_port=dst_port,
            slots=link_slots
        )

    # Persist in-memory as the single cache
    TOPOLOGY_GRAPH = G

    logger.info("=" * 75)
    logger.info("                 NETWORKX GRAPH CACHE INITIALIZED")
    logger.info("=" * 75)
    logger.info("Nodes (%d): %s", G.number_of_nodes(), list(G.nodes()))
    logger.info("Edges / Links Total: %d (slots = %d per link)",
                G.number_of_edges(), slots)
    logger.info("=" * 75)

    return G


def get_topology_graph() -> Optional[nx.MultiGraph]:
    """Return the cached in-memory NetworkX MultiGraph."""
    return TOPOLOGY_GRAPH


def get_graph_cache() -> List[Tuple[str, str, str, str, int]]:
    """Derive the list of tuples (src, dst, src_port, dst_port, slots) dynamically from the graph."""
    G = TOPOLOGY_GRAPH
    if G is None:
        G = create_graph_networkx()

    cache: List[Tuple[str, str, str, str, int]] = []
    for u, v, data in G.edges(data=True):
        cache.append(
            (u, v, data["src_port"], data["dst_port"], data.get("slots", slots)))
    return cache


def expand_node_path_to_parallel_paths(node_path: List[str]) -> List[Dict[str, Any]]:
    """Expand a node path into all physical parallel paths using the in-memory graph.

    For each hop (u, v) along the node path, looks up all parallel links in G[u][v],
    computes the Cartesian product, and calculates the path bottleneck (min slots).

    Args:
        node_path (List[str]): Sequence of node names (e.g. ['pop-london', 'london', 'paris', 'pop-paris']).

    Returns:
        List[Dict[str, Any]]: List of expanded physical path dictionaries with hops,
            link details, and bottleneck slot capacity.
    """
    global TOPOLOGY_GRAPH
    if TOPOLOGY_GRAPH is None:
        TOPOLOGY_GRAPH = create_graph_networkx()

    G = TOPOLOGY_GRAPH

    # Collect parallel link options for each hop
    hops_link_options: List[List[Dict[str, Any]]] = []

    for i in range(len(node_path) - 1):
        u = node_path[i]
        v = node_path[i + 1]

        if not G.has_edge(u, v):
            logger.error("No link exists between hop nodes %s and %s", u, v)
            return []

        parallel_edges = G[u][v]
        hop_links: List[Dict[str, Any]] = []

        for edge_key, data in parallel_edges.items():
            # Align port directionality with traversal direction (u -> v)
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
                "slots": data.get("slots", slots)
            }
            hop_links.append(link_info)

        hops_link_options.append(hop_links)

    # Compute Cartesian product across all hops
    all_combinations = list(itertools.product(*hops_link_options))
    expanded_paths: List[Dict[str, Any]] = []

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

        expanded_paths.append({
            "path_id": idx,
            "node_path": node_path,
            "hops_count": len(combo),
            "total_length": round(total_length, 2),
            "hops": list(combo),
            "bottleneck_slots": bottleneck_slots,
            "display": display_str
        })

    return expanded_paths


def select_least_bottleneck_path(expanded_paths: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Select the optimal path with least bottleneck from the collection of expanded paths.

    Selection constraints:
    1. Maximum available bottleneck slots (least bottlenecked / most free spectrum).
    2. In case of a tie on slots, choose the path with fewer hops.
    3. If they tie on both slots and hops, choose the first one encountered (First-Fit).

    Args:
        expanded_paths (List[Dict[str, Any]]): List of expanded physical path dictionaries.

    Returns:
        Optional[Dict[str, Any]]: The selected winning path dictionary, or None if list is empty.
    """
    if not expanded_paths:
        return None

    # Sorting key for selection:
    # 1. -bottleneck_slots: smaller is better, so largest bottleneck_slots comes first.
    # 2. hops_count: smaller is better, so fewer hops come first.
    # 3. path_id: smaller is better, so first one encountered comes first.
    selected = min(
        expanded_paths,
        key=lambda p: (-p["bottleneck_slots"], p["hops_count"], p["path_id"])
    )

    logger.info("=" * 75)
    logger.info("                SELECTED PATH (LEAST BOTTLENECK)")
    logger.info("=" * 75)
    logger.info("Selected Path ID: %d", selected["path_id"])
    logger.info("Node Sequence: %s", " -> ".join(selected["node_path"]))
    logger.info("Hops Count: %d", selected["hops_count"])
    logger.info("Total Length: %.2f km", selected.get("total_length", 0.0))
    logger.info("Available Bottleneck Slots: %d", selected["bottleneck_slots"])
    logger.info("Path Display: %s", selected["display"])
    logger.info("-" * 75)
    logger.info("Constituent Links:")
    for h_idx, hop in enumerate(selected["hops"], start=1):
        logger.info(
            "  Hop [%d]: %s:%s -> %s:%s (type: %s, length: %.2f km, slots: %d)",
            h_idx,
            hop["src_device"],
            hop["from_port"],
            hop["dst_device"],
            hop["to_port"],
            hop["type"],
            hop.get("length", 0.0),
            hop["slots"]
        )
    logger.info("=" * 75)

    return selected


def compute_path(
    src: str,
    dst: str,
    bit_rate: float = 800e9,
    target_mode: Optional[str] = None
) -> Dict[str, Any]:
    """Compute candidate node paths, expand into parallel link paths, select least bottleneck path,
    and evaluate physical Quality of Transmission (QoT) using GNPy.

    Uses the in-memory graph cache without querying the database.

    Args:
        src (str): Source node name (e.g. 'pop-london').
        dst (str): Destination node name (e.g. 'pop-paris').
        bit_rate (float): Target transmission bit rate in bps (default: 800 Gbps).
        target_mode (str, optional): Target hardware mode. If None, GNPy auto-optimizes mode.

    Returns:
        Dict[str, Any]: Summary containing candidate node paths, total parallel paths,
            selected path with embedded QoT evaluation, and the complete list of expanded paths.
    """
    global TOPOLOGY_GRAPH

    # Ensure graph is initialized
    if TOPOLOGY_GRAPH is None:
        TOPOLOGY_GRAPH = create_graph_networkx()

    G = TOPOLOGY_GRAPH

    # Validate endpoints exist in graph
    if src not in G:
        raise ValueError(f"Source node '{src}' not found in topology graph.")
    if dst not in G:
        raise ValueError(
            f"Destination node '{dst}' not found in topology graph.")

    # 1. Compute shortest path from src to dst to get baseline hop count H
    try:
        shortest_node_path = nx.shortest_path(G, source=src, target=dst)
    except nx.NetworkXNoPath:
        logger.warning(
            "No path exists between %s and %s in the topology graph.", src, dst)
        return {
            "source": src,
            "destination": dst,
            "node_paths": [],
            "total_node_paths": 0,
            "total_parallel_paths": 0,
            "selected_path": None,
            "expanded_paths": []
        }

    shortest_hops = len(shortest_node_path) - 1

    # 2. Count the hops and add 1 additional hop
    max_hops = shortest_hops + 1

    # 3. Calculate all distinct node paths within that hop count
    simple_G = nx.Graph(G)
    node_paths = list(nx.all_simple_paths(
        simple_G, source=src, target=dst, cutoff=max_hops))

    # Log candidate node paths
    logger.info("=" * 75)
    logger.info("                   CANDIDATE NODE PATHS")
    logger.info("=" * 75)
    logger.info("Demand: %s -> %s", src, dst)
    logger.info("Shortest Path Hops (H): %d (Shortest Path: %s)",
                shortest_hops, " -> ".join(shortest_node_path))
    logger.info("Cutoff Hop Count (H + 1): %d", max_hops)
    logger.info("Candidate Node Paths Total: %d", len(node_paths))
    for idx, path in enumerate(node_paths, start=1):
        logger.info("  Node Path [%02d]: %s (hops: %d)",
                    idx, " -> ".join(path), len(path) - 1)
    logger.info("=" * 75)

    # 4. Expand each node path into individual parallel physical paths
    all_expanded_paths: List[Dict[str, Any]] = []

    for node_path in node_paths:
        expanded = expand_node_path_to_parallel_paths(node_path)
        all_expanded_paths.extend(expanded)

    # 5. Log expanded parallel paths and bottleneck slot status
    logger.info("=" * 75)
    logger.info("         EXPANDED PARALLEL PATHS & BOTTLENECK STATUS (%d PATHS)", len(
        all_expanded_paths))
    logger.info("=" * 75)
    # for p in all_expanded_paths:
    #     logger.info(
    #         "  Path [%03d]: %s [Bottleneck: %d slots]",
    #         p["path_id"],
    #         p["display"],
    #         p["bottleneck_slots"]
    #     )
    # logger.info("=" * 75)

    # 6. Choose the path with least bottleneck (tie-breaking: fewer hops, then first one)
    selected_path = select_least_bottleneck_path(all_expanded_paths)

    # 7. Evaluate Quality of Transmission (QoT) using GNPy
    if selected_path:
        qot_result = quality_of_transmission(
            selected_path=selected_path,
            bit_rate=bit_rate,
            target_mode=target_mode
        )
        selected_path["qot"] = qot_result

    return {
        "source": src,
        "destination": dst,
        "node_paths": node_paths,
        "total_node_paths": len(node_paths),
        "total_parallel_paths": len(all_expanded_paths),
        "selected_path": selected_path,
        "expanded_paths": all_expanded_paths
    }
