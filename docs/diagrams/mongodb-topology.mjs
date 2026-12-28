import { writeFileSync } from 'node:fs';

const replicaSets = [
  { title: 'csrs', port: 27019, role: 'Konfigurační sada', members: ['cfg-1', 'cfg-2', 'cfg-3'] },
  { title: 'shard01', port: 27018, role: 'Datový shard', members: ['shard01-1', 'shard01-2', 'shard01-3'] },
  { title: 'shard02', port: 27018, role: 'Datový shard', members: ['shard02-1', 'shard02-2', 'shard02-3'] },
  { title: 'shard03', port: 27018, role: 'Datový shard', members: ['shard03-1', 'shard03-2', 'shard03-3'] },
];

const replicaInitializers = [
  ['init-csrs', 'cfg-1'],
  ['init-shard01', 'shard01-1'],
  ['init-shard02', 'shard02-1'],
  ['init-shard03', 'shard03-1'],
];

const cards = replicaSets.map((set, index) => {
  const x = 44 + 251 * index;
  return `    <g transform="translate(${x} 278)">
      <rect width="237" height="133" rx="9" class="database"/>
      <text x="16" y="29" class="service">${set.title}</text>
      <text x="16" y="53" class="detail">${set.role} · TCP ${set.port}</text>
${set.members.map((member, row) => `      <text x="16" y="${77 + 19 * row}" class="member">${member}</text>`).join('\n')}
    </g>`;
}).join('\n');

const jobs = replicaInitializers.map(([name, member], index) => {
  const x = 290 + (index % 2) * 241;
  const y = 566 + Math.floor(index / 2) * 26;
  return `      <text x="${x}" y="${y}" class="member">${name} → ${member}</text>`;
}).join('\n');

const diagram = `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="754" viewBox="0 0 1080 754" lang="cs" role="img" aria-labelledby="title description">
  <title id="title">Architektura MongoDB v Docker Compose</title>
  <desc id="description">Jeden mongos, čtyři tříčlenné replikační sady, sedm inicializačních služeb včetně data-init a tři diagnostické služby. Databázové porty zůstávají uvnitř Dockeru.</desc>
  <defs>
    <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="userSpaceOnUse">
      <path d="M0 0 L8 4 L0 8 Z" fill="#445b74"/>
    </marker>
  </defs>
  <style>
    text { font-family: system-ui, 'Segoe UI', sans-serif; fill: #14263a; }
    .title { font-size: 30px; font-weight: 700; }
    .label { font-size: 15px; font-weight: 700; }
    .service { font: 700 20px Consolas, monospace; }
    .member { font: 15px Consolas, monospace; }
    .detail { font-size: 15px; fill: #334960; }
    .database { fill: #e8f2ff; stroke: #4077ad; }
    .init { fill: #fff2df; stroke: #a36520; }
    .diagnostic { fill: #f0eafa; stroke: #7956a3; }
    .line { fill: none; stroke: #445b74; stroke-width: 1.8; }
  </style>
  <rect width="1080" height="754" fill="#fff"/>
  <text x="28" y="48" class="title">Architektura MongoDB v Docker Compose</text>
  <g aria-label="Legenda">
    <rect x="29" y="66" width="18" height="18" rx="4" class="database"/>
    <text x="56" y="80" class="detail">Trvalé databázové služby</text>
    <rect x="333" y="66" width="18" height="18" rx="4" class="init"/>
    <text x="360" y="80" class="detail">Jednorázová inicializace</text>
    <rect x="618" y="66" width="18" height="18" rx="4" class="diagnostic"/>
    <text x="645" y="80" class="detail">Diagnostika na vyžádání</text>
  </g>
  <rect x="28" y="102" width="1024" height="352" rx="12" fill="#f7fafc" stroke="#b3c2d0"/>
  <text x="44" y="131" class="label">Interní síť mongo · žádné porty publikované na hostitele</text>
  <rect x="415" y="153" width="250" height="72" rx="9" class="database"/>
  <text x="434" y="182" class="service">mongos</text>
  <text x="434" y="205" class="detail">Směrovač · TCP 27017</text>
  <rect x="778" y="153" width="257" height="72" rx="9" class="diagnostic"/>
  <text x="797" y="175" class="service">check</text>
  <text x="797" y="195" class="member">check-analysis</text>
  <text x="797" y="215" class="member">check-validation</text>
  <path d="M778 189 H674" class="line" stroke-dasharray="6 4" marker-end="url(#arrow)"/>
  <path d="M540 225 V253 M162.5 253 H915.5" class="line"/>
  <path d="M162.5 253 V275" class="line" marker-end="url(#arrow)"/>
  <path d="M413.5 253 V275" class="line" marker-end="url(#arrow)"/>
  <path d="M664.5 253 V275" class="line" marker-end="url(#arrow)"/>
  <path d="M915.5 253 V275" class="line" marker-end="url(#arrow)"/>
${cards}
  <text x="44" y="438" class="detail">12 pojmenovaných datových volumes · jeden na každý mongod · všechny databázové služby čtou mongo-keyfile</text>
  <text x="44" y="484" class="label">Inicializační služby</text>
  <g>
    <rect x="44" y="500" width="220" height="116" rx="9" class="init"/>
    <text x="60" y="530" class="service">key-init</text>
    <text x="60" y="555" class="detail">Generuje nebo ověří klíč</text>
    <text x="60" y="580" class="detail">Bez sítě · mongo-keyfile</text>
  </g>
  <g>
    <rect x="276" y="500" width="491" height="116" rx="9" class="init"/>
    <text x="290" y="530" class="label">Inicializátory sad → sdílený loopback člena</text>
${jobs}
  </g>
  <g>
    <rect x="779" y="500" width="256" height="116" rx="9" class="init"/>
    <text x="795" y="530" class="service">init-cluster</text>
    <text x="795" y="555" class="detail">Loopback služby mongos</text>
    <text x="795" y="580" class="detail">Globální účty a registrace shardů</text>
  </g>
  <g>
    <path d="M906 616 V631" class="line" marker-end="url(#arrow)"/>
    <rect x="44" y="634" width="991" height="65" rx="9" class="init"/>
    <text x="60" y="662" class="service">data-init</text>
    <text x="60" y="684" class="detail">Schémata, indexy, sharding a import přes mongos · vstupy pouze ke čtení</text>
  </g>
  <text x="44" y="730" class="detail">Pořadí startu: klíč → mongod → inicializace sad → mongos → init-cluster → data-init. Diagnostika čeká na data-init.</text>
</svg>
`;

writeFileSync(new URL('./mongodb-topology.svg', import.meta.url), diagram, 'utf8');
