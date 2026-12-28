load("/scripts/mongo.js");
load("/scripts/application.js");
load("/scripts/init/data-source.js");

const bsonInt = value => EJSON.deserialize({$numberInt: String(value)}, {relaxed: false});
const bsonDouble = value => EJSON.deserialize({$numberDouble: String(value)}, {relaxed: false});

async function validationTests() {
    const database = setting("MONGO_APP_DB");
    const account = qualityWriter();
    const writer = await openMongo(`mongos:${setting("MONGOS_PORT")}`, {account});
    await authenticate(writer, account);
    const app = await writer.getDB(database);
    const testCases = {
        products: [
            ["negative weight", document => { document.weight_kg = bsonDouble(-1); }],
            ["missing required field", document => { delete document.weight_kg; }],
            ["invalid product type", document => { document.product_type = "INVALID"; }],
            ["weight encoded as BSON int", document => { document.weight_kg = bsonInt(1500); }],
        ],
        production_records: [
            ["empty workers", document => { document.workers = []; }],
            ["duplicate workers", document => { document.workers = [bsonInt(1), bsonInt(1)]; }],
            ["zero operation duration", document => { document.finished_at = document.started_at; }],
        ],
        inspections: [
            ["invalid result", document => { document.result = "INVALID"; }],
            ["PASSED with defects", document => {
                document.result = "PASSED";
                document.defects = [{code: "MISSING_INSERT", severity: "MINOR", repairable: true}];
            }],
            ["FAILED without defects", document => { document.result = "FAILED"; document.defects = []; }],
        ],
    };

    for (const [name, cases] of Object.entries(testCases)) {
        const definition = application[name];
        const source = sourceRows(name, definition);
        const record = (await source.next()).value;
        await source.return();
        const temporaryName = `_validation_${name}_${new ObjectId().toString()}`;
        await app.createCollection(temporaryName, definition.options);
        try {
            const sample = name === "products"
                ? {...record, weight_kg: bsonDouble(1500)}
                : record;
            const insert = async (document, stage) => await command(writer, database, {
                insert: temporaryName, documents: [document], writeConcern: {w: "majority", wtimeout: 10000},
            }, stage);
            const valid = await insert(sample, `Insert valid probe for ${name}`);
            requireState(valid.n === 1 && !valid.writeErrors?.length, `Valid probe failed for ${name}`);
            print(`${name}: valid document accepted.`);
            if (name === "products") {
                const temporary = await app.getCollection(temporaryName);
                const [types] = await temporary.aggregate([{$project: {
                    idType: {$type: "$_id"}, weightType: {$type: "$weight_kg"},
                    volumeType: {$type: "$material.concrete_volume_m3"},
                    dateType: {$type: "$schedule.planned_start"},
                }}]).toArray();
                requireState(types.idType === "int" && types.weightType === "double"
                    && types.volumeType === "double" && types.dateType === "date", "Unexpected BSON types in the saved probe");
                print("BSON $type: _id=int, whole-valued weight=double, volume=double, planned_start=date.");
            }
            for (const [index, [description, mutate]] of cases.entries()) {
                const invalid = {...sample, _id: bsonInt(1000000 + index)};
                mutate(invalid);
                const result = await insert(invalid, `Insert invalid probe for ${name}: ${description}`);
                requireState(result.n === 0 && result.writeErrors?.length === 1 && result.writeErrors[0].code === 121,
                    `Expected DocumentValidationFailure (121) for ${name}: ${description}; received ${result.writeErrors?.[0]?.code ?? "success"}`);
                print(`${name}: ${description} rejected with code 121.`);
            }
        } finally {
            await command(writer, database, {drop: temporaryName, writeConcern: {w: "majority", wtimeout: 10000}},
                `Remove the temporary collection created by this validation test: ${temporaryName}`);
        }
    }
}

async function main() {
    try {
        await validationTests();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
