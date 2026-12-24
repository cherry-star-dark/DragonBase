/**
 * DragonBase Admin SDK (Node.js only).
 * IMPORTANT: never bundle this module or its admin key into a browser application.
 */
export class DragonBaseAdmin {
  constructor({ url = 'http://127.0.0.1:8765', adminKey }) {
    if (!adminKey) throw new Error('adminKey es obligatorio');
    this.url = url.replace(/\/$/, '');
    this.adminKey = adminKey;
  }
  async request(path, options = {}) {
    const response = await fetch(`${this.url}/api/v1${path}`, {
      ...options,
      headers: {
        'X-DragonBase-Key': this.adminKey,
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...(options.headers || {})
      }
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || `DragonBase HTTP ${response.status}`);
    return body;
  }
  health() { return fetch(`${this.url}/api/v1/health`).then(r => r.json()); }
  projects() { return this.request('/projects'); }
  createProject(name) { return this.request('/projects', { method: 'POST', body: JSON.stringify({ name }) }); }
  tables(projectId) { return this.request(`/projects/${encodeURIComponent(projectId)}/tables`); }
  table(projectId, schema, table, limit = 100, offset = 0) {
    return this.request(`/projects/${encodeURIComponent(projectId)}/tables/${encodeURIComponent(schema)}/${encodeURIComponent(table)}?limit=${limit}&offset=${offset}`);
  }
  query(projectId, query) {
    return this.request(`/projects/${encodeURIComponent(projectId)}/sql/execute`, { method: 'POST', body: JSON.stringify({ query }) });
  }
}
