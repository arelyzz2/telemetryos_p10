import argparse
import json
import time
from datetime import datetime, timezone
import requests


def check_service(url):
start = time.perf_counter()
result = {
    "service": "SUST-G4",
    "url": url,
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "available": False,
    "http_status": None,
    "latency_ms": None,
    "error": None,
}
try:
    response = requests.get(url, timeout=5, allow_redirects=False)
    result["http_status"] = response.status_code
    result["available"] = 200 <= response.status_code < 400
except requests.RequestException as exc:
    result["error"] = type(exc).__name__
finally:
    result["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
return result


def main():
parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:3004/")
parser.add_argument("--interval", type=float, default=10)
parser.add_argument("--once", action="store_true")
args = parser.parse_args()
if args.interval < 1:
    parser.error("El intervalo debe ser de al menos 1 segundo")
while True:
    print(json.dumps(check_service(args.url)), flush=True)
    if args.once:
        break
    time.sleep(args.interval)


if __name__ == "__main__":
main()
