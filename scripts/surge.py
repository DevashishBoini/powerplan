"""Diwali-eve surge generator.

Fires text orders (with X-Load-Test so Sarvam is bypassed) plus heavy
GET /api/board traffic against the port-forwarded service.

  python scripts/surge.py --url http://localhost:8080 --duration 120 --concurrency 60
"""
import argparse
import asyncio
import time

import httpx


async def worker(client, url, deadline, stats, post_every):
    n = 0
    while time.time() < deadline:
        n += 1
        t0 = time.time()
        try:
            if n % post_every == 0:
                r = await client.post(f"{url}/api/text-order", json={"text": "surge order"},
                                      headers={"X-Load-Test": "1"})
            else:
                r = await client.get(f"{url}/api/board")
            stats["ok" if r.status_code < 500 else "err"] += 1
        except Exception:
            stats["err"] += 1
        stats["lat"].append(time.time() - t0)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080")
    ap.add_argument("--duration", type=int, default=120)
    ap.add_argument("--concurrency", type=int, default=60)
    ap.add_argument("--post-every", type=int, default=5)
    a = ap.parse_args()
    stats = {"ok": 0, "err": 0, "lat": []}
    deadline = time.time() + a.duration
    limits = httpx.Limits(max_connections=a.concurrency)
    async with httpx.AsyncClient(timeout=15, limits=limits) as c:
        tasks = [asyncio.create_task(worker(c, a.url, deadline, stats, a.post_every))
                 for _ in range(a.concurrency)]
        while time.time() < deadline:
            await asyncio.sleep(10)
            lat = sorted(stats["lat"][-500:]) or [0]
            print(f"ok={stats['ok']} err={stats['err']} p95={lat[int(len(lat) * .95) - 1]:.2f}s", flush=True)
        await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
