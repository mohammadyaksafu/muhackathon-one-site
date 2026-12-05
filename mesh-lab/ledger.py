"""ledger-service stand-in: a plain HTTP service that takes LATENCY_MS per request.

Envoy in front of it holds one upstream connection per in-flight request (HTTP/1.1),
so the DestinationRule's connection-pool limits decide how many requests get through.
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LATENCY = float(os.environ.get("LATENCY_MS", "200")) / 1000


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"          # keep-alive, like a real upstream

    def do_GET(self):
        if self.path != "/healthz":
            time.sleep(LATENCY)
        body = json.dumps({"ok": True, "service": "ledger-service", "path": self.path}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *args):          # Envoy's access log is the record
        pass


if __name__ == "__main__":
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
