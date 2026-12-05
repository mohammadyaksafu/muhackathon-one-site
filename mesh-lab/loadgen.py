"""payments-api traffic: WORKERS callers in a loop, each request through the Envoy sidecar."""
import os
import random
import threading
import time
import urllib.error
import urllib.request

TARGET = os.environ.get("TARGET", "http://envoy:10000")
WORKERS = int(os.environ.get("WORKERS", "60"))
PAUSE = float(os.environ.get("PAUSE_MS", "300")) / 1000
ROUTES = ["/v1/payments/charge"] * 7 + ["/v1/payments/refund"] + ["/v1/payments/status"] * 2


def caller() -> None:
    while True:
        try:
            urllib.request.urlopen(TARGET + random.choice(ROUTES), timeout=6).read()
        except (urllib.error.URLError, OSError):
            pass                            # a 503 is the point; Envoy counts it
        time.sleep(PAUSE * random.uniform(0.5, 1.5))


if __name__ == "__main__":
    time.sleep(5)
    for _ in range(WORKERS):
        threading.Thread(target=caller, daemon=True).start()
        time.sleep(0.05)
    while True:
        time.sleep(3600)
