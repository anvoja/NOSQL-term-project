import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { setTimeout as wait } from 'node:timers/promises';
import { isDeepStrictEqual } from 'node:util';

const space = {
  id: 'energy-project',
  name: 'Německá elektroenergetika',
  description: 'Managed by the semester project dashboard initializer.',
  initials: 'DE',
};
const scope = `/s/${space.id}`;
const dashboardId = 'de-energy-2023-2024';
const timeZone = 'Europe/Berlin';
const timeRange = {
  from: '2022-12-31T23:00:00.000Z',
  to: '2024-12-31T22:59:59.999Z',
};
const views = new Map([
  ['de-energy-hourly', 'energy-hourly'],
  ['de-energy-weather', 'energy-weather'],
]);
const panels = new Map([
  ['de-energy-v1-renewable-coverage', 'lnsGauge'],
  ['de-energy-v2-maximum-load', 'lnsMetric'],
  ['de-energy-v3-load-and-production', 'lnsXY/line'],
  ['de-energy-v4-renewable-production', 'lnsXY/area_stacked'],
  ['de-energy-v5-negative-residual', 'lnsXY/bar'],
  ['de-energy-v6-generation-mix', 'lnsPie'],
  ['de-energy-v7-load-heatmap', 'lnsHeatmap'],
  ['de-energy-v8-local-weather', 'lnsDatatable'],
]);
const objectTypes = ['dashboard', 'lens', 'index-pattern'];
const objectKey = ({ type, id }) => `${type}:${id}`;
const objectOrigin = ({ type, id, originId }) => `${type}:${originId ?? id}`;
const auth = Buffer.from(`elastic:${process.env.ELASTIC_PASSWORD}`).toString('base64');

function requireCondition(condition, message) {
  if (!condition) throw new Error(message);
}

async function request(path, { method = 'GET', json, form, missing = false } = {}) {
  const headers = { authorization: `Basic ${auth}`, 'kbn-xsrf': 'dashboard-init' };
  if (json !== undefined) headers['content-type'] = 'application/json';
  let response;
  try {
    response = await fetch(`http://kibana:5601${path}`, {
      method,
      headers,
      body: form ?? (json === undefined ? undefined : JSON.stringify(json)),
      redirect: 'error',
      signal: AbortSignal.timeout(30_000),
    });
  } catch {
    throw new Error(`${method} ${path} could not reach Kibana`);
  }
  if (missing && response.status === 404) return null;
  requireCondition(response.ok, `${method} ${path} returned HTTP ${response.status}`);
  return response.text();
}

function parseNdjson(text, label) {
  try {
    const objects = text.split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line));
    requireCondition(objects.every(object =>
      typeof object?.id === 'string' && typeof object.type === 'string' &&
      object.attributes && Array.isArray(object.references)
    ), 'Missing saved object properties');
    return objects;
  } catch {
    throw new Error(`${label} is not valid saved object NDJSON`);
  }
}

function orderedReferences(refs) {
  return [...refs].sort((a, b) => a.name.localeCompare(b.name));
}

function panelType({ attributes }) {
  const type = attributes.visualizationType;
  return type === 'lnsXY' ? `${type}/${attributes.state?.visualization?.layers?.[0]?.seriesType}` : type;
}

function validateSource(objects) {
  const byKey = new Map(objects.map(object => [objectKey(object), object]));
  const dashboard = byKey.get(`dashboard:${dashboardId}`);
  requireCondition(objects.length === 11 && byKey.size === 11 && dashboard,
    'Expected one project dashboard, eight Lens visualizations and two Data Views');
  for (const [id, title] of views) {
    const view = byKey.get(`index-pattern:${id}`);
    requireCondition(view?.attributes.title === title && view.attributes.timeFieldName === 'timestamp_utc' &&
      view.references.length === 0, `Invalid Data View ${id}`);
  }
  for (const [id, type] of panels) {
    const object = byKey.get(`lens:${id}`);
    const view = id === 'de-energy-v8-local-weather' ? 'de-energy-weather' : 'de-energy-hourly';
    requireCondition(object && panelType(object) === type && object.references.length === 1 &&
      object.references[0].type === 'index-pattern' && object.references[0].id === view,
    `Invalid visualization or Data View reference for ${id}`);
  }
  const { attributes, references } = dashboard;
  let panelIds;
  try {
    panelIds = JSON.parse(attributes.panelsJSON).map(panel => `${panel.panelIndex}:savedObjectRef`);
  } catch {
    throw new Error('Invalid dashboard layout in the export');
  }
  requireCondition(attributes.timeRestore === true && attributes.timeFrom === timeRange.from &&
    attributes.timeTo === timeRange.to, 'Invalid saved dashboard time range');
  requireCondition(panelIds.length === panels.size && references.length === panels.size &&
    new Set(references.map(ref => ref.id)).size === panels.size &&
    references.every(ref => ref.type === 'lens' && panels.has(ref.id)) &&
    isDeepStrictEqual(panelIds.sort(), references.map(ref => ref.name).sort()),
  'Invalid dashboard panel references');
  return byKey;
}

async function exportObjects(types) {
  const body = await request(`${scope}/api/saved_objects/_export`, {
    method: 'POST',
    json: { type: types, excludeExportDetails: true },
  });
  return parseNdjson(body, 'Kibana export');
}

