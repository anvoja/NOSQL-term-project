function printDistribution(rows) {
    const header = ["Collection", "Shard", "Owned", "Owned bytes", "Orphans", "Orphan bytes", "Chunks"];
    const values = rows.map(row => row.map(String));
    const widths = header.map((label, index) => Math.max(label.length, ...values.map(row => row[index].length)));
    for (const row of [header, ...values]) {
        print(row.map((cell, index) => (index < 2 ? cell.padEnd(widths[index]) : cell.padStart(widths[index]))).join("  "));
    }
}

async function checkApplication(router, monitor) {
    const database = setting("MONGO_APP_DB");
    const account = qualityReader();
    const reader = await openMongo(router, {account, socketTimeoutMS: 120000});
    await authenticate(reader, account);
    const app = await reader.getDB(database);
    const adminDb = await monitor.getDB("admin");
    const distribution = await adminDb.aggregate([
        {$shardedDataDistribution: {}},
        {$match: {ns: {$in: Object.keys(application).map(name => `${database}.${name}`)}}},
    ]).toArray();
    const summary = [];
    for (const [name, definition] of Object.entries(application)) {
        const collection = await app.getCollection(name);
        const count = await collection.countDocuments({});
        print(`${name}: expected=${definition.count}, logical=${count}`);
        requireState(count === definition.count, `Unexpected logical document count for ${name}`);
        const info = await collectionInfo(reader, database, name);
        verifyValidator(info?.options, definition.options, name);
        const indexes = await getIndexes(reader, database, name);
        requireState(definition.indexes.every(index => indexes.some(item =>
            item.name === index.name && matchIndex(item, index))), `Missing or incompatible index for ${name}`);
        print(`${name}: validator strict/error, indexes ${indexes.map(index => index.name).join(", ")}`);

        const entry = await catalogEntry(monitor, database, name);
        verifyShardKey(entry, definition, name);
        const chunks = await collectionChunks(monitor, entry, name);
        print(`${name}: shard key ${JSON.stringify(entry.key)}`);
        reportChunks(name, chunks);
        for (const chunk of chunks) {
            print(`  ${chunk.shard} ${EJSON.stringify(chunk.min, {relaxed: false})} → ${EJSON.stringify(chunk.max, {relaxed: false})}`);
        }
        const placement = distribution.find(item => item.ns === `${database}.${name}`)?.shards;
        requireState(placement && sameValues(placement.map(item => item.shardName), shardNames),
            `Unexpected set of data owners for ${name}`);
        for (const shard of shardNames) {
            const chunkCount = chunks.filter(chunk => chunk.shard === shard).length;
            const stats = placement.find(item => item.shardName === shard);
            requireState(chunkCount > 0 && Number(stats.numOwnedDocuments) > 0,
                `No chunks or owned documents for ${name} on ${shard}`);
            summary.push([name, shard, stats.numOwnedDocuments, stats.ownedSizeBytes,
                stats.numOrphanedDocs, stats.orphanedSizeBytes, chunkCount]);
        }
        requireState(placement.reduce((sum, item) => sum + Number(item.numOwnedDocuments), 0) === count,
            `Logical count and owned document count differ for ${name}`);
    }
    print("Physical distribution from $shardedDataDistribution (primary data, not replica copies):");
    printDistribution(summary);

    const monitoringApp = await monitor.getDB(database);
    for (const name of Object.keys(application)) {
        const collection = await monitoringApp.getCollection(name);
        print(`getShardDistribution() for ${database}.${name}:`);
        const report = await collection.getShardDistribution();
        if (report !== undefined) {
            print(report);
        }
    }
    // Shell helpers use the active database for their cluster connection.
    db = adminDb;
    const status = await sh.status(true);
    if (status !== undefined) {
        print(status);
    }

    const inspections = await app.getCollection("inspections");
    const july = await inspections.countDocuments({
        inspection_type: "FINAL_INSPECTION",
        inspected_at: {$gte: new Date("2025-06-30T22:00:00Z"), $lt: new Date("2025-07-31T22:00:00Z")},
    });
    print(`FINAL_INSPECTION, July 2025 in Europe/Prague: ${july} (expected 1305)`);
    requireState(july === 1305, "July sanity check failed");
    print("Application collections, validation, indexes and distribution verified.");
}
