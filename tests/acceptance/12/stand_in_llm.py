"""A stand-in Ollama for the real-data run (not a test module): answers every request with a Workflow whose
`parameters` is null, while the command given after it runs. The command gets `--llm-endpoint` appended.

    python stand_in_llm.py python nlp_orchestrator.py --llm-provider ollama --llm-model any "a request"
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPLY = json.dumps({"services": ["get_input_files", "dock"], "parameters": None})


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps({"model": "any", "response": REPLY, "done": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    endpoint = f"http://127.0.0.1:{server.server_port}"
    sys.exit(subprocess.run([*sys.argv[1:], "--llm-endpoint", endpoint]).returncode)
