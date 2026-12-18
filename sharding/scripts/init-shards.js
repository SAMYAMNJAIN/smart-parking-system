// Runs inside the init-shards container, connected to mongos.
// Registers both shard replica sets. Safe to run more than once.
const existing = db.adminCommand({ listShards: 1 }).shards.map(s => s._id);
for (const [name, conn] of [["shard1RS", "shard1RS/shard1a:27018"], ["shard2RS", "shard2RS/shard2a:27018"]]) {
  if (existing.includes(name)) {
    print(`${name} already registered`);
  } else {
    printjson(sh.addShard(conn));
  }
}
printjson(db.adminCommand({ listShards: 1 }).shards.map(s => ({ id: s._id, host: s.host })));
