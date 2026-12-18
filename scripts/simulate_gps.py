"""
Development/Testing Simulator for Hardware GPS Ingestion.
Sends sample GPS coordinates to /api/v1/gps/hardware/ingest using X-Device-Key.

Usage:
    python scripts/simulate_gps.py --url http://localhost:8000 --device IMEI-123 --key sr_dev_xxx
"""
import argparse
import time
from datetime import datetime, timezone
import httpx


SAMPLE_PATH = [
    (28.6000, 77.2000, 22.0),
    (28.6050, 77.2050, 25.0),
    (28.6100, 77.2100, 12.0),
    (28.6120, 77.2095, 18.0),
    (28.6139, 77.2090, 0.0),
]


def main():
    parser = argparse.ArgumentParser(description="SchoolRide Hardware GPS Simulator (Dev/Test only)")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--device", required=True, help="Registered GPS device_identifier")
    parser.add_argument("--key", required=True, help="Plaintext X-Device-Key returned at device registration")
    parser.add_argument("--interval", type=float, default=3.0)
    args = parser.parse_args()

    endpoint = f"{args.url.rstrip('/')}/api/v1/gps/hardware/ingest"
    for lat, lng, speed in SAMPLE_PATH:
        payload = {
            "device_identifier": args.device,
            "latitude": lat,
            "longitude": lng,
            "speed": speed,
            "accuracy": 8.0,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "metadata": {"simulated_script": True},
        }
        resp = httpx.post(endpoint, json=payload, headers={"X-Device-Key": args.key}, timeout=5.0)
        print(f"Sent ({lat}, {lng}) -> HTTP {resp.status_code}: {resp.text}")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
