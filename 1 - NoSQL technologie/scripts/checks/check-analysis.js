load("/scripts/mongo.js");
load("/scripts/application.js");

async function checkShardKeyAnalysis() {
    const router = `mongos:${setting("MONGOS_PORT")}`;
    const database = setting("MONGO_APP_DB");
    const account = analysisAccount();
    const connection = await openMongo(router, {account, socketTimeoutMS: 120000});
    await authenticate(connection, account);
    // Run in admin with privileges scoped to the collection in the request.
    // The full snapshot supports key characteristics without query sampling.
    for (const [name, definition] of Object.entries(application)) {
        const result = await admin(connection, {
            analyzeShardKey: `${database}.${name}`, key: definition.shardKey,
            keyCharacteristics: true, readWriteDistribution: false, sampleRate: 1,
        }, `Analyze shard key for ${name}`);
        const metrics = result.keyCharacteristics;
        requireState(metrics?.monotonicity?.type && metrics.numDocsSampled
            && metrics.numDistinctValues && Array.isArray(metrics.mostCommonValues),
        `Shard key characteristics are unavailable for ${name}`);
        print(`${name} ${JSON.stringify(definition.shardKey)}:`);
        printjson(metrics);
    }
}

async function main() {
    try {
        await checkShardKeyAnalysis();
    } catch (error) {
        print(describe(error));
        quit(1);
    }
}

main();
