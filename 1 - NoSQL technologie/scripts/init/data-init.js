load("/scripts/mongo.js");
load("/scripts/application.js");
load("/scripts/init/create-users.js");
load("/scripts/init/data-source.js");

async function ensureCollection(writer, database, name, definition) {
    let item = await collectionInfo(writer, database, name);
    if (!item) {
        const app = await writer.getDB(database);
        try {
            await app.createCollection(name, definition.options);
        } catch (error) {
            if (error.code !== 48 && error.codeName !== "NamespaceExists") {
                throw failure(`Create validated collection ${name}`, error);
            }
        }
        item = await collectionInfo(writer, database, name);
    }
    verifyValidator(item?.options, definition.options, name);
}

async function ensureIndexes(writer, database, name, definition) {
    const existing = await getIndexes(writer, database, name);
    const missing = [];
    for (const index of definition.indexes) {
        const actual = existing.find(item => item.name === index.name);
        if (actual) {
            requireState(matchIndex(actual, index), `Incompatible index ${name}.${index.name}`);
        } else {
            requireState(index.name !== "_id_" && !existing.some(item => sameIndexKey(item.key, index.key)),
                `Unexpected index name or missing default index for ${name}.${index.name}`);
            missing.push(index);
        }
    }
    if (missing.length) {
        await command(writer, database, {createIndexes: name, indexes: missing}, `Create indexes for ${name}`);
    }
    const installed = await getIndexes(writer, database, name);
    requireState(definition.indexes.every(index =>
        installed.some(item => item.name === index.name && matchIndex(item, index))),
    `Required indexes are missing for ${name}`);
}

async function ensureSharding(setup, writer, database, name, definition) {
    let entry = await catalogEntry(setup, database, name);
    const fresh = !entry || entry.unsplittable;
    if (fresh) {
        const result = await command(writer, database, {find: name, limit: 1, singleBatch: true},
            `Verify ${name} is empty before sharding`);
        requireState(result.cursor.firstBatch.length === 0, `Refusing to shard retained, nonempty collection ${name}`);
        const request = {shardCollection: `${database}.${name}`, key: definition.shardKey};
        // Recent versions pre-split a single-field hashed key by default. Some
        // versions reject the former numInitialChunks field explicitly.
        try {
            await admin(setup, {...request, numInitialChunks: 6}, `Shard ${name} with six requested chunks`);
        } catch (error) {
            if (error.codeName !== "IDLUnknownField" && error.code !== 40415) {
                throw error;
            }
            print(`${name}: numInitialChunks unsupported; request default hashed pre-splitting.`);
            await admin(setup, request, `Shard ${name} with default hashed pre-splitting`);
        }
        entry = await catalogEntry(setup, database, name);
    }
    verifyShardKey(entry, definition, name);
    const chunks = await collectionChunks(setup, entry, name);
    requireState(shardNames.every(shard => chunks.some(chunk => chunk.shard === shard)),
        `Expected chunks on all three shards before import for ${name}`);
    print(fresh ? "Initial placement before import:" : "Retained placement before import:");
    reportChunks(name, chunks);
    for (const chunk of chunks) {
        print(`  ${chunk.shard} ${EJSON.stringify(chunk.min, {relaxed: false})} → ${EJSON.stringify(chunk.max, {relaxed: false})}`);
    }
}

async function verifyRetainedData(connection, database, name, definition, batchSize, complete) {
    const invalid = await command(connection, database, {
        find: name, filter: {$nor: [definition.options.validator]}, projection: {_id: 1}, limit: 1, singleBatch: true,
    }, `Check retained BSON types and schema in ${name}`);
    requireState(invalid.cursor.firstBatch.length === 0,
        `Retained document violates the schema in ${name}: _id=${invalid.cursor.firstBatch[0]?._id}`);

    const app = await connection.getDB(database);
    const collection = await app.getCollection(name);
    const cursor = await collection.find().sort({_id: 1}).batchSize(batchSize);
    const verified = new Set();
    try {
        let current = await cursor.hasNext() ? await cursor.next() : null;
        for await (const expected of sourceRows(name, definition)) {
            const id = Number(expected._id);
            if (current && Number(current._id) <= id) {
                requireState(Number(current._id) === id && sameDocument(current, expected),
                    `Retained document conflicts with ${name}.json: stored _id=${current._id}, source _id=${id}`);
                verified.add(id);
                current = await cursor.hasNext() ? await cursor.next() : null;
                requireState(!current || Number(current._id) !== id, `Duplicate destination _id=${id} in ${name} across shards`);
            } else {
                requireState(!complete, `Missing ${name} document after import: _id=${id}`);
            }
        }
        requireState(!current, `Unexpected destination _id=${current?._id} in ${name}`);
    } finally {
        await cursor.close();
    }
    return verified;
}

