load("/scripts/mongo.js");
load("/scripts/application.js");
load("/scripts/checks/cluster-routing.js");

async function runDistribution() {
    const endpoint = `mongos:${setting("MONGOS_PORT")}`;
    const name = setting("MONGO_APP_DB");
    const monitor = await authenticate(await openMongo(endpoint, {account: clusterMonitor()}), clusterMonitor());
    const reader = await authenticate(await openMongo(endpoint, {account: qualityReader()}), qualityReader());
    requireState((await hello(reader, endpoint)).msg === "isdbgrid", "Expected mongos");
    const app = await reader.getDB(name);
    const monitorApp = await monitor.getDB(name);
    const adminDb = await monitor.getDB("admin");
    const owned = await adminDb.aggregate([{$shardedDataDistribution: {}},
        {$match: {ns: {$in: Object.keys(application).map(key => `${name}.${key}`)}}}]).toArray();
    const collections = {};
    for (const [key, definition] of Object.entries(application)) {
        const collection = await app.getCollection(key);
        const monitoring = await monitorApp.getCollection(key);
        const count = await collection.countDocuments({});
        const entry = await catalogEntry(monitor, name, key);
        verifyShardKey(entry, definition, key);
        const chunks = [];
        for (const chunk of await collectionChunks(monitor, entry, key)) {
            const min = JSON.parse(EJSON.stringify(chunk.min, {relaxed: false}));
            const max = JSON.parse(EJSON.stringify(chunk.max, {relaxed: false}));
            chunks.push({shard: chunk.shard, min, max});
        }
        const ownedCollection = owned.find(item => item.ns === `${name}.${key}`);
        requireState(ownedCollection, `Missing physical distribution for ${key}`);
        const placement = ownedCollection.shards;
        requireState(count === definition.count && sameValues(placement.map(item => item.shardName), shardNames)
            && placement.reduce((sum, item) => sum + Number(item.numOwnedDocuments), 0) === count,
        `Unexpected owned or logical count for ${key}`);
        const shards = [];
        for (const shard of shardNames) {
            const item = placement.find(candidate => candidate.shardName === shard);
            const ownedDocuments = Number(item.numOwnedDocuments);
            const percent = 100 * ownedDocuments / count;
            shards.push({shard, ownedDocuments, percent, deviationPercentagePoints: percent - 100 / 3,
                ownedBytes: item.ownedSizeBytes, orphanDocuments: item.numOrphanedDocs,
                orphanBytes: item.orphanedSizeBytes, chunks: chunks.filter(chunk => chunk.shard === shard).length});
        }
        collections[key] = {shardKey: entry.key, logicalDocuments: count, shards, chunks,
            shellDistribution: await monitoring.getShardDistribution()};
    }
    db = adminDb;
    const status = await sh.status(true);
    const inspections = await app.getCollection("inspections");
    const sample = await inspections.find({}, {product_id: 1, _id: 0}).sort({_id: 1}).limit(1).toArray();
    requireState(sample.length === 1, "An existing inspection is required");
    const equalFilter = {product_id: sample[0].product_id};
    const typeFilter = {inspection_type: "FINAL_INSPECTION"};
    const equal = explainShards(await inspections.find(equalFilter).explain("executionStats"));
    const typeOnly = explainShards(await inspections.find(typeFilter).explain("executionStats"));
    requireState(equal.nReturned > 0 && equal.targetedShards === 1 && typeOnly.nReturned > 0
        && typeOnly.targetedShards === shardNames.length, "Unexpected query routing");
    const defaults = await admin(monitor, {getDefaultRWConcern: 1}, "Read cluster read/write defaults");
    const version = (await admin(monitor, {buildInfo: 1}, "Verify MongoDB version")).version;
    requireState(version === "9.0.9", `Unexpected MongoDB version ${version}`);
    print(EJSON.stringify({query: 13, version, collections, shellStatus: status,
        routing: {equalityFilter: equalFilter, typeFilter, equal, typeOnly},
        defaults: {defaultReadConcern: defaults.defaultReadConcern, defaultReadConcernSource: defaults.defaultReadConcernSource,
            defaultWriteConcern: defaults.defaultWriteConcern, defaultWriteConcernSource: defaults.defaultWriteConcernSource,
            readPreference: reader.getReadPrefMode() ?? "primary"}}, {relaxed: true}));
}

async function main() {
    try {
        await runDistribution();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
