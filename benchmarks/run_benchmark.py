"""Standalone vs sharded MongoDB benchmark (database-level, PyMongo).

Runs IDENTICAL workloads (same seed, same data, same indexes, same parameters) against one
architecture per invocation and saves REAL measurements:

    benchmarks/results/raw_<arch>_<timestamp>.csv       one row per workload x run
    benchmarks/results/summary_<arch>_<timestamp>.json  aggregated + environment + explain info

It uses a SEPARATE database (default SmartParkingBench) that it drops and rebuilds, so your
application database SmartParkingDB is never touched.

    python benchmarks/run_benchmark.py --arch standalone --uri mongodb://localhost:27017
    python benchmarks/run_benchmark.py --arch sharded    --uri mongodb://localhost:27030
    python benchmarks/compare.py
"""
import argparse
import csv
import json
import os
import platform
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bson import ObjectId  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from backend.app.database import setup as S  # noqa: E402
from backend.app.database.connection import deployment_info  # noqa: E402

RESULTS = ROOT / "benchmarks" / "results"


def pct(values, p):
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def stats(lat_ms, duration, ops, errors):
    return {
        "operations": ops, "errors": errors, "duration_s": round(duration, 4),
        "throughput_ops_s": round(ops / duration, 2) if duration else None,
        "avg_ms": round(statistics.mean(lat_ms), 3) if lat_ms else None,
        "median_ms": round(statistics.median(lat_ms), 3) if lat_ms else None,
        "p95_ms": round(pct(lat_ms, 95), 3) if lat_ms else None,
        "min_ms": round(min(lat_ms), 3) if lat_ms else None,
        "max_ms": round(max(lat_ms), 3) if lat_ms else None,
    }


def timed_loop(fn, params):
    lat, errors = [], 0
    t0 = time.perf_counter()
    for p in params:
        s = time.perf_counter()
        try:
            fn(p)
            lat.append((time.perf_counter() - s) * 1000)
        except Exception:
            errors += 1
    return stats(lat, time.perf_counter() - t0, len(params), errors)


def concurrent_loop(fn, params, threads):
    lat, errors = [], 0

    def one(p):
        s = time.perf_counter()
        try:
            fn(p)
            return (time.perf_counter() - s) * 1000, None
        except Exception as e:
            return None, e

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=threads) as ex:
        for ms, err in ex.map(one, params):
            if err is None:
                lat.append(ms)
            else:
                errors += 1
    return stats(lat, time.perf_counter() - t0, len(params), errors)


