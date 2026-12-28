load("/scripts/mongo.js");
load("/scripts/application.js");
load("/scripts/checks/cluster-routing.js");

const diagnostic = "cluster_diagnostics";
const selectedShard = "shard01";
const timing = {
    connectTimeoutMS: 500, serverSelectionTimeoutMS: 700, socketTimeoutMS: 1400,
    maxTimeMS: 650, wtimeout: 350, periodMs: 125,
    readPreference: "primary", readConcern: "majority", journal: true, retryReads: false, retryWrites: false,
};
const probeOptions = {
    socketTimeoutMS: timing.socketTimeoutMS,
    clientOptions: {
        connectTimeoutMS: timing.connectTimeoutMS, serverSelectionTimeoutMS: timing.serverSelectionTimeoutMS,
        readPreference: timing.readPreference, retryReads: timing.retryReads, retryWrites: timing.retryWrites,
    },
};
const timestamp = () => new Date().toISOString();
const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const emit = row => print(EJSON.stringify(row, {relaxed: true}));

async function prepare(endpoint, name) {
    const setup = await authenticate(await openMongo(endpoint, {account: setupAccount()}), setupAccount());
    const writer = await authenticate(await openMongo(endpoint, {account: qualityWriter()}), qualityWriter());
    let entry = await catalogEntry(setup, name, diagnostic);
    if (!entry || entry.unsplittable) {
        const app = await writer.getDB(name);
        if (!(await collectionInfo(writer, name, diagnostic))) {
            await app.createCollection(diagnostic);
        }
        const collection = await app.getCollection(diagnostic);
        requireState(await collection.countDocuments({}) === 0, "The unsharded diagnostic collection must be empty");
        await collection.createIndex({route: "hashed"}, {name: "idx_diagnostic_route_hashed"});
        await admin(setup, {shardCollection: `${name}.${diagnostic}`, key: {route: "hashed"}}, "Shard the diagnostic collection");
        entry = await catalogEntry(setup, name, diagnostic);
    }
    verifyShardKey(entry, {shardKey: {route: "hashed"}}, diagnostic);
    emit({kind: "prepared", namespace: `${name}.${diagnostic}`, shardKey: entry.key});
}

async function presence(endpoint, name, run) {
    const connection = await authenticate(await openMongo(endpoint, {account: qualityReader()}), qualityReader());
    const app = await connection.getDB(name);
    const filter = {route: Number(setting("MONGO_EXPERIMENT_ROUTE")), _id: {$regex: `^${run}:`}};
    const find = {find: diagnostic, filter, projection: {_id: 1}, sort: {_id: 1}, batchSize: 10000};
    const local = await app.runCommand({...find, readConcern: {level: "local"}});
    const majority = await app.runCommand({...find, readConcern: {level: "majority"}});
    const ids = local.cursor.firstBatch.map(row => row._id);
    requireState(Number(local.cursor.id) === 0 && Number(majority.cursor.id) === 0
        && sameValues(ids, majority.cursor.firstBatch.map(row => row._id)), "Recovered local and majority reads must agree");
    const counts = {};
    for (const [collection, definition] of Object.entries(application)) {
        const dataset = await app.getCollection(collection);
        counts[collection] = await dataset.countDocuments({});
        requireState(counts[collection] === definition.count, `Unexpected application count in ${collection}`);
    }
    emit({kind: "presence", counts, ids, readConcerns: ["local", "majority"]});
}

async function selectRoute(collection) {
    for (let route = 1; route <= 100; route += 1) {
        const result = explainShards(await collection.find({route}).limit(1).explain("executionStats"));
        if (result.targetedShards === 1 && result.shards[0].shard === selectedShard) {
            return {route, routerStage: result.routerStage, targetedShards: result.targetedShards, shards: result.shards};
        }
    }
    throw failure(`No diagnostic value found for ${selectedShard}`);
}

function probeFailure(error, context) {
    const code = error?.code ?? error?.cause?.code ?? null;
    const errorType = error?.codeName ?? error?.name ?? context;
    const acknowledgementTimeout = errorType === "WriteConcernTimeout" || error?.errInfo?.wtimeout === true;
    const ambiguous = acknowledgementTimeout || context === "writeConcern" || [6, 7, 50, 64, 89, 262, 9001].includes(code)
        || ["MongoNetworkError", "MongoNetworkTimeoutError", "MongoOperationTimeoutError"].includes(errorType);
    return {code, errorType, acknowledgementTimeout, ambiguous};
}

