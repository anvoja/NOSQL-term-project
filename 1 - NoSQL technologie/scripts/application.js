// Shared application definitions for initialization and diagnostics.
const repairOperations = ["FORMWORK_REPAIR", "REINFORCEMENT_REPAIR", "PRODUCT_REPAIR"];
const regularOperations = ["FORMWORK", "REINFORCEMENT", "CONCRETING"];
const defectCodes = {
    FORMWORK_INSPECTION: [
        "INCORRECT_DIMENSIONS", "INCORRECT_POSITION", "MISSING_INSERT", "DAMAGED_FORMWORK", "DIRTY_FORMWORK",
    ],
    REINFORCEMENT_INSPECTION: [
        "INCORRECT_POSITION", "MISSING_REINFORCEMENT", "INCORRECT_REINFORCEMENT", "INSUFFICIENT_COVER",
    ],
    FINAL_INSPECTION: [
        "INCORRECT_DIMENSIONS", "INCORRECT_POSITION", "MISSING_INSERT", "INSUFFICIENT_COVER", "SURFACE_DEFECT",
        "CRACK", "EDGE_DAMAGE", "HONEYCOMBING",
    ],
};

const positiveInt = {bsonType: "int", minimum: 1};
const optionalInt = {bsonType: ["int", "null"], minimum: 1};
const positiveDouble = {bsonType: "double", minimum: 0, exclusiveMinimum: true};
const textField = {bsonType: "string", minLength: 1};
const dateField = {bsonType: "date"};
const optionalDate = {bsonType: ["date", "null"]};
const oneOf = values => ({bsonType: "string", enum: values});
const objectShape = properties => ({
    bsonType: "object", required: Object.keys(properties), additionalProperties: false, properties,
});
const dateAfter = (later, earlier) => ({$gt: [`$${later}`, `$${earlier}`]});
const validation = (properties, ...rules) => ({
    validator: {$and: [{$jsonSchema: objectShape(properties)}, ...rules]},
    validationLevel: "strict",
    validationAction: "error",
});
const namedIndex = (name, key, options = {}) => ({name, key, ...options});
const primaryIndex = namedIndex("_id_", {_id: 1});

const application = {
    products: {
        count: 14094,
        sha256: "af363b7d8c2e96df6fa45e18c33526e60dc71d23be6be00184cf4d081d879795",
        shardKey: {_id: "hashed"},
        options: validation({
            _id: positiveInt,
            order: objectShape({id: textField, position: textField, quantity_index: positiveInt}),
            product_type: oneOf(["BEAM", "COLUMN", "PARKING_SLAB", "SLAB", "STAIR", "WALL"]),
            dimensions: objectShape({length_mm: positiveInt, width_mm: positiveInt, height_mm: positiveInt}),
            material: objectShape({
                concrete_grade: oneOf(["C30/37", "C35/45", "C40/50"]),
                concrete_volume_m3: positiveDouble, reinforcement_kg: positiveDouble,
            }),
            weight_kg: positiveDouble,
            production_location: objectShape({
                hall: oneOf(["H01", "H02", "H03"]),
                line: oneOf(["L01", "L02", "L03", "L04", "L05", "L06"]),
                table: {bsonType: "string", pattern: "^L0[1-6]-T(0[1-9]|10)$"},
            }),
            schedule: objectShape({planned_start: dateField, planned_finish: dateField, planned_dispatch: dateField}),
            demolded_at: optionalDate, completed_at: optionalDate,
            status: oneOf(["PLANNED", "IN_PROGRESS", "AWAITING_INSPECTION", "UNDER_REPAIR", "COMPLETED", "REJECTED"]),
        }, {$expr: {$and: [
            dateAfter("schedule.planned_finish", "schedule.planned_start"),
            dateAfter("schedule.planned_dispatch", "schedule.planned_finish"),
            {$or: [
                {$eq: ["$completed_at", null]},
                {$and: [{$ne: ["$demolded_at", null]}, {$gte: ["$completed_at", "$demolded_at"]}]},
            ]},
        ]}}, {$or: [
            {status: {$in: ["COMPLETED", "REJECTED"]}, completed_at: {$type: "date"}},
            {status: {$nin: ["COMPLETED", "REJECTED"]}, completed_at: null},
        ]}),
        indexes: [primaryIndex, namedIndex("idx_products_id_hashed", {_id: "hashed"})],
    },
    production_records: {
        count: 44667,
        sha256: "07d13ec03d6527a6414aa43edd616c4be9b9fad95264abcdb3e4d01d3271d1e7",
        shardKey: {product_id: "hashed"},
        options: validation({
            _id: positiveInt, product_id: positiveInt,
            operation: oneOf([...regularOperations, ...repairOperations]),
            station: textField, shift: oneOf(["MORNING", "AFTERNOON"]),
            started_at: dateField, finished_at: optionalDate,
            workers: {bsonType: "array", minItems: 1, uniqueItems: true, items: positiveInt},
            triggered_by_inspection_id: optionalInt,
        }, {$expr: {$or: [{$eq: ["$finished_at", null]}, dateAfter("finished_at", "started_at")]}}, {$or: [
            {operation: {$in: repairOperations}, triggered_by_inspection_id: {$type: "int"}},
            {operation: {$in: regularOperations}, triggered_by_inspection_id: null},
        ]}),
        indexes: [
            primaryIndex,
            namedIndex("idx_records_product_hashed", {product_id: "hashed"}),
            namedIndex("idx_records_product_operation", {product_id: 1, operation: 1}),
            namedIndex("idx_records_inspection", {triggered_by_inspection_id: 1}, {
                partialFilterExpression: {triggered_by_inspection_id: {$type: "int"}},
            }),
        ],
    },
    inspections: {
        count: 44613,
        sha256: "7c3add60f95699856b2dbc9963579e2806e17285f56687fda81c51765bd32914",
        shardKey: {product_id: "hashed"},
        options: validation({
            _id: positiveInt, product_id: positiveInt, production_record_id: positiveInt,
            inspection_type: oneOf(Object.keys(defectCodes)), inspected_at: dateField,
            inspector_id: positiveInt, result: oneOf(["PASSED", "FAILED", "REJECTED"]), attempt: positiveInt,
            defects: {
                bsonType: "array",
                items: objectShape({
                    code: oneOf([...new Set(Object.values(defectCodes).flat())]),
                    severity: oneOf(["MINOR", "MAJOR", "CRITICAL"]), repairable: {bsonType: "bool"},
                }),
            },
        }, {$or: [
            {result: "PASSED", defects: {$size: 0}},
            {result: "FAILED", "defects.0": {$exists: true}},
            {result: "REJECTED", inspection_type: "FINAL_INSPECTION", "defects.0": {$exists: true}},
        ]}, {$or: Object.entries(defectCodes).map(([inspection_type, codes]) => ({
            inspection_type, defects: {$not: {$elemMatch: {code: {$nin: codes}}}},
        }))}),
        indexes: [
            primaryIndex,
            namedIndex("idx_inspections_product_hashed", {product_id: "hashed"}),
            namedIndex("idx_inspections_product_type_attempt", {product_id: 1, inspection_type: 1, attempt: 1}),
        ],
    },
};

