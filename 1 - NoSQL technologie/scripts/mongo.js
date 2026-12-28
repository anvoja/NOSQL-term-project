const shardNames = ["shard01", "shard02", "shard03"];

function setting(name) {
    const value = process.env[name];
    if (!value) {
        throw failure(`Missing environment variable ${name}`);
    }
    return value;
}

function failure(stage, error) {
    const safeError = new Error(stage);
    safeError.safeMessage = stage;
    safeError.code = error?.code ?? error?.cause?.code;
    safeError.codeName = error?.codeName ?? error?.cause?.codeName;
    safeError.errorType = error?.errorType ?? error?.name;
    return safeError;
}

function describe(error) {
    const status = error.codeName ?? error.code ?? error.errorType ?? error.name;
    // Report script locations without printing a driver error or connection string.
    const stack = typeof error.stack === "string" ? error.stack : "";
    const location = /(?:\/scripts\/[\w/.-]+\.js|evalmachine\.<anonymous>|<anonymous>):\d+:\d+/.exec(stack)?.[0];
    return [error.safeMessage ?? "Unexpected mongosh error", status, location]
        .filter(value => value !== undefined)
        .join(" | ");
}

function requireState(condition, description) {
    if (!condition) {
        throw failure(description);
    }
}

function sameValues(left, right) {
    if (!Array.isArray(left) || !Array.isArray(right) || left.length !== right.length) {
        return false;
    }
    const expected = [...right].sort();
    return [...left].sort().every((value, index) => value === expected[index]);
}

function replicaHosts(name, port) {
    const prefix = name === "csrs" ? "cfg" : name;
    return [1, 2, 3].map(index => `${prefix}-${index}:${port}`);
}

function userAccount(user, passwordVariable, roles) {
    return {user, password: setting(passwordVariable), roles};
}

function qualityWriter() {
    return userAccount("quality_writer", "MONGO_QUALITY_WRITER_PASSWORD",
        [{role: "readWrite", db: setting("MONGO_APP_DB")}]);
}

function qualityReader() {
    return userAccount("quality_reader", "MONGO_QUALITY_READER_PASSWORD",
        [{role: "read", db: setting("MONGO_APP_DB")}]);
}

function appAccounts() {
    return [qualityWriter(), qualityReader()];
}

function adminRole(role) {
    return {role, db: "admin"};
}

async function openMongo(hosts, {account, direct = false, replicaSet, socketTimeoutMS = 12000, clientOptions = {}} = {}) {
    const options = {
        authSource: "admin", connectTimeoutMS: 2500, serverSelectionTimeoutMS: 3500,
        socketTimeoutMS, maxPoolSize: 2, ...clientOptions,
    };
    if (direct) {
        options.directConnection = true;
    }
    if (replicaSet) {
        options.replicaSet = replicaSet;
    }
    const identity = account
        ? `${encodeURIComponent(account.user)}:${encodeURIComponent(account.password)}@`
        : "";
    try {
        const query = Object.entries(options).map(([key, value]) => `${key}=${encodeURIComponent(value)}`).join("&");
        return await new Mongo(`mongodb://${identity}${hosts}/admin?${query}`);
    } catch (error) {
        throw failure(`Connect to ${hosts}${account ? ` as ${account.user}` : ""}`, error);
    }
}

async function command(connection, database, document, stage) {
    try {
        const target = await connection.getDB(database);
        const result = await target.runCommand(document);
        if (result.ok !== 1 || result.writeConcernError) {
            throw failure(stage, result.writeConcernError ?? result);
        }
        return result;
    } catch (error) {
        throw failure(stage, error);
    }
}

async function admin(connection, document, stage) {
    return await command(connection, "admin", document, stage);
}

function isAuthenticationFailure(error) {
    return error.code === 18 || error.codeName === "AuthenticationFailed";
}

function isTransient(error) {
    return [6, 7, 50, 64, 89, 91, 94, 189, 262, 9001, 10107, 11600, 11601, 11602, 13435, 13436]
        .includes(error.code)
        || ["MongoNetworkError", "MongoNetworkTimeoutError", "MongoServerSelectionError"]
            .includes(error.errorType);
}

async function waitFor(stage, probe) {
    const seconds = Number(setting("MONGO_WAIT_SECONDS"));
    requireState(Number.isInteger(seconds) && seconds > 0, "Invalid MONGO_WAIT_SECONDS");
    const deadline = Date.now() + seconds * 1000;
    let lastStatus = "expected state not reached";
    do {
        try {
            const result = await probe();
            if (result) {
                return result;
            }
        } catch (error) {
            if (!isTransient(error)) {
                throw error;
            }
            lastStatus = describe(error);
        }
        if (Date.now() < deadline) {
            await new Promise(resolve => setTimeout(resolve, 750));
        }
    } while (Date.now() < deadline);
    throw failure(`${stage} timed out after ${seconds}s (${lastStatus})`);
}

async function authenticate(connection, account) {
    const result = await admin(connection, {connectionStatus: 1}, `Authenticate ${account.user}`);
    const identity = result.authInfo.authenticatedUsers;
    requireState(identity.length === 1 && identity[0].user === account.user && identity[0].db === "admin",
        `Unexpected authenticated identity for ${account.user}`);
    const roles = list => list.map(role => `${role.db}.${role.role}`);
    requireState(sameValues(roles(result.authInfo.authenticatedUserRoles), roles(account.roles)),
        `Unexpected roles for ${account.user}`);
    return connection;
}

async function requireUnauthorized(operation, subject) {
    try {
        await operation();
    } catch (error) {
        if (error.code === 13 || error.codeName === "Unauthorized") {
            return;
        }
        throw error;
    }
    throw failure(`${subject} was unexpectedly authorized`);
}

async function hello(connection, endpoint) {
    return await admin(connection, {hello: 1}, `Read hello from ${endpoint}`);
}

function verifyMemberConfig(config, name, hosts, priorities) {
    requireState(config._id === name && Boolean(config.configsvr) === (name === "csrs"),
        `Unexpected replica set identity for ${name}`);
    requireState(config.members.length === hosts.length, `Unexpected member count in ${name}`);
    for (const [memberId, host] of hosts.entries()) {
        const member = config.members.find(candidate => Number(candidate._id) === memberId);
        requireState(member && member.host === host && !member.arbiterOnly && !member.hidden
            && Number(member.votes) === 1 && Number(member.priority) === priorities[memberId],
        `Unexpected replica configuration for ${host}`);
    }
}

function verifyShardList(shards, port, {allowMissing = false} = {}) {
    requireState(Array.isArray(shards), "listShards did not return a shard list");
    const names = shards.map(shard => shard._id);
    requireState((allowMissing || names.length === shardNames.length)
        && new Set(names).size === names.length
        && names.every(name => shardNames.includes(name)), "Unexpected data shard registry");
    for (const shard of shards) {
        const prefix = shard._id + "/";
        requireState(typeof shard.host === "string" && shard.host.startsWith(prefix),
            `Unexpected replica set for ${shard._id}`);
        const endpoints = shard.host.slice(prefix.length).split(",");
        requireState(sameValues(endpoints, replicaHosts(shard._id, port)),
            `Unexpected registered topology for ${shard._id}`);
    }
    return names;
}
