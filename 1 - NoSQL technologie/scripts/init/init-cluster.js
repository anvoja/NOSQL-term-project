load("/scripts/mongo.js");
load("/scripts/init/create-users.js");

async function initializeCluster() {
    const endpoint = `127.0.0.1:${setting("MONGOS_PORT")}`;
    const shardPort = setting("MONGO_SHARD_PORT");
    const local = await waitFor("Connect to mongos", async () => await openMongo(endpoint));
    const router = await waitFor("Wait for mongos hello", async () => await hello(local, endpoint));
    requireState(router.msg === "isdbgrid", "Local server is not mongos");

    // The first user is granted roles defined on admin. Assigning application
    // roles later requires grantRole on their database as well.
    const setup = userAccount("cluster_setup", "MONGO_CLUSTER_SETUP_PASSWORD",
        [adminRole("userAdminAnyDatabase"), adminRole("clusterManager")]);
    const monitor = userAccount("cluster_monitor", "MONGO_CLUSTER_MONITOR_PASSWORD", [adminRole("clusterMonitor")]);
    const connection = await ensureFirstUser(endpoint, setup, local);
    print("mongos: initial administrator authenticated.");

    // Re-read the catalog before each change, including after a lost response.
    for (const name of shardNames) {
        await waitFor(`Register ${name}`, async () => {
            const result = await admin(connection, {listShards: 1}, "Read registered shards");
            if (verifyShardList(result.shards, shardPort, {allowMissing: true}).includes(name)) {
                return true;
            }
            await admin(connection, {addShard: `${name}/${replicaHosts(name, shardPort).join(",")}`, name},
                `Add ${name}`);
            return false;
        });
    }
    print("mongos: shard registry verified.");

    // The global administrator must exist before registration. Ordinary users
    // are created after all shards have been registered.
    for (const account of [monitor, ...appAccounts()]) {
        await ensureUser(connection, endpoint, account);
    }
    const monitoring = await openAdmin(endpoint, monitor);
    const result = await admin(monitoring, {listShards: 1}, "Verify final registry as cluster_monitor");
    verifyShardList(result.shards, shardPort);
    print("mongos: three shards and authenticated project accounts are ready.");
}

async function main() {
    try {
        await initializeCluster();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
