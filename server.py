"""Start Buddy with python3 server.py or uvicorn server:app."""

import argparse
import os

from backend.app import app
from backend.config import folder, load_config

if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()
    load_config()
    if not os.getenv("BUDDY_TOKEN"):
        print("Buddy client token file:", folder() / "client.token")
    uvicorn.run(
        app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning"
    )
