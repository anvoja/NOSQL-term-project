load("/scripts/mongo.js");
load("/scripts/init/create-users.js");

async function readMemberHellos(connections, hosts) {
    const replies = [];
    for (const [index, endpoint] of hosts.entries()) {
        replies.push(await hello(connections[index], endpoint));
    }
    return replies;
}

async function ensureReplicaSet(local, members, name, hosts, priorities) {
    await waitFor(`Initialize ${name}`, async () => {
        const replies = await readMemberHellos(members, hosts);
        for (const reply of replies) {
            requireState(!reply.setName || reply.setName === name, `Member belongs to another set than ${name}`);
        }
        if (replies.some(reply => reply.setName === name)) {
            return true;
        }

        try {
            await admin(local, {replSetGetStatus: 1}, `Inspect bootstrap state for ${name}`);
            return false;
        } catch (error) {
            if (error.code !== 94 && error.codeName !== "NotYetInitialized") {
                throw error;
            }
        }

        const config = {
            _id: name,
            members: hosts.map((host, index) => ({_id: index, host, votes: 1, priority: priorities[index]})),
        };
        if (name === "csrs") {
            config.configsvr = true;
        }

        try {
            await admin(local, {replSetInitiate: config}, `Initiate ${name}`);
        } catch (error) {
            if (error.code !== 23 && error.codeName !== "AlreadyInitialized") {
                throw error;
            }
        }
        return true;
    });
}

async function waitForReplicaSet(members, name, hosts) {
    return await waitFor(`Wait for primary and two secondaries in ${name}`, async () => {
        const replies = await readMemberHellos(members, hosts);
        const primary = replies.find(reply => reply.isWritablePrimary);
        if (!primary || replies.filter(reply => reply.isWritablePrimary).length !== 1
            || replies.filter(reply => reply.secondary).length !== 2) {
            return false;
        }
        // MongoDB advertises initial priority-zero members in passives.
        return replies.every((reply, index) => reply.setName === name && reply.me === hosts[index]
            && reply.primary === primary.me
            && sameValues([...(reply.hosts ?? []), ...(reply.passives ?? [])], hosts));
    });
}

async function finalizePriorities(connection, name, hosts, temporary) {
    const final = [1, 1, 1];
    await waitFor(`Commit final priorities for ${name}`, async () => {
        const {config, commitmentStatus} = await admin(connection, {replSetGetConfig: 1, commitmentStatus: true},
            `Read configuration commitment for ${name}`);
        if (!commitmentStatus) {
            return false;
        }
        if (config.members.every(member => Number(member.priority) === 1)) {
            verifyMemberConfig(config, name, hosts, final);
            return true;
        }
        verifyMemberConfig(config, name, hosts, temporary);
        for (const member of config.members) {
            member.priority = 1;
        }
        config.version = Number(config.version) + 1;
        await admin(connection, {replSetReconfig: config}, `Set final priorities for ${name}`);
        return false;
    });
}

async function initializeReplicaSet() {
    const name = setting("REPLICA_SET");
    const port = setting("MONGO_PORT");
    requireState(name === "csrs" || shardNames.includes(name), "Unknown replica set");
    const hosts = replicaHosts(name, port);
    const localHost = `127.0.0.1:${port}`;
    const local = await waitFor("Connect on loopback", async () => await openMongo(localHost, {direct: true}));
    const members = [];
    for (const endpoint of hosts) {
        members.push(await waitFor(`Connect to ${endpoint}`, async () => await openMongo(endpoint, {direct: true})));
    }
    const priorities = name === "csrs" ? [1, 1, 1] : [1, 0, 0];
    await ensureReplicaSet(local, members, name, hosts, priorities);
    await waitForReplicaSet(members, name, hosts);

    if (name !== "csrs") {
        const seedList = hosts.join(",");
        const options = {replicaSet: name};
        const setup = userAccount("shard_setup", "MONGO_SHARD_SETUP_PASSWORD",
            [adminRole("userAdmin"), adminRole("clusterManager")]);
        const monitor = userAccount("shard_monitor", "MONGO_SHARD_MONITOR_PASSWORD", [adminRole("clusterMonitor")]);
        const connection = await ensureFirstUser(seedList, setup, local, {
            connectionOptions: options,
            canBootstrap: async () => {
                const state = await hello(local, localHost);
                requireState(state.setName === name && state.isWritablePrimary,
                    `Initial primary is not on the loopback for ${name}`);
                await admin(local, {replSetGetStatus: 1}, `Confirm localhost exception for ${name}`);
            },
        });
        await ensureUser(connection, seedList, monitor, options);
        // Recreate the connection so this probe cannot reuse bootstrap permissions.
        const unauthenticated = await openMongo(localHost, {direct: true});
        await requireUnauthorized(
            async () => await admin(unauthenticated, {replSetGetStatus: 1}, `Check sealed localhost for ${name}`),
            `Unauthenticated local replica status in ${name}`);
        await finalizePriorities(connection, name, hosts, priorities);
        await waitForReplicaSet(members, name, hosts);
    }
    print(`${name}: primary and two secondaries are ready.`);
}

async function main() {
    try {
        await initializeReplicaSet();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
