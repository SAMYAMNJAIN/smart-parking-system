// Verification evidence for the report. Run against mongos:
//   docker exec -it sp-mongos mongosh --quiet /dev/stdin < sharding/scripts/verify-sharding.js     (bash)
//   Get-Content sharding\scripts\verify-sharding.js | docker exec -i sp-mongos mongosh --quiet   (PowerShell)
print("==== listShards ====");
printjson(db.adminCommand({ listShards: 1 }).shards.map(s => ({ id: s._id, host: s.host })));
print("==== balancer running? ====");
printjson(sh.isBalancerRunning());
const d = db.getSiblingDB("SmartParkingDB");
print("==== parking_slots distribution ====");
d.parking_slots.getShardDistribution();
print("==== reservations distribution ====");
d.reservations.getShardDistribution();
print("==== targeted query (has shard key prefix parking_id) ====");
const pid = d.parking_slots.findOne().parking_id;
const e1 = d.parking_slots.find({ parking_id: pid, status: "available" }).explain();
print("shards contacted: " + (e1.queryPlanner.winningPlan.shards || [{}]).length + "  stage: " + e1.queryPlanner.winningPlan.stage);
print("==== broadcast query (no shard key) ====");
const e2 = d.parking_slots.find({ status: "available" }).explain();
print("shards contacted: " + (e2.queryPlanner.winningPlan.shards || [{}]).length + "  stage: " + e2.queryPlanner.winningPlan.stage);
print("==== sh.status() ====");
sh.status();