const sameObject = require("node:util").isDeepStrictEqual;
const plainObject = value => EJSON.serialize(value, {relaxed: true});
const sameDocument = (left, right) => sameObject(plainObject(left), plainObject(right));

function sameIndexKey(left, right) {
    return left && sameObject(Object.keys(left), Object.keys(right)) && sameDocument(left, right);
}

function matchIndex(actual, expected) {
    return sameIndexKey(actual.key, expected.key)
        && sameDocument(actual.partialFilterExpression ?? null, expected.partialFilterExpression ?? null)
        && !actual.sparse && !actual.hidden && (!actual.unique || expected.name === "_id_")
        && actual.expireAfterSeconds === undefined && (actual.collation?.locale ?? "simple") === "simple";
}

function verifyValidator(options, expected, name) {
    requireState(options && sameDocument(options.validator, expected.validator)
        && options.validationLevel === expected.validationLevel && options.validationAction === expected.validationAction
        && (options.collation?.locale ?? "simple") === "simple",
    `Incompatible collection validator, validation settings, or collation for ${name}`);
}

async function collectionInfo(connection, database, name) {
    const result = await command(connection, database, {
        listCollections: 1, filter: {name}, cursor: {batchSize: 1},
    }, `Read collection options for ${name}`);
    const item = result.cursor.firstBatch[0];
    requireState(!item || item.type === "collection", `Unexpected collection type for ${name}`);
    return item;
}

async function getIndexes(connection, database, name) {
    return (await command(connection, database, {listIndexes: name}, `Read indexes for ${name}`)).cursor.firstBatch;
}

async function catalogEntry(connection, database, name) {
    const result = await command(connection, "config", {
        find: "collections", filter: {_id: `${database}.${name}`}, singleBatch: true,
    }, `Read sharding catalog for ${name}`);
    return result.cursor.firstBatch[0];
}

async function collectionChunks(connection, entry, name) {
    const result = await command(connection, "config", {
        find: "chunks", filter: {uuid: entry.uuid}, sort: {min: 1}, batchSize: 100,
    }, `Read chunk boundaries for ${name}`);
    const chunks = result.cursor.firstBatch;
    let cursor = result.cursor.id;
    while (Number(cursor) !== 0) {
        const batch = await command(connection, "config", {getMore: cursor, collection: "chunks"},
            `Continue reading chunks for ${name}`);
        chunks.push(...batch.cursor.nextBatch);
        cursor = batch.cursor.id;
    }
    return chunks;
}

function verifyShardKey(entry, definition, name) {
    requireState(entry && !entry.unsplittable && !entry.unique && sameIndexKey(entry.key, definition.shardKey),
        `Incompatible shard key or uniqueness setting for ${name}`);
}

function reportChunks(name, chunks) {
    const owners = shardNames.map(shard => `${shard}=${chunks.filter(chunk => chunk.shard === shard).length}`);
    print(`${name}: ${chunks.length} chunks (${owners.join(", ")})`);
}

function setupAccount() {
    return userAccount("cluster_setup", "MONGO_CLUSTER_SETUP_PASSWORD",
        [adminRole("userAdminAnyDatabase"), adminRole("clusterManager")]);
}

function analysisAccount() {
    return userAccount("quality_analyst", "MONGO_QUALITY_ANALYST_PASSWORD",
        [{role: "quality_shard_analysis", db: setting("MONGO_APP_DB")}]);
}