def shards_contacted(cursor_or_explain):
    try:
        plan = cursor_or_explain["queryPlanner"]["winningPlan"]
        if "shards" in plan:
            return len(plan["shards"]), plan.get("stage")
        return 1, plan.get("stage")
    except Exception:
        return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arch", required=True, choices=["standalone", "sharded"])
    ap.add_argument("--uri", required=True)
    ap.add_argument("--db", default="SmartParkingBench")
    ap.add_argument("--locations", type=int, default=200)
    ap.add_argument("--slots-per-location", type=int, default=50)
    ap.add_argument("--reservations", type=int, default=20000)
    ap.add_argument("--ops", type=int, default=500, help="operations per read workload per run")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--insert-batch", type=int, default=2000)
    a = ap.parse_args()
    if a.db == "SmartParkingDB":
        sys.exit("Refusing to drop the application database. Use a separate --db.")

    client = MongoClient(a.uri, tz_aware=True, serverSelectionTimeoutMS=5000, maxPoolSize=max(20, a.threads * 2))
    info = deployment_info(client)
    if (info["mode"] == "sharded") != (a.arch == "sharded"):
        sys.exit(f"--arch {a.arch} but the server reports mode={info['mode']}. Check --uri.")
    print(f"[{a.arch}] {a.uri} mode={info['mode']} version={info.get('version')}")

    # ------------------------------------------------------------- build identical dataset
    client.drop_database(a.db)
    db = client[a.db]
    S.ensure_collections(db)
    S.shard_collections(client, a.db, log=lambda m: print("  " + m))
    S.ensure_indexes(db)
    rnd = random.Random(42)
    locs = S.build_locations(a.locations, rnd)
    slots = S.build_slots(locs, a.slots_per_location, rnd)
    users = [ObjectId() for _ in range(500)]
    res = S.build_reservations(slots, users, a.reservations, rnd)
    t = time.perf_counter()
    db.parking_locations.insert_many(locs)
    for i in range(0, len(slots), 5000):
        db.parking_slots.insert_many(slots[i:i + 5000], ordered=False)
    for i in range(0, len(res), 5000):
        db.reservations.insert_many(res[i:i + 5000], ordered=False)
    load_s = time.perf_counter() - t
    S.distribute_slots(client, a.db, log=lambda m: print("  " + m))
    print(f"  dataset: {len(locs)} locations, {len(slots)} slots, {len(res)} reservations (load {load_s:.1f}s)")

    # ------------------------------------------------------------- workloads
    wr = random.Random(7)  # identical parameters on both architectures
    slot_ids = [s["_id"] for s in slots]
    slot_keys = [(s["parking_id"], s["slot_number"]) for s in slots]
    parking_ids = [l["_id"] for l in locs]
    centers = list(S.CITIES.values())
    base = datetime.now(timezone.utc) - timedelta(days=7)

    def p_point():
        return [wr.choice(slot_ids) for _ in range(a.ops)]

    W = {
        "point_read_by_id": (lambda sid: db.parking_slots.find_one({"_id": sid}), p_point,
                             lambda: db.parking_slots.find({"_id": slot_ids[0]}).explain()),
        "point_read_by_shard_key": (lambda k: db.parking_slots.find_one({"parking_id": k[0], "slot_number": k[1]}),
                                    lambda: [wr.choice(slot_keys) for _ in range(a.ops)],
                                    lambda: db.parking_slots.find({"parking_id": slot_keys[0][0],
                                                                   "slot_number": slot_keys[0][1]}).explain()),
        "availability_by_parking": (lambda pid: list(db.parking_slots.find({"parking_id": pid, "status": "available"})),
                                    lambda: [wr.choice(parking_ids) for _ in range(a.ops)],
                                    lambda: db.parking_slots.find({"parking_id": parking_ids[0],
                                                                   "status": "available"}).explain()),
        "geospatial_nearby_5km": (lambda c: list(db.parking_locations.find(
                                      {"location": {"$nearSphere": {"$geometry": {"type": "Point", "coordinates": c},
                                                                    "$maxDistance": 5000}}}).limit(20)),
                                  lambda: [[round(x + wr.uniform(-0.03, 0.03), 5), round(y + wr.uniform(-0.03, 0.03), 5)]
                                           for x, y in (wr.choice(centers) for _ in range(a.ops))],
                                  lambda: db.parking_locations.find({"location": {"$nearSphere": {
                                      "$geometry": {"type": "Point", "coordinates": list(centers[0])},
                                      "$maxDistance": 5000}}}).limit(20).explain()),
        "reservation_conflict_check": (lambda p: db.reservations.find_one(
                                           {"slot_id": p[0], "status": "confirmed",
                                            "start_time": {"$lt": p[1] + timedelta(hours=2)}, "end_time": {"$gt": p[1]}}),
                                       lambda: [(wr.choice(slot_ids), base + timedelta(hours=wr.randint(0, 200)))
                                                for _ in range(a.ops)],
                                       lambda: db.reservations.find({"slot_id": slot_ids[0], "status": "confirmed"}).explain()),
        "reservation_history_by_user": (lambda uid: list(db.reservations.find({"user_id": uid}).sort("created_at", -1).limit(20)),
                                        lambda: [wr.choice(users) for _ in range(a.ops)],
                                        lambda: db.reservations.find({"user_id": users[0]}).sort("created_at", -1).explain()),
    }

    explain_info = {}
    for name, (_, _, ex) in W.items():
        n, stage = shards_contacted(ex())
        explain_info[name] = {"shards_contacted": n, "top_stage": stage}

    rows = []
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    def record(workload, run, st, mode="sequential"):
        row = {"architecture": a.arch, "date": datetime.now().isoformat(timespec="seconds"),
               "workload": workload, "mode": mode, "run": run, **st}
        rows.append(row)
        print(f"  {workload:30s} run {run}  avg {st['avg_ms']} ms  p95 {st['p95_ms']} ms  "
              f"{st['throughput_ops_s']} ops/s  errors {st['errors']}")

    # warm-up (not recorded)
    for name, (fn, gen, _) in W.items():
        timed_loop(fn, gen()[:50])

    for run in range(1, a.runs + 1):
        # insert workload: fixed batch of new reservations
        batch = []
        for _ in range(a.insert_batch):
            s = wr.choice(slots)
            st_ = base + timedelta(days=30 + wr.randint(0, 300), hours=wr.randint(0, 23))
            batch.append({"user_id": wr.choice(users), "parking_id": s["parking_id"], "slot_id": s["_id"],
                          "slot_number": s["slot_number"], "start_time": st_, "end_time": st_ + timedelta(hours=1),
                          "status": "confirmed", "amount": s["price_per_hour"], "created_at": datetime.now(timezone.utc)})
        t0 = time.perf_counter()
        errors = 0
        try:
            for i in range(0, len(batch), 500):
                db.reservations.insert_many(batch[i:i + 500], ordered=False)
        except Exception:
            errors += 1
        dur = time.perf_counter() - t0
        record("insert_reservations_batch", run, {**stats([dur * 1000], dur, len(batch), errors),
                                                  "throughput_ops_s": round(len(batch) / dur, 2)})

        for name, (fn, gen, _) in W.items():
            record(name, run, timed_loop(fn, gen()))

        # concurrent mixed workload: availability + conflict check from N threads
        mix = []
        for _ in range(a.ops * 2):
            if wr.random() < 0.5:
                mix.append(("a", wr.choice(parking_ids)))
            else:
                mix.append(("c", (wr.choice(slot_ids), base + timedelta(hours=wr.randint(0, 200)))))
        fa, fc = W["availability_by_parking"][0], W["reservation_conflict_check"][0]
        record(f"concurrent_mixed_{a.threads}_threads",
               run, concurrent_loop(lambda m: fa(m[1]) if m[0] == "a" else fc(m[1]), mix, a.threads), "concurrent")

    # ------------------------------------------------------------- save
    RESULTS.mkdir(parents=True, exist_ok=True)
    raw = RESULTS / f"raw_{a.arch}_{stamp}.csv"
    with raw.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    summary = {}
    for r in rows:
        summary.setdefault(r["workload"], []).append(r)
    agg = {}
    for wname, rs in summary.items():
        def m(k):
            vals = [x[k] for x in rs if x[k] is not None]
            return round(statistics.mean(vals), 3) if vals else None
        agg[wname] = {"runs": len(rs), "avg_ms": m("avg_ms"), "median_ms": m("median_ms"), "p95_ms": m("p95_ms"),
                      "throughput_ops_s": m("throughput_ops_s"), "errors": sum(x["errors"] for x in rs),
                      "operations_per_run": rs[0]["operations"], **explain_info.get(wname, {})}

    try:
        import psutil  # optional
        ram_gb = round(psutil.virtual_memory().total / 1e9, 1)
    except Exception:
        ram_gb = None
    shards = []
    if info["mode"] == "sharded":
        shards = [s["_id"] for s in client.admin.command("listShards")["shards"]]
    out = {
        "architecture": a.arch, "timestamp": stamp, "uri": a.uri, "database": a.db,
        "mongodb_version": info.get("version"), "shards": shards,
        "environment": {"os": platform.platform(), "python": platform.python_version(),
                        "cpu": platform.processor(), "cpu_count": os.cpu_count(), "ram_gb": ram_gb},
        "parameters": {k: v for k, v in vars(a).items() if k not in ("uri",)},
        "dataset": {"locations": len(locs), "slots": len(slots), "reservations_initial": len(res),
                    "initial_load_seconds": round(load_s, 2)},
        "workloads": agg, "raw_file": raw.name,
    }
    summ = RESULTS / f"summary_{a.arch}_{stamp}.json"
    summ.write_text(json.dumps(out, indent=2, default=str))
    print(f"\nSaved {raw}\nSaved {summ}")


if __name__ == "__main__":
    main()
