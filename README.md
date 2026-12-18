# Smart Parking Availability and Reservation System
MongoDB 8.0 · FastAPI · React · **standalone (non-sharded) vs sharded** comparison

Windows 11 · VS Code · PowerShell · Python 3.12 · Docker Desktop · Node 20+

---

## The 3-hour plan

| Time | What | Done when |
|---|---|---|
| 0:00–0:15 | Step 0–3: back up, copy files, venv, install | `pip install` finishes |
| 0:15–0:35 | Step 4–6: standalone DB setup, backend, tests | `/health` ok, `pytest` green |
| 0:35–1:00 | Step 7: frontend | can log in, reserve a slot |
| 1:00–1:30 | Step 8–9: sharded cluster + app on mongos | `sh.status()` shows 2 shards |
| 1:30–2:10 | Step 10: benchmarks (both) + charts | `comparison.md` + 3 PNGs |
| 2:10–3:00 | Step 11: screenshots + report/slides | checklist ticked |

Every command below is for **PowerShell in VS Code**, run from the project root (`Smart-Parking-System`) unless it says otherwise.

---

## Step 0 — Back up (2 min)

```powershell
cd path\to\Smart-Parking-System
Copy-Item . ..\Smart-Parking-System-backup -Recurse
```
Do **not** delete the `smart-parking-mongodb` container or its volume.

## Step 1 — Copy these files into your project (3 min)

Unzip and copy `backend`, `frontend`, `database`, `sharding`, `benchmarks`, `docs`, `requirements.txt`,
`.env.example`, `.gitignore`, `.gitattributes`, `pytest.ini`, `README.md` into `Smart-Parking-System`
and choose **Replace**. (If you already had a `frontend` folder, rename the old one to `frontend-old` first.)
Keep your existing `docker-compose.yml` and `venv`.

## Step 2 — Python venv + packages (5 min)

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
python --version          # must be 3.12.x
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```
Open `.env` and set `JWT_SECRET` to any long random text.

## Step 3 — Start the standalone MongoDB (2 min)

```powershell
docker ps                       # is smart-parking-mongodb running?
docker start smart-parking-mongodb   # if it is stopped
```
(Only if you have **no** container at all: `docker compose -f docker-compose.standalone.example.yml up -d`.)

## Step 4 — Create collections, indexes, demo data on standalone (2 min)

```powershell
python database/scripts/setup_db.py
```
Safe to re-run. It keeps your **VVCE Parking** sample, creates the 6 collections and indexes, adds
24 seeded locations × 20 slots + 400 reservations, and these logins:

| Role | Email | Password |
|---|---|---|
| admin | admin@parking.com | Admin@123 |
| operator | operator@parking.com | Operator@123 |
| user | user@parking.com | User@123 |

## Step 5 — Run the backend (2 min)

```powershell
python -m uvicorn backend.app.main:app --reload
```
- http://127.0.0.1:8000/health → `"deployment": "standalone"`
- http://127.0.0.1:8000/docs → Swagger. Click **Authorize**, username `admin@parking.com`, password `Admin@123`.

Your old routes still work: `GET /parking`, `GET /parking-slots/`, `/parking-slots/available`,
`/parking-slots/parking/{id}`, `PATCH /parking-slots/{id}/status` (this one now needs operator/admin login).

## Step 6 — Run the tests (3 min) — second terminal

```powershell
.\venv\Scripts\Activate.ps1
python -m pytest -q
```
Uses a throwaway database `SmartParkingTestDB`. Covers: health, register/duplicate, wrong password,
invalid + expired token, role checks, vehicles, reservation success / overlap 409 / touching windows
allowed / cancel, **8 simultaneous bookings → exactly 1 succeeds**, availability window,
nearby geo search, invalid coordinates, admin analytics. Screenshot the output.

## Step 7 — Frontend (10–20 min) — third terminal

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```
Open http://localhost:5173 → log in as user → pick a location on the map → choose a time window →
click a green slot → **Reserve** → see it in **My reservations** → Cancel.
Log in as **operator** to change slot status (live-updates other open tabs through WebSocket),
as **admin** to see analytics, DB deployment info, benchmark chart and users.

---

## Step 8 — Start the sharded cluster (10 min)

Stop uvicorn (Ctrl+C) first is not required — the cluster uses different ports.

```powershell
docker compose -f sharding/docker-compose.sharded.yml up -d
docker compose -f sharding/docker-compose.sharded.yml ps -a
```
Wait until `sp-init-rs` and `sp-init-shards` show **Exited (0)** and `sp-mongos` is **healthy**
(first run downloads the image, 1–3 min). Check logs if needed:
```powershell
docker logs sp-init-rs
docker logs sp-init-shards
```

| Container | Role | Port |
|---|---|---|
| sp-cfg1 | config server replica set `cfgRS` | internal 27019 |
| sp-shard1a | shard 1 replica set `shard1RS` | internal 27018 |
| sp-shard2a | shard 2 replica set `shard2RS` | internal 27018 |
| sp-mongos | router — **apps connect here** | **localhost:27030** |