async function importObjects(content, filename, expected) {
  const form = new FormData();
  form.set('file', new Blob([content], { type: 'application/ndjson' }), filename);
  const result = JSON.parse(await request(`${scope}/api/saved_objects/_import?overwrite=true`,
    { method: 'POST', form }));
  const errors = Array.isArray(result.errors) ? result.errors : [];
  for (const entry of errors) {
    const key = objectKey(entry);
    const kind = /^[a-z_]+$/.test(entry.error?.type) ? entry.error.type : 'unknown';
    console.error(`Import object error: ${expected.has(key) ? key : 'unrecognized object'} (${kind})`);
  }
  const successes = result.successResults ?? [];
  const destinations = new Map(successes.map(entry => [objectKey(entry), entry.destinationId ?? entry.id]));
  requireCondition(result.success === true && errors.length === 0 &&
    result.successCount === expected.size && successes.length === expected.size &&
    destinations.size === expected.size &&
    [...destinations].every(([key, id]) => expected.has(key) && typeof id === 'string' && id.length > 0),
  'Kibana did not report a successful import for every expected saved object');
  return destinations;
}

async function ensureSpace() {
  const path = '/api/spaces/space';
  const response = await request(`${path}/${space.id}`, { missing: true });
  if (response === null) {
    await request(path, { method: 'POST', json: space });
    return;
  }
  requireCondition(JSON.parse(response).description === space.description,
    'The project space ID is in use by another space');
}

async function ensureTimeZone(version) {
  const getConfig = async () => (await exportObjects(['config'])).find(object => object.id === version);
  let config = await getConfig();
  if (!config) {
    // Load the app shell once so Kibana creates its own versioned settings object for this space.
    await request(`${scope}/app/dashboards`);
    const deadline = performance.now() + 10_000;
    do {
      config = await getConfig();
      if (!config && performance.now() < deadline) await wait(250);
    } while (!config && performance.now() < deadline);
  }
  requireCondition(config, 'Kibana did not create its space settings');
  if (config.attributes['dateFormat:tz'] === timeZone) return 'unchanged';
  config.attributes['dateFormat:tz'] = timeZone;
  const id = objectKey(config);
  const result = await importObjects(`${JSON.stringify(config)}\n`, 'space-settings.ndjson', new Map([[id, config]]));
  requireCondition(result.get(id) === config.id &&
    (await getConfig())?.attributes['dateFormat:tz'] === timeZone,
  'Could not verify the project time zone');
  return 'updated';
}

async function compareDeployment(source) {
  const current = new Map();
  for (const object of await exportObjects(objectTypes)) {
    const key = objectOrigin(object);
    if (!source.has(key)) continue;
    requireCondition(!current.has(key), `Multiple objects match project origin ${key}`);
    current.set(key, object);
  }
  const destinations = new Map([...current].map(([key, object]) => [key, object.id]));
  const different = [];
  const missing = [];
  for (const [key, expected] of source) {
    const actual = current.get(key);
    if (!actual) {
      missing.push(key);
      continue;
    }
    const expectedReferences = expected.references.map(ref => ({ ...ref, id: destinations.get(objectKey(ref)) }));
    if (!isDeepStrictEqual(actual.attributes, expected.attributes) ||
      !isDeepStrictEqual(orderedReferences(actual.references), orderedReferences(expectedReferences))) {
      different.push(key);
    }
  }
  return { destinations, missing, different };
}

async function main() {
  const started = performance.now();
  requireCondition(process.env.ELASTIC_PASSWORD, 'Missing ELASTIC_PASSWORD');
  const file = await readFile('/dashboard/energy-dashboard.ndjson');
  const source = validateSource(parseNdjson(file.toString('utf8'), 'Input export'));
  const status = JSON.parse(await request('/api/status'));
  requireCondition(status.status?.overall?.level === 'available' && status.version?.number,
    'Kibana is not ready');
  await ensureSpace();
  const settings = await ensureTimeZone(status.version.number);
  const before = await compareDeployment(source);
  const needsImport = before.missing.length > 0 || before.different.length > 0;
  let deployment = before;
  if (needsImport) {
    const imported = await importObjects(file, 'energy-dashboard.ndjson', source);
    deployment = await compareDeployment(source);
    requireCondition(isDeepStrictEqual(imported, deployment.destinations),
      'Kibana destinations differ between import and verification');
  }
  requireCondition(deployment.missing.length === 0 && deployment.different.length === 0,
    'Stored saved objects differ from the authoritative export');
  const id = deployment.destinations.get(`dashboard:${dashboardId}`);
  const counts = Object.fromEntries(objectTypes.map(type =>
    [type, [...source.values()].filter(object => object.type === type).length]));
  console.log(JSON.stringify({
    status: 'ready',
    version: status.version.number,
    action: needsImport ? 'imported' : 'skipped',
    imported: needsImport ? source.size : 0,
    missingBefore: before.missing,
    differentBefore: before.different,
    counts,
    exportSha256: createHash('sha256').update(file).digest('hex'),
    timeZone,
    settings,
    timeRange,
    dashboardId: id,
    dashboardUrl: `http://127.0.0.1:${process.env.KIBANA_PORT ?? '5601'}${scope}/app/dashboards#/view/${encodeURIComponent(id)}`,
    destinations: Object.fromEntries(deployment.destinations),
    durationMs: Math.round(performance.now() - started),
  }));
}

main().catch(error => {
  console.error(`Dashboard initialization failed: ${error.message}`);
  process.exitCode = 1;
});
