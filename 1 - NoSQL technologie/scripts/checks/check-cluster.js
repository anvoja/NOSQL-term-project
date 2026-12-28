load("/scripts/mongo.js");
load("/scripts/checks/check-security.js");
load("/scripts/application.js");
load("/scripts/checks/check-data.js");

async function checkReplicaSet(name, hosts, account, report) {
    const hellos = [];
    for (const endpoint of hosts) {
        await report(endpoint, async () => {
            const direct = await openMongo(endpoint, {direct: true});
            const state = await hello(direct, endpoint);
            const role = state.isWritablePrimary ? "PRIMARY" : state.secondary ? "SECONDARY" : "not ready";
            print(`${endpoint}: ${state.setName ?? "uninitialized"} ${role}`);
            requireState(state.setName === name && state.me === endpoint && sameValues(state.hosts, hosts),
                `Unexpected replica membership on ${endpoint}`);
            hellos.push(state);
            requireState(state.isWritablePrimary || state.secondary, `Member is not ready on ${endpoint}`);
        });
    }

    await report(name, async () => {
        const primary = hellos.find(state => state.isWritablePrimary);
        requireState(primary, `No reachable primary for ${name}`);
        const connection = await openMongo(primary.me, {direct: true, account});
        await authenticate(connection, account);
        const {config} = await admin(connection, {replSetGetConfig: 1}, `Inspect final priorities in ${name}`);
        verifyMemberConfig(config, name, hosts, [1, 1, 1]);
        print(`${name}: configuration version ${config.version}, priorities 1/1/1.`);

        const result = await admin(connection, {replSetGetStatus: 1}, `Read replication health in ${name}`);
        requireState(result.set === name && sameValues(result.members.map(member => member.name), hosts),
            `Unexpected status members in ${name}`);
        const statusPrimary = result.members.find(member => member.stateStr === "PRIMARY");
        for (const member of result.members) {
            const lagSeconds = statusPrimary?.optimeDate && member.optimeDate && member.health === 1 && member.stateStr === "SECONDARY"
                ? Math.max(0, (statusPrimary.optimeDate - member.optimeDate) / 1000)
                : null;
            print(`${name} ${member.name}: ${member.stateStr}, health=${member.health}`
                + (lagSeconds === null ? "" : `, replication lag=${lagSeconds}s`));
        }
        requireState(hellos.length === 3 && hellos.filter(state => state.isWritablePrimary).length === 1
            && hellos.filter(state => state.secondary).length === 2
            && hellos.every(state => state.primary === primary.me)
            && result.members.every(member => member.health === 1)
            && result.members.filter(member => member.stateStr === "PRIMARY").length === 1
            && result.members.filter(member => member.stateStr === "SECONDARY").length === 2,
        `Expected one healthy primary and two healthy secondaries in ${name}`);
    });
}

async function checkCluster() {
    const errors = [];
    async function report(subject, probe) {
        try {
            await probe();
        } catch (error) {
            const message = `${subject}: ${describe(error)}`;
            errors.push(message);
            print(message);
        }
    }

    const router = `mongos:${setting("MONGOS_PORT")}`;
    const configPort = setting("MONGO_CONFIG_PORT");
    const shardPort = setting("MONGO_SHARD_PORT");
    const monitor = userAccount("cluster_monitor", "MONGO_CLUSTER_MONITOR_PASSWORD", [adminRole("clusterMonitor")]);

    await report("mongos", async () => {
        const connection = await openMongo(router, {account: monitor});
        await authenticate(connection, monitor);
        requireState((await hello(connection, router)).msg === "isdbgrid", "Connected endpoint is not mongos");
        const registered = await admin(connection, {listShards: 1}, "List registered shards");
        print(`Registered data shards: ${registered.shards.map(shard => shard._id).join(", ")}`);
        verifyShardList(registered.shards, shardPort);
    });

    await checkReplicaSet("csrs", replicaHosts("csrs", configPort), monitor, report);
    for (const name of shardNames) {
        const account = userAccount("shard_monitor", `MONGO_${name.toUpperCase()}_MONITOR_PASSWORD`, [adminRole("clusterMonitor")]);
        await checkReplicaSet(name, replicaHosts(name, shardPort), account, report);
    }
    await report("Account permissions", async () => await checkSecurity(router, monitor));
    if (process.env.MONGO_CHECK_INFRA_ONLY !== "1") {
        await report("Application data", async () => {
            const connection = await openMongo(router, {account: monitor, socketTimeoutMS: 120000});
            await checkApplication(router, connection);
        });
    }
    requireState(errors.length === 0, `Cluster verification failed (${errors.length} checks)`);
    print("Cluster infrastructure verified.");
}

async function main() {
    try {
        await checkCluster();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
