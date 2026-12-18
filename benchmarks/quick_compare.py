"""Live demo: same queries, same data, standalone (27017) vs sharded (27030).
Measurements are interleaved (SA, SH, SA, SH...) and the median is reported,
so background noise affects both sides equally."""
import statistics, time
from pymongo import MongoClient

N = 500  # timed repetitions per query, per architecture

def queries(uri):
    db = MongoClient(uri)["SmartParkingDB"]
    pid = db.parking_locations.find_one({"parking_name": "VVCE Parking"})["_id"]
    slot = db.parking_slots.find_one({"parking_id": pid})["_id"]
    user = db.users.find_one({"email": "user@parking.com"})["_id"]
    return {
        "Availability by parking_id": lambda: list(db.parking_slots.find({"parking_id": pid, "status": "available"})),
        "Slot by _id (no shard key)": lambda: db.parking_slots.find_one({"_id": slot}),
        "Nearby parking 5 km (geo)":  lambda: list(db.parking_locations.find({"location": {"$nearSphere": {
                                          "$geometry": {"type": "Point", "coordinates": [76.6394, 12.2958]},
                                          "$maxDistance": 5000}}}).limit(20)),
        "User booking history":       lambda: list(db.reservations.find({"user_id": user}).sort("created_at", -1).limit(20)),
    }

def timed(fn):
    s = time.perf_counter(); fn(); return (time.perf_counter() - s) * 1000

sa, sh = queries("mongodb://localhost:27017"), queries("mongodb://localhost:27030")
print(f"Timing each query {N} times on each architecture (interleaved, median)...\n")
print(f"{'Query':30s} {'Without sharding':>17s} {'With sharding':>15s} {'Difference':>12s}")
print("-" * 78)
for q in sa:
    for _ in range(50):                      # warm-up both
        sa[q](); sh[q]()
    a, b = [], []
    for _ in range(N):                       # interleaved timing
        a.append(timed(sa[q])); b.append(timed(sh[q]))
    ma, mb = statistics.median(a), statistics.median(b)
    print(f"{q:30s} {ma:14.3f} ms {mb:12.3f} ms {(mb - ma) / ma * 100:+10.1f} %")