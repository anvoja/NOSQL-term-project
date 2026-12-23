async function checkSecurity(endpoint, routerMonitor) {
    const anonymous = await openMongo(endpoint);
    const appDatabase = setting("MONGO_APP_DB");
    const findProbe = {find: "products", filter: {_id: -1}, limit: 1, singleBatch: true};
    // Explain checks the authorization for an update without executing it.
    const updateProbe = {
        explain: {
            update: "products",
            updates: [{q: {_id: -1}, u: {$set: {verification_probe: true}}, upsert: false, multi: false}],
        },
        verbosity: "queryPlanner",
    };
    await requireUnauthorized(
        async () => await command(anonymous, appDatabase, findProbe, "Try application read without credentials"),
        "Anonymous application read");
    await requireUnauthorized(
        async () => await admin(anonymous, {listShards: 1}, "Try listShards without credentials"),
        "Anonymous cluster administration");

    const monitor = await openMongo(endpoint, {account: routerMonitor});
    await authenticate(monitor, routerMonitor);
    await requireUnauthorized(
        async () => await command(monitor, appDatabase, updateProbe, "Try writing as cluster_monitor"),
        "Monitoring account application write");

    const [writerAccount, readerAccount] = appAccounts();
    const writer = await openMongo(endpoint, {account: writerAccount});
    await authenticate(writer, writerAccount);
    await command(writer, appDatabase, findProbe, "Read as quality_writer");
    await command(writer, appDatabase, updateProbe, "Explain update as quality_writer");
    await requireUnauthorized(async () => await admin(writer, {listShards: 1}, "Try listShards as quality_writer"),
        "Writer cluster administration");

    const reader = await openMongo(endpoint, {account: readerAccount});
    await authenticate(reader, readerAccount);
    await command(reader, appDatabase, findProbe, "Read as quality_reader");
    await requireUnauthorized(async () => await command(reader, appDatabase, updateProbe, "Try writing as quality_reader"),
        "Reader application write");
    print("Security: authentication, scoped read/write permissions and denied operations verified.");
}
