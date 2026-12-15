"""
Main entry point for Optical Network Simulator Flask Application.
"""

from app.helpers import (
    build_link_hash_map,
    create_graph_networkx,
    initialize_topology_paths,
    link_hash_map,
)
from app.routes import bp
import os
import logging
from flask import Flask
from dotenv import load_dotenv
import networkx as nx
from typing import Optional
# Ensure local app directory is discoverable
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s"
)
logger = logging.getLogger("main.py")
logging.getLogger("werkzeug").setLevel(logging.ERROR)
TOPOLOGY_GRAPH: Optional[nx.MultiGraph] = None


def create_app() -> Flask:
    app = Flask(__name__)

    # Application configuration
    app.config["SECRET_KEY"] = os.getenv(
        "SECRET_KEY", "qot-sim-secret-key-2026")
    app.config["JSON_SORT_KEYS"] = False

    # Register routes blueprint
    app.register_blueprint(bp)

    logger.info("Flask API initialized")

    # Initialize NetworkX graph, cache, and run initial path computation upon startup
    try:
        global TOPOLOGY_GRAPH
        logger.info("Initializing the networkX graph....")
        TOPOLOGY_GRAPH = create_graph_networkx()
        "we are not taking any chances, the app must crash if we don't have the graph available."
        if (not TOPOLOGY_GRAPH or TOPOLOGY_GRAPH.number_of_nodes() == 0 or TOPOLOGY_GRAPH.number_of_edges() == 0):
            logger.info(
                "Didn't receive any graph grom `create_graph_networkx(), aborting....`")
            sys.exit(1)
        build_link_hash_map(TOPOLOGY_GRAPH)
        initialize_topology_paths(TOPOLOGY_GRAPH)
    except Exception as err:
        logger.error(
            "Failed during startup graph/path initialization: %s", err)
        sys.exit(1)
    return app


app = create_app()

if __name__ == "__main__":
    from werkzeug.serving import WSGIRequestHandler
    WSGIRequestHandler.protocol_version = "HTTP/1.1"
    host = os.getenv("APP_HOST", "0.0.0.0")
    port = int(os.getenv("APP_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "1") == "1"

    logger.info(
        "API available on http://%s:%s (debug=%s)", host, port, debug)
    app.run(host=host, port=port, debug=debug)
