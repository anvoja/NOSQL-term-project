import {readFile} from "node:fs/promises";

function canonical(value) {
    if (Array.isArray(value)) return value.map(canonical);
    if (value !== null && typeof value === "object") {
        return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
    }
    return value;
}

function equal(left, right) {
    return JSON.stringify(canonical(left)) === JSON.stringify(canonical(right));
}

function checkSettings(index, settings, expected) {
    const source = settings?.index ?? settings;
    for (const [key, value] of Object.entries(expected)) {
        if (String(source?.[key]) !== String(value)) {
            throw new Error(`${index}: incompatible setting ${key}.`);
        }
    }
}

function checkDefinition(index, actual, expected) {
    checkSettings(index, actual?.settings, expected.settings);
    if (!equal(actual?.mappings, expected.mappings)) {
        throw new Error(`${index}: incompatible mappings. Existing data was preserved.`);
    }
}

export async function provisionIndexes(admin, indexes) {
    for (const index of indexes) {
        const desired = JSON.parse(await readFile(`/templates/${index}.json`, "utf8"));
        const currentIndex = (await admin(`/${index}`, {allow: [404]}))?.[index];
        if (currentIndex) checkDefinition(index, currentIndex, desired.template);

        const path = `/_index_template/${index}`;
        const current = (await admin(path, {allow: [404]}))?.index_templates?.[0]?.index_template;
        if (current) {
            checkDefinition(index, current.template, desired.template);
            if (!equal(current.index_patterns, desired.index_patterns) || current.priority !== desired.priority
                || current.composed_of?.length || Object.keys(current.template.aliases ?? {}).length) {
                throw new Error(`${index}: incompatible installed template.`);
            }
        } else {
            await admin(path, {method: "PUT", data: desired});
        }
        const simulated = await admin(`/_index_template/_simulate_index/${index}`, {method: "POST"});
        checkDefinition(index, simulated.template, desired.template);
        if (!currentIndex) {
            await admin(`/${index}`, {method: "PUT"});
            checkDefinition(index, (await admin(`/${index}`))[index], desired.template);
        }
        console.log(`Effective template and index verified for ${index}.`);
    }
}
