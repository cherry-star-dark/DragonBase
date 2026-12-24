/**
 * DragonBase JavaScript client SDK (v0.9 API contract).
 * Keep the public API key in client apps; keep service keys on trusted servers.
 */
export function createDragonBase({ url, apiKey, accessToken = null }) {
  if (!url || !apiKey) throw new TypeError('url y apiKey son obligatorios.');
  const base = url.replace(/\/$/, '');
  let token = accessToken;
  const headers = (extra = {}) => ({
    'X-DragonBase-API-Key': apiKey,
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...extra,
  });
  async function call(path, options = {}) {
    const response = await fetch(`${base}/api/v1${path}`, {
      ...options,
      headers: headers({ ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}), ...(options.headers || {}) }),
    });
    const type = response.headers.get('content-type') || '';
    const data = type.includes('application/json') ? await response.json() : await response.arrayBuffer();
    if (!response.ok) throw new Error(data?.detail || `DragonBase HTTP ${response.status}`);
    return data;
  }
  function from(table, schema = 'public') {
    const resource = `/public/${encodeURIComponent(projectId)}/data/${encodeURIComponent(schema)}/${encodeURIComponent(table)}`;
    return {
      select: ({ limit = 100, offset = 0 } = {}) => call(`${resource}?limit=${limit}&offset=${offset}`),
      insert: (values) => call(resource, { method: 'POST', body: JSON.stringify({ values }) }),
      update: (id, values) => call(`${resource}/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify({ values }) }),
      delete: (id) => call(`${resource}/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    };
  }
  let projectId = null;
  const api = {
    setProject(id) { projectId = id; return api; },
    setAccessToken(value) { token = value || null; return api; },
    async health() {
      const response = await fetch(`${base}/api/v1/health`);
      if (!response.ok) throw new Error(`DragonBase HTTP ${response.status}`);
      return response.json();
    },
    auth: {
      async signUp(project, { email, password, displayName }) {
        return call(`/public/${encodeURIComponent(project)}/auth/signup`, { method: 'POST', body: JSON.stringify({ email, password, display_name: displayName }) });
      },
      async signIn(project, { email, password }) {
        const result = await call(`/public/${encodeURIComponent(project)}/auth/login`, { method: 'POST', body: JSON.stringify({ email, password }) });
        token = result.access_token;
        return result;
      },
      async refresh(project, refreshToken) {
        const result = await call(`/public/${encodeURIComponent(project)}/auth/refresh`, { method: 'POST', body: JSON.stringify({ refresh_token: refreshToken }) });
        token = result.access_token;
        return result;
      },
      signOut(project, refreshToken) {
        return call(`/public/${encodeURIComponent(project)}/auth/logout`, { method: 'POST', body: JSON.stringify({ refresh_token: refreshToken }) }).then(result => { token = null; return result; });
      },
      me() { return call('/auth/me'); },
    },
    from(table, schema = 'public') {
      if (!projectId) throw new Error('Selecciona el proyecto con setProject(id) antes de usar from().');
      return from(table, schema);
    },
    storage: {
      from(bucket) {
        if (!projectId) throw new Error('Selecciona el proyecto con setProject(id).');
        return {
          async upload(key, file) {
            const form = new FormData(); form.append('file', file);
            return call(`/public/${encodeURIComponent(projectId)}/storage/${encodeURIComponent(bucket)}/${key.split('/').map(encodeURIComponent).join('/')}`, { method: 'PUT', body: form });
          },
          list({ limit = 100, offset = 0 } = {}) { return call(`/public/${encodeURIComponent(projectId)}/storage/${encodeURIComponent(bucket)}?limit=${limit}&offset=${offset}`); },
          download(key) { return call(`/public/${encodeURIComponent(projectId)}/storage/${encodeURIComponent(bucket)}/${key.split('/').map(encodeURIComponent).join('/')}`); },
          remove(key) { return call(`/public/${encodeURIComponent(projectId)}/storage/${encodeURIComponent(bucket)}/${key.split('/').map(encodeURIComponent).join('/')}`, { method: 'DELETE' }); },
        };
      },
    },
    reports: {
      async requestSecure(payload) {
        if (!projectId) throw new Error('Selecciona el proyecto con setProject(id).');
        return call(`/public/${encodeURIComponent(projectId)}/reports/secure/request`, {
          method: 'POST', body: JSON.stringify(payload),
        });
      },
      async generate() {
        throw new Error('La exportación PDF inmediata fue deshabilitada. Usa reports.requestSecure(payload), confirma el correo del propietario y sigue el flujo de acceso de un solo uso.');
      },
    },
    documents: {
      from(collection) {
        if (!projectId) throw new Error('Selecciona el proyecto con setProject(id).');
        const path = `/public/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(collection)}`;
        return {
          list: ({ limit = 100, offset = 0 } = {}) => call(`${path}?limit=${limit}&offset=${offset}`),
          set: (id, data) => call(`${path}/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify({ data }) }),
          remove: (id) => call(`${path}/${encodeURIComponent(id)}`, { method: 'DELETE' }),
        };
      },
    },
    async realtime(onMessage) {
      if (!projectId) throw new Error('Selecciona el proyecto con setProject(id).');
      const result = await call(`/public/${encodeURIComponent(projectId)}/realtime/ticket`, { method: 'POST' });
      const wsProtocol = base.startsWith('https:') ? 'wss:' : 'ws:';
      const host = base.replace(/^https?:/, '');
      const socket = new WebSocket(`${wsProtocol}${host}${result.websocket}?ticket=${encodeURIComponent(result.ticket)}`);
      socket.addEventListener('message', event => onMessage?.(JSON.parse(event.data)));
      return socket;
    },
  };
  return api;
}
