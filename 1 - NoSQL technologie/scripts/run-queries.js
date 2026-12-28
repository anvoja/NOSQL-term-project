load("/scripts/mongo.js");

async function runQueries() {
    const fs = require("node:fs");
    const mode = process.env.MONGO_QUERY_MODE ?? "read";
    requireState(mode === "read" || mode === "index", "Use MONGO_QUERY_MODE=read or index");
    requireState(mode !== "index" || process.env.MONGO_QUERY_ISOLATED === "1",
        "Index experiment requires explicit confirmation of an isolated project");
    const account = mode === "index" ? qualityWriter() : qualityReader();
    const endpoint = `mongos:${setting("MONGOS_PORT")}`;
    const connection = await openMongo(endpoint, {account, socketTimeoutMS: 300000});
    await authenticate(connection, account);
    requireState((await hello(connection, endpoint)).msg === "isdbgrid", "The endpoint must be mongos");
    requireState(setting("MONGO_APP_DB") === "precast_quality", "Use the precast_quality application database");
    db = await connection.getDB("precast_quality");

    const source = fs.readFileSync("/queries.txt", "utf8");
    const blocks = [...source.matchAll(/^\/\/ BEGIN QUERY (\d{2})\r?\n([\s\S]*?)^\/\/ END QUERY \1\s*$/gm)];
    const expected = mode === "index" ? [12] : Array.from({length: 11}, (_, index) => index + 1);
    const selected = blocks.filter(block => expected.includes(Number(block[1])));
    requireState(selected.length === expected.length && selected.every((block, index) => Number(block[1]) === expected[index]),
        "Missing or out-of-order query blocks in queries.txt");
    const directory = fs.mkdtempSync("/tmp/precast-queries-");
    const path = `${directory}/examples.js`;
    try {
        fs.writeFileSync(path, selected.map(block => block[2]).join("\n"));
        await load(path);
    } catch (error) {
        const detail = ["ReferenceError", "TypeError", "SyntaxError"].includes(error.name) ? `: ${error.message}` : "";
        throw failure(`Execute ${mode} query blocks${detail}`, error);
    } finally {
        fs.rmSync(directory, {recursive: true, force: true});
    }
}

async function main() {
    try {
        await runQueries();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
