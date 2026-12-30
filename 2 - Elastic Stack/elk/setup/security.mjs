import {provisionIndexes} from "./indexes.mjs";

const url = "http://elasticsearch:9200";
const writer = "energy_logstash";
const role = "energy_logstash_writer";
const indexes = [
    "energy-consumption", "energy-generation", "energy-weather",
    "energy-weather-daily", "energy-hourly",
];
const desiredRole = {
    cluster: ["monitor"],
    indices: [{names: indexes, privileges: ["create_doc"], allow_restricted_indices: false}],
};

function password(name) {
    const value = process.env[name];
    if (!value || value.length < 6) {
        throw new Error(`${name} must contain at least six characters.`);
    }
    return value;
}

async function request(path, {credentials, method = "GET", data, allow = []}) {
    const authorization = Buffer.from(credentials.join(":"), "utf8").toString("base64");
    let response;
    try {
        response = await fetch(url + path, {
            method,
            headers: {authorization: `Basic ${authorization}`, "content-type": "application/json"},
            body: JSON.stringify(data),
            signal: AbortSignal.timeout(10000),
        });
    } catch {
        throw new Error(`${method} ${path} could not reach Elasticsearch.`);
    }
    if (allow.includes(response.status)) {
        await response.body?.cancel();
        return null;
    }
    if (!response.ok) {
        await response.body?.cancel();
        throw new Error(`${method} ${path} returned HTTP ${response.status}.`);
    }
    return response.json();
}

async function authenticates(user, secret) {
    const response = await request("/_security/_authenticate", {
        credentials: [user, secret], allow: [401],
    });
    return response?.username === user;
}

function sameNames(found, expected) {
    const sortedExpected = [...expected].sort();
    return Array.isArray(found) && found.length === sortedExpected.length
        && [...found].sort().every((value, index) => value === sortedExpected[index]);
}

function matchesRole(existing) {
    if (!existing || !sameNames(existing.cluster, desiredRole.cluster) || existing.indices?.length !== 1) {
        return false;
    }
    const [scope] = existing.indices;
    return sameNames(scope.names, indexes) && sameNames(scope.privileges, ["create_doc"])
        && scope.allow_restricted_indices === false && !scope.field_security && !scope.query
        && !existing.applications?.length && !existing.run_as?.length
        && !existing.remote_indices?.length && !existing.remote_cluster?.length
        && !Object.keys(existing.global ?? {}).length;
}

async function configure() {
    const adminPassword = password("ELASTIC_PASSWORD");
    const kibanaPassword = password("KIBANA_SYSTEM_PASSWORD");
    const writerPassword = password("LOGSTASH_PASSWORD");
    const credentials = ["elastic", adminPassword];
    const admin = (path, options = {}) => request(path, {credentials, ...options});
    const writerPath = `/_security/user/${writer}`;
    const rolePath = `/_security/role/${role}`;

    // The writer is created last, after the bootstrap password becomes persistent.
    const existingWriter = (await admin(writerPath, {allow: [404]}))?.[writer];
    if (!existingWriter) {
        await admin("/_security/user/elastic/_password", {
            method: "POST", data: {password: adminPassword},
        });
        console.log("Persisted the elastic password.");
    }
    if (!(await authenticates("kibana_system", kibanaPassword))) {
        await admin("/_security/user/kibana_system/_password", {
            method: "POST", data: {password: kibanaPassword},
        });
        console.log("Configured the Kibana system account.");
    }
    if (!matchesRole((await admin(rolePath, {allow: [404]}))?.[role])) {
        await admin(rolePath, {method: "PUT", data: desiredRole});
        console.log("Configured the scoped Logstash writer role.");
    }
    if (!existingWriter?.enabled || !sameNames(existingWriter.roles, [role])
        || !(await authenticates(writer, writerPassword))) {
        await admin(writerPath, {
            method: "PUT", data: {password: writerPassword, roles: [role], enabled: true},
        });
        console.log("Configured the Logstash writer account.");
    }
    console.log("Elastic Stack security is ready.");
    await provisionIndexes(admin, indexes);
}

try {
    await configure();
} catch (error) {
    // Only controlled messages are logged. Never print HTTP response bodies or credentials.
    console.error(error instanceof SyntaxError ? "Elasticsearch returned invalid JSON." : error.message);
    process.exitCode = 1;
}