async function recordProbe(app, route, id, type, phase, concern, pair) {
    const start = timestamp();
    const clock = process.hrtime.bigint();
    let fault;
    try {
        if (type === "read") {
            const result = await app.runCommand({find: diagnostic, filter: {route, _id: id}, limit: 1,
                singleBatch: true, readConcern: {level: timing.readConcern}, maxTimeMS: timing.maxTimeMS});
            if (result.ok !== 1 || result.cursor.firstBatch.length !== 1) {
                fault = probeFailure(result, "MissingDiagnosticAnchor");
            }
        } else {
            const result = await app.runCommand({insert: diagnostic, documents: [{_id: id, route, payload: "x".repeat(128)}],
                ordered: true, maxTimeMS: timing.maxTimeMS, writeConcern: {w: concern, j: timing.journal, wtimeout: timing.wtimeout}});
            if (result.writeConcernError) {
                fault = probeFailure(result.writeConcernError, "writeConcern");
            } else if (result.writeErrors?.length || result.ok !== 1 || result.n !== 1) {
                fault = probeFailure(result.writeErrors?.[0] ?? result, "write");
            }
        }
    } catch (error) {
        fault = probeFailure(error, "command");
    }
    const durationMs = Number(process.hrtime.bigint() - clock) / 1000000;
    const outcome = fault ? (type === "write" && fault.ambiguous ? "unknown" : "failed") : "success";
    const row = {kind: "probe", phase, pair, type, concern, id, start, end: timestamp(), durationMs,
        outcome, acknowledged: type === "write" ? outcome === "success" : null,
        errorType: fault?.errorType ?? null, code: fault?.code ?? null,
        acknowledgementTimeout: fault?.acknowledgementTimeout ?? false};
    emit(row);
    return row;
}

async function monitorMembers(views, done) {
    while (!done()) {
        const snapshots = await Promise.all(views.map(async ({host, connection}) => {
            try {
                const result = await admin(connection, {replSetGetStatus: 1}, "Read replica set status");
                const self = result.members.find(member => member.self && member.name === host);
                return {host, state: self?.stateStr ?? "UNKNOWN", term: result.term, configVersion: self?.configVersion,
                    optime: self?.optimeDate, members: result.members.map(member => ({
                        host: member.name, health: member.health, state: member.stateStr, optime: member.optimeDate,
                    }))};
            } catch (error) {
                return {host, state: "UNREACHABLE", code: error.code ?? null, errorType: error.codeName ?? error.errorType ?? error.name};
            }
        }));
        const primaries = snapshots.filter(view => view.state === "PRIMARY");
        const primary = primaries.length === 1 ? primaries[0] : null;
        const healthy = Boolean(primary && snapshots.filter(view => view.state === "SECONDARY").length === 2
            && primary.members.every(member => member.health === 1));
        const members = snapshots.map(({members: reports, optime, ...view}) => ({
            ...view, reportedMembers: reports, optime,
            lagMs: primary && optime && view.state === "SECONDARY" ? Math.max(0, primary.optime - optime) : null,
        }));
        emit({kind: "status", timestamp: timestamp(), primary: primary?.host ?? null, healthy, members});
        await delay(timing.periodMs);
    }
}

function probeId(run, phase, concern, sequence) {
    return `${run}:${phase[0]}:${concern === 1 ? "1" : "m"}:${String(sequence).padStart(6, "0")}`;
}

async function pairedWrites(app, route, run, phase, number, parallel) {
    const concerns = number % 2 ? [1, "majority"] : ["majority", 1];
    const attempt = async concern => await recordProbe(app, route, probeId(run, phase, concern, number),
        "write", phase, concern, number);
    if (parallel) {
        return await Promise.all(concerns.map(attempt));
    }
    return [await attempt(concerns[0]), await attempt(concerns[1])];
}