async function importCollection(connection, database, name, definition, batchSize, verified) {
    const app = await connection.getDB(database);
    const collection = await app.getCollection(name);
    const counters = {imported: 0, matched: 0, skipped: 0};
    let batch = [];
    async function flush() {
        let result;
        try {
            result = await collection.bulkWrite(batch, {
                ordered: true, writeConcern: {w: "majority", wtimeoutMS: 15000},
            });
        } catch (error) {
            throw failure(`Import ${name} at source _id=${batch[0].updateOne.filter._id}`, error);
        }
        requireState(result.modifiedCount === 0 && result.matchedCount + result.upsertedCount === batch.length,
            `Unexpected bulk-write result for ${name}`);
        counters.imported += result.upsertedCount;
        counters.matched += result.matchedCount;
        batch = [];
    }
    for await (const document of sourceRows(name, definition)) {
        if (verified.has(Number(document._id))) {
            counters.skipped += 1;
            continue;
        }
        const filter = name === "products"
            ? {_id: document._id}
            : {_id: document._id, product_id: document.product_id};
        batch.push({updateOne: {filter, update: {$setOnInsert: document}, upsert: true}});
        if (batch.length === batchSize) {
            await flush();
        }
    }
    if (batch.length) {
        await flush();
    }
    print(`${name}: imported=${counters.imported}, matched=${counters.matched}, skipped=${counters.skipped}`);
}

async function ensureAnalysisAccount(setup, endpoint, database, account) {
    const role = account.roles[0].role;
    const privileges = Object.keys(application).map(collection => ({
        resource: {db: database, collection}, actions: ["analyzeShardKey", "find"],
    }));
    const lookup = {rolesInfo: role, showPrivileges: true};
    let {roles} = await command(setup, database, lookup, "Read shard-analysis role");
    if (!roles.length) {
        await command(setup, database, {
            createRole: role, privileges, roles: [], writeConcern: {w: "majority", wtimeout: 15000},
        }, "Create scoped shard-analysis role");
        ({roles} = await command(setup, database, lookup, "Verify shard-analysis role"));
    }
    const permissionKeys = list => list.flatMap(({resource, actions}) =>
        actions.map(action => JSON.stringify([resource, action])));
    requireState(roles.length === 1 && roles[0].roles.length === 0
        && sameValues(permissionKeys(roles[0].privileges), permissionKeys(privileges)),
    "Incompatible privileges for the shard-analysis role");
    await ensureUser(setup, endpoint, account);
}

async function initApplication() {
    const start = Date.now();
    const endpoint = `mongos:${setting("MONGOS_PORT")}`;
    const database = setting("MONGO_APP_DB");
    const batchSize = Number(setting("MONGO_IMPORT_BATCH_SIZE"));
    requireState(Number.isInteger(batchSize) && batchSize >= 1 && batchSize <= 5000,
        "MONGO_IMPORT_BATCH_SIZE must be an integer from 1 to 5000");
    await verifySourceFiles();
    const setup = await openAdmin(endpoint, setupAccount(), {socketTimeoutMS: 120000});
    const writer = await openAdmin(endpoint, qualityWriter(), {socketTimeoutMS: 120000});
    const registry = await admin(setup, {listShards: 1}, "Read registered shards before data initialization");
    verifyShardList(registry.shards, setting("MONGO_SHARD_PORT"));

    for (const [name, definition] of Object.entries(application)) {
        await ensureCollection(writer, database, name, definition);
        const entry = await catalogEntry(setup, database, name);
        if (entry && !entry.unsplittable) {
            verifyShardKey(entry, definition, name);
        }
        await ensureIndexes(writer, database, name, definition);
        await ensureSharding(setup, writer, database, name, definition);
    }
    await ensureAnalysisAccount(setup, endpoint, database, analysisAccount());

    const before = {};
    for (const [name, definition] of Object.entries(application)) {
        before[name] = await verifyRetainedData(writer, database, name, definition, batchSize, false);
    }
    const importStart = Date.now();
    for (const [name, definition] of Object.entries(application)) {
        await importCollection(writer, database, name, definition, batchSize, before[name]);
    }
    print(`Upserts and source streaming: ${((Date.now() - importStart) / 1000).toFixed(2)}s.`);
    for (const [name, definition] of Object.entries(application)) {
        before[name].clear();
        await verifyRetainedData(writer, database, name, definition, batchSize, true);
    }
    print(`Application validated and initialized in ${((Date.now() - start) / 1000).toFixed(2)}s.`);
}

async function main() {
    try {
        await initApplication();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
