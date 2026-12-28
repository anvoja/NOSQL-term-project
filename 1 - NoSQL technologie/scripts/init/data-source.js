const dataFiles = require("node:fs");
const linesOf = require("node:readline");
const pathForData = require("node:path");
const {createHash} = require("node:crypto");

function dataPath(name) {
    return pathForData.join(setting("MONGO_DATA_PATH"), `${name}.json`);
}

async function verifySourceFiles() {
    for (const [name, definition] of Object.entries(application)) {
        const digest = createHash("sha256");
        try {
            for await (const bytes of dataFiles.createReadStream(dataPath(name))) {
                digest.update(bytes);
            }
        } catch (error) {
            throw failure(`Read source file ${name}.json`, error);
        }
        requireState(digest.digest("hex") === definition.sha256,
            `Source checksum differs for ${name}.json; use the independently validated dataset`);
    }
    print("Source SHA-256 verified for all three datasets.");
}

function encodeNumbers(value, shape) {
    if (value === null) {
        return null;
    }
    if (shape.properties) {
        return Object.fromEntries(Object.entries(value).map(([field, item]) =>
            [field, encodeNumbers(item, shape.properties[field])]));
    }
    if (shape.items) {
        return value.map(item => encodeNumbers(item, shape.items));
    }
    if (shape.bsonType === "int" || shape.bsonType.includes("int")) {
        if (!Number.isInteger(value) || value < -2147483648 || value > 2147483647) {
            throw new RangeError("Invalid int32");
        }
        return {$numberInt: String(value)};
    }
    if (shape.bsonType === "double") {
        if (!Number.isFinite(value)) {
            throw new RangeError("Invalid double");
        }
        return {$numberDouble: String(value)};
    }
    return value;
}

async function* sourceRows(name, definition) {
    const input = dataFiles.createReadStream(dataPath(name), {encoding: "utf8"});
    const lines = linesOf.createInterface({input, crlfDelay: Infinity});
    const shape = definition.options.validator.$and[0].$jsonSchema;
    let lineNumber = 0;
    try {
        for await (const line of lines) {
            lineNumber += 1;
            let raw;
            let document;
            try {
                raw = JSON.parse(line);
                document = EJSON.deserialize(encodeNumbers(raw, shape), {relaxed: false});
            } catch (error) {
                throw failure(`Parse ${name}.json at line ${lineNumber}`, error);
            }
            requireState(raw._id === lineNumber, `Unexpected source identifier in ${name}.json at line ${lineNumber}`);
            yield document;
        }
    } finally {
        lines.close();
        input.destroy();
    }
    requireState(lineNumber === definition.count, `Unexpected source count in ${name}.json: ${lineNumber}`);
}