async function workload(app, readApp, route, run, mode, done) {
    const anchor = `${run}:anchor`;
    const inserted = await app.runCommand({insert: diagnostic, documents: [{_id: anchor, route, payload: "x".repeat(128)}],
        writeConcern: {w: "majority", j: true, wtimeout: 5000}});
    requireState(inserted.n === 1 && !inserted.writeConcernError, "The diagnostic anchor must be present");
    if (mode === "15") {
        for (let number = 1; number <= 10; number += 1) {
            const pair = await pairedWrites(app, route, run, "warmup", number, false);
            requireState(pair.every(row => row.acknowledged), "Both warmup writes must be acknowledged");
        }
        for (let number = 1; number <= 200; number += 1) {
            await pairedWrites(app, route, run, "healthy", number, false);
            await delay(5);
        }
    }
    let number = 1;
    while (!done()) {
        const phase = mode === "14" && number <= 10 ? "baseline" : "transition";
        const pair = mode === "14" ? await Promise.all([
            recordProbe(readApp, route, anchor, "read", phase, null, number),
            recordProbe(app, route, probeId(run, phase, "majority", number), "write", phase, "majority", number),
        ]) : await pairedWrites(app, route, run, phase, number, true);
        if (phase === "baseline") {
            requireState(pair.every(row => row.outcome === "success"), "Read and write baseline must be healthy");
        }
        if ((mode === "14" && number === 10) || (mode === "15" && number === 1)) {
            emit({kind: "ready", timestamp: timestamp()});
        }
        number += 1;
        await delay(timing.periodMs);
    }
}

async function observe(endpoint, name, run, mode) {
    const fs = require("node:fs");
    const writer = await authenticate(await openMongo(endpoint, {account: qualityWriter(), ...probeOptions}), qualityWriter());
    const reader = await authenticate(await openMongo(endpoint, {account: qualityReader(), ...probeOptions}), qualityReader());
    const app = await writer.getDB(name);
    const readApp = await reader.getDB(name);
    const routing = await selectRoute(await app.getCollection(diagnostic));
    const hosts = replicaHosts(selectedShard, setting("MONGO_SHARD_PORT"));
    const account = userAccount("shard_monitor", "MONGO_SHARD01_MONITOR_PASSWORD", [adminRole("clusterMonitor")]);
    const views = [];
    for (const host of hosts) {
        views.push({host, connection: await openMongo(host, {account, direct: true, ...probeOptions})});
    }
    const {config} = await admin(views[0].connection, {replSetGetConfig: 1}, "Read replica journal default");
    emit({kind: "start", timestamp: timestamp(), run, mode, routing, timing,
        majorityJournalDefault: config.writeConcernMajorityJournalDefault ?? true,
        payloadBytes: 128, healthyPairDelayMs: 5});
    let stopped = false;
    const deadline = Date.now() + 180000;
    const done = () => stopped || Date.now() >= deadline || fs.existsSync("/control/finish");
    const monitor = monitorMembers(views, done);
    try {
        await workload(app, readApp, routing.route, run, mode, done);
        requireState(fs.existsSync("/control/finish"), "The host did not complete the experiment before the deadline");
    } finally {
        stopped = true;
        await monitor;
    }
    emit({kind: "end", timestamp: timestamp()});
}

async function main() {
    try {
        requireState(setting("MONGO_CLUSTER_ISOLATED") === "1", "An isolated Compose project is required");
        const name = setting("MONGO_APP_DB");
        const endpoint = `mongos:${setting("MONGOS_PORT")}`;
        const mode = setting("MONGO_EXPERIMENT_MODE");
        if (mode === "prepare") {
            await prepare(endpoint, name);
        } else {
            const run = setting("MONGO_EXPERIMENT_RUN");
            requireState(/^[a-f0-9]{32}$/.test(run), "Invalid experiment identifier");
            if (mode === "presence") {
                await presence(endpoint, name, run);
            } else {
                requireState(["14", "15"].includes(mode), "Unknown experiment mode");
                await observe(endpoint, name, run, mode);
            }
        }
    } catch (error) {
        const detail = ["TypeError", "ReferenceError"].includes(error.name) ? error.message : null;
        emit({kind: "error", message: describe(error), detail});
        quit(1);
    }
}

main();
