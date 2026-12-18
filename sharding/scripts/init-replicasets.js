// Runs inside the init-replicasets container: mongosh --nodb /scripts/init-replicasets.js
// Initiates cfgRS (config servers), shard1RS and shard2RS. Safe to run more than once.

function initiate(host, cfg) {
  const conn = new Mongo(host);
  const admin = conn.getDB("admin");
  try {
    const st = admin.runCommand({ replSetGetStatus: 1 });
    if (st.ok === 1) {
      print(`${cfg._id} already initiated`);
    } else {
      throw new Error(st.errmsg);
    }
  } catch (e) {
    printjson(admin.runCommand({ replSetInitiate: cfg }));
    print(`${cfg._id} initiated`);
  }
  // wait until this member is PRIMARY
  for (let i = 0; i < 60; i++) {
    const h = admin.runCommand({ hello: 1 });
    if (h.isWritablePrimary) { print(`${cfg._id} PRIMARY ready on ${host}`); return; }
    sleep(1000);
  }
  throw new Error(`${cfg._id} did not elect a primary`);
}

initiate("cfg1:27019", { _id: "cfgRS", configsvr: true, members: [{ _id: 0, host: "cfg1:27019" }] });
initiate("shard1a:27018", { _id: "shard1RS", members: [{ _id: 0, host: "shard1a:27018" }] });
initiate("shard2a:27018", { _id: "shard2RS", members: [{ _id: 0, host: "shard2a:27018" }] });
print("All replica sets ready");
