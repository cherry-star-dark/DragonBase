#!/usr/bin/env node
/** Minimal first-party DragonBase admin CLI. Keep the admin key in the local shell environment. */
const base = (process.env.DRAGONBASE_URL || 'http://127.0.0.1:8765').replace(/\/$/, '');
const key = process.env.DRAGONBASE_ADMIN_KEY || '';
const [command = 'help', ...args] = process.argv.slice(2);

async function call(path, options = {}) {
  const headers = { ...(key ? { 'X-DragonBase-Key': key } : {}), ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...(options.headers || {}) };
  const response = await fetch(`${base}/api/v1${path}`, { ...options, headers });
  const type = response.headers.get('content-type') || '';
  const payload = type.includes('json') ? await response.json() : await response.text();
  if (!response.ok) throw new Error(payload?.detail || `HTTP ${response.status}`);
  return payload;
}

function help() {
  console.log(`DragonBase CLI\n\nVariables: DRAGONBASE_URL, DRAGONBASE_ADMIN_KEY\n\nComandos:\n  health\n  projects\n  tables <project-id>\n  sql <project-id> <consulta SQL entre comillas>\n\nEjemplos:\n  dragonbase health\n  dragonbase projects\n  dragonbase tables 00000000-0000-0000-0000-000000000000\n  dragonbase sql <project-id> "SELECT * FROM public.usuarios LIMIT 10"`);
}

try {
  let result;
  if (command === 'help' || command === '--help' || command === '-h') { help(); process.exit(0); }
  if (command === 'health') result = await call('/health');
  else if (command === 'projects') result = await call('/projects');
  else if (command === 'tables') {
    if (!args[0]) throw new Error('Falta <project-id>.');
    result = await call(`/projects/${encodeURIComponent(args[0])}/tables`);
  } else if (command === 'sql') {
    if (!key) throw new Error('Configura DRAGONBASE_ADMIN_KEY en el entorno.');
    if (!args[0] || !args.slice(1).join(' ').trim()) throw new Error('Uso: sql <project-id> "SELECT ..."');
    result = await call(`/projects/${encodeURIComponent(args[0])}/sql/execute`, {
      method: 'POST', body: JSON.stringify({ query: args.slice(1).join(' ') }),
    });
  } else throw new Error(`Comando desconocido: ${command}. Usa dragonbase help.`);
  console.log(JSON.stringify(result, null, 2));
} catch (error) {
  console.error(`DragonBase CLI: ${error.message}`);
  process.exitCode = 1;
}