> Honest note for the report: each replica set has 1 member to fit a laptop. Production uses 3.

## Step 9 — Same app on the sharded cluster (10 min)

```powershell
python database/scripts/setup_db.py --uri mongodb://localhost:27030
```
This shards `parking_slots` on `{parking_id: 1, slot_number: 1}` and `reservations` on `{slot_id: "hashed"}`,
seeds the **same** data (same random seed) and splits slots across both shards.

Verify (screenshot this — it is your proof):
```powershell
Get-Content sharding\scripts\verify-sharding.js | docker exec -i sp-mongos mongosh --quiet
```
You should see 2 shards, documents on both shards, and *targeted* (1 shard) vs *broadcast* (2 shards) queries.

Point the backend at mongos — edit `.env`:
```
MONGO_URI=mongodb://localhost:27030
DEPLOYMENT_LABEL=Sharded (mongos, 2 shards)
```
Restart uvicorn. `/health` now says `"deployment": "sharded"`; the admin page shows shard distribution.
Run tests against sharded too:
```powershell
$env:TEST_MONGO_URI="mongodb://localhost:27030"; python -m pytest -q; Remove-Item Env:TEST_MONGO_URI
```
Switch back to standalone any time by restoring `MONGO_URI=mongodb://localhost:27017`.

---

## Step 10 — Benchmarks (30–40 min)

Close heavy apps first. Both runs use the same dataset, indexes, parameters and seed, in a separate
database `SmartParkingBench` (your app data is never touched).

```powershell
python benchmarks/run_benchmark.py --arch standalone --uri mongodb://localhost:27017
python benchmarks/run_benchmark.py --arch sharded    --uri mongodb://localhost:27030
python benchmarks/compare.py
```
Default: 200 locations, 10,000 slots, 20,000 reservations, 5 runs × 500 ops, 8 threads, 50 warm-up ops.
Short on time? add `--runs 3 --ops 300` to **both** commands.

Output in `benchmarks/results/`: `raw_*.csv`, `summary_*.json`, `comparison.md`,
`chart_avg_latency.png`, `chart_p95_latency.png`, `chart_throughput.png`.

Workloads: batch insert, point read by `_id`, point read by shard key, availability by parking,
geospatial 5 km, reservation conflict check, history by user, concurrent mixed.

**What to expect (and say honestly):** on one laptop, sharded is usually **slower** for small data —
mongos adds a network hop and broadcast queries hit both shards. Queries that include the shard key
(`parking_id`, `slot_id`) are routed to **one** shard; `_id` and `user_id` lookups go to **all** shards.
That routing difference is the main finding, not "sharding is faster".

## Step 11 — Screenshots for the report

Save in `screenshots/`: Swagger, `/health` (standalone and sharded), pytest output (both), login,
map search, slot grid + reservation, my reservations, admin dashboard, `docker compose ps`,
`verify-sharding.js` output, benchmark charts, `comparison.md`.

---

## Design decisions (copy into the report)

**Shard keys**

| Collection | Shard key | Why |
|---|---|---|
| parking_slots | `{parking_id: 1, slot_number: 1}` (range) | Same as the unique index, so uniqueness still holds; availability queries filter by `parking_id` → one shard |
| reservations | `{slot_id: "hashed"}` | Even insert spread; conflict check filters by `slot_id` → one shard. User history is scatter-gather (trade-off) |
| parking_locations, users, vehicles, audit_logs | not sharded | Small; geo search uses the 2dsphere index on the primary shard. The GeoJSON field is never a shard key |

**Double-booking prevention.** Overlap = `existing.start < new.end AND existing.end > new.start`.
A plain read-then-insert is unsafe, so each booking first takes an atomic per-slot lock
(`find_one_and_update` on the slot document, 10 s expiry), checks overlap, inserts, then releases.
Single-document updates are atomic on standalone **and** sharded, so both architectures run the same
code (fair comparison; standalone has no transactions). The concurrency test proves it.

**Real-time.** In-process WebSocket broadcast at `/ws/slots` on slot-status change / booking / cancel.
Change Streams were not used because the standalone baseline does not support them.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |
| `ModuleNotFoundError: backend` | Run commands from the project root, not from `backend/` |
| `/health` disconnected | `docker ps`; `docker start smart-parking-mongodb`; check `MONGO_URI` |
| `E11000 duplicate key` on setup | Data already exists — fine, the script skips it |
| `sp-mongos` not starting | `docker logs sp-init-rs`; then `docker compose -f sharding/docker-compose.sharded.yml up -d` again |
| Docker out of memory | Docker Desktop → Settings → Resources → give 4 GB+ |
| CORS error in browser | Frontend URL must be in `CORS_ORIGINS`, restart uvicorn |
| Map tiles blank | Needs internet for OpenStreetMap tiles |
| Reset sharded cluster completely | `docker compose -f sharding/docker-compose.sharded.yml down -v` (deletes only the sharded volumes) |
