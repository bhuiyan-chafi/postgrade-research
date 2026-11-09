"""
Main entry point for Optical Network Simulator Flask Application.
"""

import os
import logging
from flask import Flask
from dotenv import load_dotenv

# Ensure local app directory is discoverable
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

from app.routes import bp
from app.helpers import create_graph_networkx, compute_path

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s"
)
logger = logging.getLogger("SimulatorApp")


def create_app() -> Flask:
    """Factory function creating the Flask application instance."""
    # Use 'template' directory as specified in simulator/plan.md
    template_dir = Path(__file__).parent / "template"
    app = Flask(__name__, template_folder=str(template_dir))

    # Application configuration
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "qot-sim-secret-key-2026")
    app.config["JSON_SORT_KEYS"] = False

    # Register routes blueprint
    app.register_blueprint(bp)

    logger.info("Flask application initialized with template folder: %s", template_dir)

    # Initialize NetworkX graph, cache, and run initial path computation upon startup
    try:
        create_graph_networkx()
        compute_path("pop-london", "pop-paris")
    except Exception as err:
        logger.error("Failed during startup graph/path initialization: %s", err)

    return app


app = create_app()

if __name__ == "__main__":
    host = os.getenv("APP_HOST", "0.0.0.0")
    port = int(os.getenv("APP_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "1") == "1"

    logger.info("Starting Optical Network Simulator on http://%s:%s (debug=%s)", host, port, debug)
    app.run(host=host, port=port, debug=debug)
