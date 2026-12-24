/* DragonBase Studio bridge · PostgreSQL 19 native Windows runtime. */
(() => {
  'use strict';
  const API = '/api/v1';
  window.__dragonbaseOriginalRender = window.render;
  const rt = window.DragonBaseRuntime = {
    online: false, authenticated: false, health: null, key: sessionStorage.getItem('dragonbase_admin_key') || '',
    platformToken: sessionStorage.getItem('dragonbase_platform_access') || '', organizationId: sessionStorage.getItem('dragonbase_organization_id') || '',
    projectId: null, projects: [], tables: [], table: null, tableTab: 'data', tableFilter: '', offset: 0, pageSize: 100,
    history: JSON.parse(localStorage.getItem('dragonbase_sql_history') || '[]'),
    busy: false
  };
  const EMPTY_DOM_TARGET = {
    innerHTML: '', textContent: '', value: '',
    classList: { add() {}, remove() {}, toggle() { return false; }, contains() { return false; } },
    addEventListener() {}, removeEventListener() {}, focus() {}, blur() {}, click() {},
    insertAdjacentHTML() {}, appendChild() {}, removeChild() {},
    querySelector() { return null; }, querySelectorAll() { return []; },
    getAttribute() { return null; }, setAttribute() {}, removeAttribute() {},
    scrollTop: 0, scrollHeight: 0, isConnected: false
  };
  const $ = (id) => document.getElementById(id) || EMPTY_DOM_TARGET;
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = (v) => v == null ? 'NULL' : (typeof v === 'object' ? JSON.stringify(v) : String(v));
  const status = (text, ok=false) => {
    const node = document.querySelector('.topstatus');
    if (node) node.innerHTML = `<span class="dot" style="background:${ok?'var(--green)':'var(--yellow)'}"></span> ${esc(text)}`;
  };
  function apiErrorMessage(data, status) {
    const detail = data?.detail ?? data?.message ?? data?.error;
    if (typeof detail === 'string' && detail.trim()) return detail;
    if (Array.isArray(detail)) {
      return detail.map(item => {
        const where = Array.isArray(item?.loc) ? item.loc.filter(x => x !== 'body').join('.') : '';
        const message = item?.msg || item?.message || 'Dato no válido';
        return where ? `${where}: ${message}` : String(message);
      }).join(' · ') || `HTTP ${status}`;
    }
    if (detail && typeof detail === 'object') {
      const message = detail.message || detail.msg || detail.error;
      if (typeof message === 'string' && message.trim()) return message;
      try { return JSON.stringify(detail); } catch (_) {}
    }
    return `La API respondió HTTP ${status}.`;
  }

  async function request(path, options={}) {
    const headers = new Headers(options.headers || {});
    if (rt.key) headers.set('X-DragonBase-Key', rt.key);
    if (rt.platformToken) headers.set('Authorization', `Bearer ${rt.platformToken}`);
    if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
    const timeoutMs = Number.isFinite(options.timeoutMs) ? Math.max(1000, Math.min(options.timeoutMs, 180000)) : 60000;
    const controller = new AbortController();
    const externalSignal = options.signal;
    let externalAbort;
    if (externalSignal) {
      if (externalSignal.aborted) controller.abort(externalSignal.reason);
      else {
        externalAbort = () => controller.abort(externalSignal.reason);
        externalSignal.addEventListener('abort', externalAbort, {once:true});
      }
    }
    const timeoutId = setTimeout(() => controller.abort(new DOMException('DragonBase request timed out', 'TimeoutError')), timeoutMs);
    const fetchOptions = {...options, headers, signal:controller.signal};
    delete fetchOptions.timeoutMs;
    delete fetchOptions.__platformRetried;
    let res;
    try {
      res = await fetch(API + path, fetchOptions);
    } catch (error) {
      if (error?.name === 'AbortError' || error?.name === 'TimeoutError') {
        throw new Error(`La solicitud a DragonBase superó ${Math.round(timeoutMs/1000)} segundos. Revisa el log del servidor y vuelve a intentar.`);
      }
      throw new Error('No se pudo conectar con DragonBase API. Comprueba que Uvicorn siga activo.');
    } finally {
      clearTimeout(timeoutId);
      if (externalSignal && externalAbort) externalSignal.removeEventListener('abort', externalAbort);
    }
    if (res.status === 401 && rt.platformToken && !options.__platformRetried) {
      const refreshToken = sessionStorage.getItem('dragonbase_platform_refresh') || '';
      if (refreshToken) {
        try {
          const refreshed = await fetch(API + '/platform/auth/refresh', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({refresh_token:refreshToken})});
          if (refreshed.ok) {
            const pair = await refreshed.json(); rt.platformToken = pair.access_token;
            sessionStorage.setItem('dragonbase_platform_access', pair.access_token);
            sessionStorage.setItem('dragonbase_platform_refresh', pair.refresh_token);
            return request(path, {...options, __platformRetried:true});
          }
        } catch (_) {}
      }
    }
    const raw = await res.text();
    let data = {};
    if (raw) {
      try { data = JSON.parse(raw); }
      catch (_) { data = {detail: raw.slice(0, 500)}; }
    }
    if (!res.ok) throw new Error(apiErrorMessage(data, res.status));
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      throw new Error('La API devolvió una respuesta inesperada.');
    }
    return data;
  }
  rt.request = request;
  rt.apiBase = API;
  function authPrompt(message='Introduce la llave de administración que mostró la ventana de inicio.') {
    const body = `<p class="subtle" style="font-size:11px;margin:0 0 12px">DragonBase está conectado al motor PostgreSQL 19. Puedes usar la llave local o entrar con una cuenta de DragonBase Platform.</p><div class="formrow"><label for="dragonAdminKey">Llave de administración local</label><input class="field full" id="dragonAdminKey" type="password" autocomplete="off" placeholder="Pega DRAGONBASE_ADMIN_KEY"></div><p class="table-note">Para acceso multiusuario por organización, inicia sesión en <a href="/platform">DragonBase Platform</a>. No compartas la llave local con clientes.</p>`;
    openModal('Conectar con DragonBase Engine', body, 'Conectar', async () => {
      const value = $('dragonAdminKey')?.value.trim();
      if (!value) { toast('Introduce la llave de administración', 'error'); return; }
      rt.key = value;
      try {
        await connect(true);
        sessionStorage.setItem('dragonbase_admin_key', value);
        closeModal();
        toast('DragonBase conectado a PostgreSQL real');
      } catch (e) {
        rt.key = '';
        toast(e.message, 'error');
      }
    });
    $('modalBody')?.insertAdjacentHTML('afterbegin', `<p class="table-note" style="color:var(--muted)">${esc(message)}</p>`);
    setTimeout(() => $('dragonAdminKey')?.focus(), 80);
  }
  async function connect(showErrors=false) {
    const health = await fetch('/api/v1/health').then(r => { if (!r.ok) throw new Error('No responde DragonBase Engine'); return r.json(); });
    rt.health = health; rt.online = true;
    if (rt.platformToken) {
      const [profile, result] = await Promise.all([request('/platform/auth/me'), request('/platform/projects')]);
      rt.organizationId = sessionStorage.getItem('dragonbase_organization_id') || profile.organizations?.[0]?.id || '';
      if (rt.organizationId) sessionStorage.setItem('dragonbase_organization_id', rt.organizationId);
      rt.projects = result.items || []; rt.authenticated = true;
    } else {
      if (!rt.key) { status('Motor disponible · falta autenticación', false); if (showErrors) throw new Error('No se proporcionó la llave administrativa'); return false; }
      const result = await request('/projects'); rt.projects = result.items || []; rt.authenticated = true;
    }
    if (!rt.projects.some(p => p.id === rt.projectId)) rt.projectId = sessionStorage.getItem('dragonbase_project_id') || rt.projects[0]?.id || null;
    state.projects = rt.projects.map(p => ({id:p.id, name:p.name, db:1, tables:0, users:'—'}));
    state.project = rt.projectId;
    status(`PostgreSQL ${health.postgresql} · Conectado`, true);
    fillProjectSelect(); return true;
  }
  function fillProjectSelect() {
    const select = $('projectSelect');
    if (!select) return;
    select.innerHTML = rt.projects.length
      ? rt.projects.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('')
      : '<option value="">Sin proyectos · crea uno para comenzar</option>';
    select.value = rt.projectId || '';
  }
  function projectPath() { if (!rt.projectId) throw new Error('Selecciona un proyecto.'); return `/projects/${encodeURIComponent(rt.projectId)}`; }
  function loading(text='Consultando PostgreSQL…') { return `<div class="panel"><div class="panelbody"><div class="subtle" style="padding:28px;text-align:center">${esc(text)}</div></div></div>`; }
  function head(title, desc, action='') { return `<div class="pagehead"><div class="titleblock"><h1>${esc(title)}</h1><p>${esc(desc)}</p></div><div class="headactions">${action}</div></div>`; }
  function btn(label, action, primary=false, icon='') { return `<button class="btn ${primary?'primary':''}" onclick="${action}">${icon?icon+' ':''}${label}</button>`; }
  function showError(error) { toast(error?.message || 'Error inesperado', 'error'); }

  async function dashboard() {
    const content = $('content');
    content.innerHTML = loading('Cargando datos reales del motor PostgreSQL…');
    try {
      const [projects, engine] = await Promise.all([request(rt.platformToken ? '/platform/projects' : '/projects'), request(rt.platformToken ? '/platform/engine' : '/engine')]);
      rt.projects = projects.items || [];
      rt.health = engine;
      if (!rt.projects.some(p => p.id === rt.projectId)) rt.projectId = rt.projects[0]?.id || null;
      state.projects = rt.projects.map(p => ({id:p.id,name:p.name,db:1,tables:0,users:'—'}));
      state.project = rt.projectId;
      fillProjectSelect();
      if (!rt.projectId) {
        content.innerHTML = `${head('Panel Principal','PostgreSQL 19 nativo está conectado. Crea tu primer proyecto para empezar.',btn('Nuevo Proyecto','newProject()',true,'＋'))}
          <div class="panel"><div class="panelbody" style="padding:34px;text-align:center"><div class="projectlogo" style="margin:0 auto 14px;width:54px;height:54px">${dragonMark()}</div><h2 style="margin:0 0 8px;font-size:19px">Tu espacio está listo</h2><p class="subtle" style="max-width:520px;margin:0 auto 18px">DragonBase está conectado a PostgreSQL ${esc(engine.postgres_version)}. Todavía no hay proyectos; crea uno y DragonBase preparará una base de datos independiente.</p><button class="btn primary" onclick="newProject()">${icon('plus')} Crear primer proyecto</button></div></div>
          <div class="panel" style="margin-top:14px">${panelHead('Estado del motor','server')}<div class="panelbody"><div class="statushead"><span class="dot"></span> PostgreSQL disponible</div><div class="statusmeta">Servidor ${esc(engine.postgres_version)} · Base de control ${esc(engine.control_database)}</div></div></div>`;
        return;
      }
      const catalog = await request(`${projectPath()}/tables`);
      rt.tables = catalog.items || [];
      const totalCols = rt.tables.reduce((n,t)=>n+Number(t.columns||0),0);
      content.innerHTML = `${head('Panel Principal','Resumen real del motor DragonBase',btn('Nuevo Proyecto','newProject()',true,'＋'))}
        <div class="grid kpis">
          <div class="card kpi"><div class="kpiicon">${icon('database')}</div><div><div class="kpivalue">${rt.projects.length}</div><div class="kpilabel">Proyectos</div><div class="kpinote">Persistidos en PostgreSQL</div></div></div>
          <div class="card kpi"><div class="kpiicon">${icon('table')}</div><div><div class="kpivalue">${rt.tables.length}</div><div class="kpilabel">Tablas y vistas</div><div class="kpinote">Proyecto seleccionado</div></div></div>
          <div class="card kpi"><div class="kpiicon">${icon('layers')}</div><div><div class="kpivalue">${totalCols}</div><div class="kpilabel">Columnas</div><div class="kpinote">Catálogo del esquema</div></div></div>
          <div class="card kpi"><div class="kpiicon">${icon('server')}</div><div><div class="kpivalue" style="font-size:19px">PostgreSQL ${esc(engine.postgres_version)}</div><div class="kpilabel">Motor de datos</div><div class="kpinote">${esc(engine.control_size)} · Control</div></div></div>
        </div>
        <div class="dashboard-tabs"><button class="tab active">${icon('activity')} Estado del motor</button><button class="tab" onclick="go('tables')">${icon('table')} Explorar tablas</button><button class="tab" onclick="go('sql')">${icon('terminal')} SQL Studio</button></div>
        <div class="dashboard-layout" style="grid-template-columns:minmax(0,1.4fr) minmax(260px,.8fr)">
          <div class="panel">${panelHead('Proyectos de DragonBase','database',btn('Nuevo proyecto','newProject()'))}<div class="panelbody">${rt.projects.map(p=>`<div class="projectrow"><div class="projectlogo">${dragonMark()}</div><div class="projectinfo"><strong>${esc(p.name)}</strong><small>${esc(p.slug)} · ${esc(p.database_name)}</small></div><span class="pill">Activo</span><button class="btn small" onclick="switchProject('${esc(p.id)}')">Abrir</button></div>`).join('')}</div></div>
          <div class="panel">${panelHead('Estado de la infraestructura','heart')}<div class="panelbody"><div class="statushead"><span class="dot"></span> PostgreSQL disponible</div><div class="statusdesc" style="margin-top:14px">Conexión local establecida</div><div class="statusmeta">Versión ${esc(engine.postgres_version)}<br>Base de control: ${esc(engine.control_database)}<br>Inicio del servidor: ${esc(engine.started_at)}</div></div></div>
        </div>
        <div class="panel" style="margin-top:14px">${panelHead('Catálogo de tablas del proyecto','table',btn('Ver todas','go(\'tables\')'))}<div class="panelbody"><div class="tablewrap"><table class="data-table"><thead><tr><th>Tabla</th><th>Esquema</th><th>Columnas</th><th>Filas estimadas</th><th>Acción</th></tr></thead><tbody>${rt.tables.slice(0,8).map(t=>`<tr><td><strong>${esc(t.name)}</strong></td><td>${esc(t.schema)}</td><td>${t.columns}</td><td>${Number(t.estimated_rows||0).toLocaleString('es-MX')}</td><td><button class="btn small" onclick="openRealTable('${esc(t.schema)}','${esc(t.name)}')">Abrir</button></td></tr>`).join('')||'<tr><td colspan="5">Este proyecto todavía no contiene tablas.</td></tr>'}</tbody></table></div></div></div>`;
    } catch(e) { content.innerHTML = `${head('Panel Principal','El motor respondió con un error')}${errorPanel(e)}`; }
  }
  function errorPanel(e) { return `<div class="panel"><div class="panelbody"><strong style="color:#ff667d">No se pudo consultar el backend</strong><p class="subtle">${esc(e.message)}</p><button class="btn" onclick="DragonBaseRuntime.retry()">Reintentar</button></div></div>`; }

  async function tablesPage() {
    const content = $('content');
    content.innerHTML = loading();
    try {
      const result = await request(`${projectPath()}/tables`);
      rt.tables = result.items || [];
      content.innerHTML = `${head('Tablas','Explora las tablas reales del proyecto PostgreSQL.',btn('Nueva tabla','newTable()',true,'＋'))}
        <div class="panel"><div class="panelbody"><div class="toolbar"><input class="field" id="realTableSearch" placeholder="Buscar tabla o esquema…" oninput="filterRealTables(this.value)"><span class="spacer"></span><span class="tag">${rt.tables.length} objetos reales</span><button class="btn" onclick="refreshRealTables()">Actualizar</button></div>
        <div class="tablewrap"><table class="data-table" id="realTablesGrid"><thead><tr><th>Nombre</th><th>Esquema</th><th>Tipo</th><th>Columnas</th><th>Filas estimadas</th><th>Acciones</th></tr></thead><tbody>${rt.tables.map(t=>`<tr><td><strong>${esc(t.name)}</strong></td><td>${esc(t.schema)}</td><td><span class="pill">${esc(t.kind)}</span></td><td>${t.columns}</td><td>${Number(t.estimated_rows||0).toLocaleString('es-MX')}</td><td><button class="btn small" onclick="openRealTable('${esc(t.schema)}','${esc(t.name)}')">Abrir tabla</button> <button class="btn small" onclick="openTableSQL('${esc(t.name)}','${esc(t.schema)}')">SQL</button></td></tr>`).join('')||'<tr><td colspan="6" class="subtle">No hay tablas. Crea una nueva para comenzar.</td></tr>'}</tbody></table></div></div></div>
        <div class="panel" style="margin-top:14px">${panelHead('Base de datos activa','database')}<div class="panelbody subtle" style="font-size:11px">Los objetos listados proceden del catálogo PostgreSQL del proyecto seleccionado. Los conteos de esta lista son estimaciones del optimizador; al abrir una tabla se consulta el total exacto.</div></div>`;
    } catch(e) { content.innerHTML = `${head('Tablas','Explorador de PostgreSQL')}${errorPanel(e)}`; }
  }
  window.filterRealTables = (query) => { const q=(query||'').toLowerCase(); document.querySelectorAll('#realTablesGrid tbody tr').forEach(r=>r.style.display=r.textContent.toLowerCase().includes(q)?'':'none'); };
  window.refreshRealTables = () => window.render();

  async function openTable(schema, name) {
    rt.table = {schema,name}; rt.tableTab='data'; rt.offset=0; await renderTableDetail();
  }
  async function renderTableDetail() {
    const content = $('content');
    content.innerHTML = loading(`Abriendo ${rt.table.schema}.${rt.table.name}…`);
    try {
      const p = projectPath();
      const table = await request(`${p}/tables/${encodeURIComponent(rt.table.schema)}/${encodeURIComponent(rt.table.name)}?limit=${rt.pageSize}&offset=${rt.offset}`);
      rt.tableData = table;
      const actions = `<button class="btn" onclick="go('tables')">← Volver a tablas</button> <button class="btn" onclick="openTableSQL('${esc(table.name)}')">${icon('terminal')} Consultar SQL</button> <button class="btn primary" onclick="addRealRow()">＋ Insertar fila</button>`;
      content.innerHTML = `${head(`${table.schema}.${table.name}`,`${Number(table.total_rows).toLocaleString('es-MX')} registros · ${table.columns.length} columnas · PostgreSQL`,actions)}
        <div class="inspector-meta"><div class="mini-stat"><small>Registros</small><strong>${Number(table.total_rows).toLocaleString('es-MX')}</strong></div><div class="mini-stat"><small>Columnas</small><strong>${table.columns.length}</strong></div><div class="mini-stat"><small>Clave primaria</small><strong>${esc((table.primary_key||[]).join(', ')||'No definida')}</strong></div><div class="mini-stat"><small>Origen</small><strong style="color:var(--green)">PostgreSQL real</strong></div></div>
        <div class="panel" style="margin-top:14px"><div class="inspector-tabs"><button class="inspector-tab ${rt.tableTab==='data'?'active':''}" onclick="setRealTableTab('data')">Datos</button><button class="inspector-tab ${rt.tableTab==='structure'?'active':''}" onclick="setRealTableTab('structure')">Estructura</button><button class="inspector-tab ${rt.tableTab==='indexes'?'active':''}" onclick="setRealTableTab('indexes')">Índices</button><button class="inspector-tab ${rt.tableTab==='constraints'?'active':''}" onclick="setRealTableTab('constraints')">Restricciones</button><button class="inspector-tab ${rt.tableTab==='sql'?'active':''}" onclick="setRealTableTab('sql')">SQL</button></div><div class="panelbody" id="realTableTabContent">${renderTableTab(table)}</div></div>`;
    } catch(e) { content.innerHTML = `${head('Explorador de tabla',`${rt.table.schema}.${rt.table.name}`)}${errorPanel(e)}`; }
  }
  function renderTableTab(t) {
    if (rt.tableTab==='structure') return `<div class="tablewrap"><table class="data-table"><thead><tr><th>Columna</th><th>Tipo SQL</th><th>Nullable</th><th>Clave</th><th>Default</th></tr></thead><tbody>${t.columns.map(c=>`<tr><td><strong>${esc(c.name)}</strong></td><td><code>${esc(c.data_type)}${c.udt_name && c.udt_name!==c.data_type?' · '+esc(c.udt_name):''}</code></td><td>${c.nullable?'Sí':'No'}</td><td>${c.primary?'<span class="tag">PRIMARY KEY</span>':c.unique?'<span class="tag">UNIQUE</span>':c.foreign?'<span class="tag">FOREIGN KEY</span>':'—'}</td><td>${esc(c.column_default||'—')}</td></tr>`).join('')}</tbody></table></div>`;
    if (rt.tableTab==='indexes') return t.indexes?.length?`<div class="tablewrap"><table class="data-table"><thead><tr><th>Índice</th><th>Definición</th></tr></thead><tbody>${t.indexes.map(x=>`<tr><td>${esc(x.name)}</td><td><code>${esc(x.definition)}</code></td></tr>`).join('')}</tbody></table></div>`:'<div class="empty">No hay índices.</div>';
    if (rt.tableTab==='constraints') return `<div class="tablewrap"><table class="data-table"><thead><tr><th>Tipo</th><th>Columna</th><th>Referencia</th></tr></thead><tbody>${(t.foreign_keys||[]).map(x=>`<tr><td>FOREIGN KEY</td><td>${esc(x.column)}</td><td>${esc(x.reference)}</td></tr>`).join('')}${(t.primary_key||[]).map(x=>`<tr><td>PRIMARY KEY</td><td>${esc(x)}</td><td>—</td></tr>`).join('')}${t.columns.filter(c=>c.unique).map(x=>`<tr><td>UNIQUE</td><td>${esc(x.name)}</td><td>—</td></tr>`).join('')}</tbody></table></div>`;
    if (rt.tableTab==='sql') return `<div class="sql-message">Consulta generada para esta tabla</div><pre class="codearea" style="white-space:pre-wrap;min-height:90px">SELECT *\nFROM ${esc(t.schema)}.${esc(t.name)}\nLIMIT 100;</pre><button class="btn primary" onclick="openTableSQL('${esc(t.name)}','${esc(t.schema)}')">Abrir en SQL Studio</button>`;
    const cols = t.columns.map(c=>c.name);
    const pk = t.primary_key?.length===1 ? t.primary_key[0] : null;
    const query = (rt.tableFilter || '').toLocaleLowerCase();
    const visibleRows = t.rows.filter(row => !query || cols.some(col => fmt(row[col]).toLocaleLowerCase().includes(query)));
    return `<div class="toolbar"><input class="field" id="realTableFilter" placeholder="Filtrar registros de esta página…" value="${esc(rt.tableFilter)}" oninput="filterRealTableRows(this.value)"><span class="spacer"></span><span id="realTableFilterCount" class="subtle" style="font-size:10px">${visibleRows.length} visibles · ${t.rows.length} en esta página · ${t.total_rows} totales</span></div><div class="tablewrap"><table class="data-table"><thead><tr>${cols.map(c=>`<th>${esc(c)}</th>`).join('')}${pk?'<th>Acciones</th>':''}</tr></thead><tbody>${visibleRows.map(row=>`<tr>${cols.map(c=>`<td>${esc(fmt(row[c]))}</td>`).join('')}${pk?`<td><button class="btn small" onclick="editRealRow('${esc(pk)}','${esc(fmt(row[pk]))}')">Editar</button> <button class="btn small redline" onclick="deleteRealRow('${esc(pk)}','${esc(fmt(row[pk]))}')">Eliminar</button></td>`:''}</tr>`).join('')||`<tr><td colspan="${cols.length+(pk?1:0)}" class="subtle">No hay registros que coincidan con el filtro.</td></tr>`}</tbody></table></div><div class="toolbar" style="justify-content:flex-end"><button class="btn" onclick="changeTablePage(-1)" ${rt.offset===0?'disabled':''}>Anterior</button><button class="btn" onclick="changeTablePage(1)" ${rt.offset+rt.pageSize>=t.total_rows?'disabled':''}>Siguiente</button></div><div class="table-caption">Datos leídos directamente de PostgreSQL. El filtro busca dentro de la página cargada. Si la tabla no tiene clave primaria simple, la edición visual se desactiva; puedes modificarla desde SQL Studio.</div>`;
  }
  window.openRealTable = async (schema, name) => { rt.tableFilter=''; await openTable(schema, name); };
  window.filterRealTableRows = (query) => {
    rt.tableFilter = String(query || '');
    const table = rt.tableData;
    if (!table) return;
    const q = rt.tableFilter.toLocaleLowerCase();
    const cols = table.columns.map(c => c.name);
    let visible = 0;
    document.querySelectorAll('#realTableTabContent tbody tr').forEach(row => {
      const match = !q || row.textContent.toLocaleLowerCase().includes(q);
      row.style.display = match ? '' : 'none';
      if (match) visible++;
    });
    const counter = $('realTableFilterCount');
    if (counter) counter.textContent = `${visible} visibles · ${table.rows.length} en esta página · ${table.total_rows} totales`;
  };
  window.setRealTableTab = async (tab) => { rt.tableTab=tab; await renderTableDetail(); };
  window.changeTablePage = async (direction) => { const total=rt.tableData?.total_rows||0; const next=rt.offset+direction*rt.pageSize; if(next<0||next>=total)return; rt.offset=next; rt.tableFilter=''; await renderTableDetail(); };
  function coerceInput(raw, col) {
    if (raw === '' && col.nullable) return null;
    const type=(col.data_type||'').toLowerCase();
    if (type.includes('boolean')) return raw==='true';
    if (['integer','bigint','smallint','numeric','real','double precision'].includes(type)) return raw===''?null:Number(raw);
    if (type==='json' || type==='jsonb') { try{return JSON.parse(raw)}catch{throw new Error(`El campo ${col.name} necesita JSON válido.`)} }
    return raw;
  }
  window.addRealRow = () => {
    const t=rt.tableData;
    const editable=t.columns.filter(c=>!c.primary&&!c.column_default);
    const fields=editable.map(c=>`<div class="formrow"><label>${esc(c.name)} · ${esc(c.data_type)}</label>${c.data_type==='boolean'?`<select class="field full" id="realrow_${esc(c.name)}"><option value="true">true</option><option value="false">false</option>${c.nullable?'<option value="">NULL</option>':''}</select>`:`<input class="field full" id="realrow_${esc(c.name)}" ${c.nullable?'':'required'} placeholder="${esc(c.data_type)}" ${c.data_type==='json'||c.data_type==='jsonb'?'value="{}"':''}>`}</div>`).join('');
    openModal('Insertar registro en PostgreSQL',fields||'<p class="subtle">Todas las columnas se generan automáticamente. Confirma para insertar.</p>','Insertar',async()=>{
      const values={}; try { editable.forEach(c=>{const el=$(`realrow_${c.name}`); if(el && (el.value!=='' || !c.nullable)) values[c.name]=coerceInput(el.value,c); else if(el && c.nullable && el.value==='') values[c.name]=null; }); await request(`${projectPath()}/tables/${encodeURIComponent(t.schema)}/${encodeURIComponent(t.name)}/rows`,{method:'POST',body:JSON.stringify({values})}); closeModal(); toast('Registro insertado en PostgreSQL'); await renderTableDetail(); }catch(e){showError(e)}
    });
  };
  window.editRealRow = (pk, id) => {
    const t=rt.tableData, row=t.rows.find(r=>String(r[pk])===String(id)); if(!row)return;
    const editable=t.columns.filter(c=>c.name!==pk && !c.identity && !c.generated && !['created_at','updated_at'].includes(c.name));
    const fields=editable.map(c=>`<div class="formrow"><label>${esc(c.name)} · ${esc(c.data_type)}</label>${c.data_type==='boolean'?`<select class="field full" id="editreal_${esc(c.name)}"><option value="true" ${row[c.name]===true?'selected':''}>true</option><option value="false" ${row[c.name]===false?'selected':''}>false</option></select>`:`<input class="field full" id="editreal_${esc(c.name)}" value="${esc(fmt(row[c.name]==null?'':row[c.name]))}">`}</div>`).join('');
    openModal('Editar registro de PostgreSQL',fields,'Guardar cambios',async()=>{
      const values={}; try { editable.forEach(c=>{const el=$(`editreal_${c.name}`);if(el)values[c.name]=coerceInput(el.value,c)});await request(`${projectPath()}/tables/${encodeURIComponent(t.schema)}/${encodeURIComponent(t.name)}/rows/${encodeURIComponent(id)}`,{method:'PATCH',body:JSON.stringify({values})});closeModal();toast('Registro actualizado en PostgreSQL');await renderTableDetail();}catch(e){showError(e)}
    });
  };
  window.deleteRealRow = async (pk,id) => {
    if(!confirm('¿Eliminar definitivamente este registro de PostgreSQL? Esta acción no se puede deshacer.'))return;
    const t=rt.tableData;
    try { await request(`${projectPath()}/tables/${encodeURIComponent(t.schema)}/${encodeURIComponent(t.name)}/rows/${encodeURIComponent(id)}`,{method:'DELETE'});toast('Registro eliminado de PostgreSQL');await renderTableDetail(); }catch(e){showError(e)}
  };

  async function sqlPage() {
    const content=$('content');
    const p = rt.projects.find(x=>x.id===rt.projectId);
    content.innerHTML = `${head('SQL Studio','Ejecuta consultas reales en la base PostgreSQL del proyecto.',`<span class="tag" style="color:var(--green)">POSTGRESQL REAL</span>`)}
      <div class="panel"><div class="panelhead"><div class="paneltitle">${icon('terminal')} Editor SQL</div><span class="subtle" style="font-size:10px">${esc(p?.name||'Proyecto')}</span></div>
      <div class="sql-editor-toolbar"><button class="btn small" onclick="insertRealSQL('select')">SELECT</button><button class="btn small" onclick="insertRealSQL('insert')">INSERT</button><button class="btn small" onclick="insertRealSQL('update')">UPDATE</button><button class="btn small" onclick="insertRealSQL('create')">CREATE TABLE</button><button class="btn small" onclick="formatRealSQL()">Formatear</button><span class="spacer"></span><button class="btn primary" onclick="runRealSQL()">▶ Ejecutar · Ctrl+Enter</button></div>
      <div class="sql-editor-grid"><pre class="sql-lines" id="realSqlLines">1</pre><textarea class="codearea" id="realSqlEditor" spellcheck="false" autocapitalize="off" autocomplete="off">SELECT *\nFROM public.usuarios\nORDER BY id\nLIMIT 100;</textarea></div>
      <div class="panelhead"><div class="paneltitle">${icon('table')} Resultados</div><span id="realSqlMeta" class="subtle" style="font-size:10px">Una sentencia por ejecución · máximo ${MAX_ROWS_PLACEHOLDER} filas visibles</span></div><div class="panelbody" id="realSqlResult"><div class="empty">Ejecuta una consulta para ver los resultados.</div></div></div>
      <div class="panel" style="margin-top:14px"><div class="panelhead"><div class="paneltitle">${icon('clock')} Historial local</div><button class="btn small" onclick="clearRealSQLHistory()">Limpiar</button></div><div class="panelbody" id="realSqlHistory">${renderHistory()}</div></div>
      <p class="table-note" style="margin-top:10px">SQL se ejecuta en la base real del proyecto. Se permite una sentencia por vez, con timeout y bloqueo de comandos administrativos del servidor. CREATE, ALTER, DROP, UPDATE y DELETE pueden modificar o eliminar datos: revisa antes de ejecutar.</p>`;
    const editor=$('realSqlEditor'); editor.addEventListener('input',updateRealSqlLines); editor.addEventListener('scroll',updateRealSqlLines); editor.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();runRealSQL()}}); updateRealSqlLines();
  }
  const MAX_ROWS_PLACEHOLDER='500';
  function updateRealSqlLines(){const e=$('realSqlEditor'),n=$('realSqlLines');if(!e||!n)return;n.textContent=Array.from({length:Math.max(1,e.value.split('\n').length)},(_,i)=>i+1).join('\n');n.scrollTop=e.scrollTop;}
  function renderHistory(){return rt.history.length?`<div class="activity-list">${rt.history.slice(0,15).map((h,i)=>`<button class="sql-history-item" onclick="loadRealSQLHistory(${i})"><strong>${esc(h.command)}</strong> · ${esc(h.sql.slice(0,180))}<span style="float:right;color:#87909c">${esc(h.at)}</span></button>`).join('')}</div>`:'<div class="empty">No hay consultas guardadas en este dispositivo.</div>'}
  window.insertRealSQL=(kind)=>{const templates={select:'SELECT *\nFROM public.usuarios\nORDER BY id\nLIMIT 100;',insert:"INSERT INTO public.usuarios (correo, nombre, rol)\nVALUES ('nuevo@ejemplo.local', 'Nuevo usuario', 'usuario')\nRETURNING *;",update:"UPDATE public.usuarios\nSET rol = 'editor'\nWHERE correo = 'demo@dragonbase.local'\nRETURNING *;",create:'CREATE TABLE public.mi_tabla (\n  id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,\n  nombre TEXT NOT NULL,\n  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()\n);'};const e=$('realSqlEditor');if(e){e.value=templates[kind]||templates.select;updateRealSqlLines();e.focus()}};
  window.formatRealSQL=()=>{const e=$('realSqlEditor');if(!e)return;e.value=e.value.trim().replace(/\s+(FROM|WHERE|ORDER BY|GROUP BY|LIMIT|VALUES|SET|RETURNING|JOIN|ON)\b/gi,'\n$1');updateRealSqlLines();};
  window.runRealSQL=async()=>{
    const editor=$('realSqlEditor'),out=$('realSqlResult'),meta=$('realSqlMeta');if(!editor||!editor.value.trim())return toast('Escribe una consulta SQL','error');
    const started=performance.now();if(meta)meta.textContent='Ejecutando…';if(out)out.innerHTML='<div class="subtle">PostgreSQL está procesando la consulta…</div>';
    try{
      const result=await request(`${projectPath()}/sql/execute`,{method:'POST',body:JSON.stringify({query:editor.value})});
      const elapsed=(performance.now()-started).toFixed(1);
      const cols=result.columns||[],rows=result.rows||[];
      if(out)out.innerHTML=`<div class="tablewrap"><table class="data-table"><thead><tr>${cols.map(c=>`<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${cols.map(c=>`<td>${esc(fmt(r[c]))}</td>`).join('')}</tr>`).join('')||`<tr><td colspan="${Math.max(cols.length,1)}" class="subtle">${cols.length?'La consulta no devolvió filas.':'Sentencia ejecutada correctamente.'}</td></tr>`}</tbody></table></div><div class="table-caption">${esc(result.command)} · ${result.rowCount} fila(s) · ${elapsed} ms ${result.truncated?'· resultado limitado':''}</div>`;
      if(meta)meta.textContent=`${result.command} · ${elapsed} ms`;
      rt.history.unshift({sql:editor.value,command:result.command,at:new Date().toLocaleString('es-MX')});rt.history=rt.history.slice(0,30);localStorage.setItem('dragonbase_sql_history',JSON.stringify(rt.history));const h=$('realSqlHistory');if(h)h.innerHTML=renderHistory();toast(`${result.command} ejecutado en PostgreSQL`);
    }catch(e){if(meta)meta.textContent='Error SQL';if(out)out.innerHTML=`<div class="sql-message error">${esc(e.message)}</div>`;toast(e.message,'error')}
  };
  window.loadRealSQLHistory=(index)=>{const item=rt.history[index];if(item&&$('realSqlEditor')){$('realSqlEditor').value=item.sql;updateRealSqlLines()}};
  window.clearRealSQLHistory=()=>{if(!confirm('¿Limpiar el historial local de consultas?'))return;rt.history=[];localStorage.removeItem('dragonbase_sql_history');const h=$('realSqlHistory');if(h)h.innerHTML=renderHistory()};

  window.openTableSQL=(name,schema='public')=>{state.page='sql';window.render();setTimeout(()=>{const e=$('realSqlEditor');if(e){e.value=`SELECT *\nFROM ${schema}.${name}\nLIMIT 100;`;updateRealSqlLines()}},30)};
  window.newProject=()=>openModal('Crear proyecto PostgreSQL',`<div class="formrow"><label for="realProjectName">Nombre del proyecto</label><input class="field full" id="realProjectName" placeholder="ej. mi-aplicacion" maxlength="60"></div><p class="table-note">Se creará una base de datos PostgreSQL independiente para este proyecto.</p>`,'Crear proyecto',async()=>{const name=$('realProjectName')?.value.trim();if(!name)return toast('Escribe un nombre','error');try{const target=rt.platformToken?`/platform/organizations/${encodeURIComponent(rt.organizationId)}/projects`:'/projects';if(rt.platformToken&&!rt.organizationId)throw new Error('Primero crea o selecciona una organización en DragonBase Platform.');const p=await request(target,{method:'POST',body:JSON.stringify({name})});rt.projects.push(p);rt.projectId=p.id;sessionStorage.setItem('dragonbase_project_id',p.id);state.project=p.id;state.projects=rt.projects.map(x=>({id:x.id,name:x.name}));closeModal();window.render();toast(`Proyecto ${name} creado con su propia base PostgreSQL`)}catch(e){showError(e)}});

  window.newTable=()=>openModal('Crear tabla PostgreSQL',`<div class="formrow"><label for="realTableName">Nombre de la tabla</label><input class="field full" id="realTableName" placeholder="ej. productos" maxlength="63"></div><div class="formrow"><label for="realTableSchema">Esquema</label><select class="field full" id="realTableSchema"><option value="public">public</option><option value="app">app</option></select></div><p class="table-note">Se agregará una clave primaria BIGINT autoincremental y created_at. Después puedes añadir columnas desde SQL Studio.</p>`,'Crear tabla',async()=>{const name=$('realTableName')?.value.trim(),schema=$('realTableSchema')?.value||'public';if(!name)return toast('Escribe un nombre','error');try{await request(`${projectPath()}/tables`,{method:'POST',body:JSON.stringify({name,schema,columns:[]})});closeModal();toast(`Tabla ${schema}.${name} creada en PostgreSQL`);window.render()}catch(e){showError(e)}});
  window.switchProject=async(id)=>{
    if(!rt.projects.some(p=>p.id===id))return;
    rt.projectId=id; sessionStorage.setItem('dragonbase_project_id',id); state.project=id; rt.offset=0; rt.table=null; rt.tableData=null;
    fillProjectSelect(); window.render();
  };
  // The legacy Studio registered its own demo-only projectSelect listener before
  // this bridge loaded. Keep it for visual fallback, then synchronize the real
  // backend context so every following API request targets the selected project.
  $('projectSelect')?.addEventListener('change', event => {
    const selectedId=event.target.value;
    if(selectedId && selectedId!==rt.projectId) window.switchProject(selectedId);
  });
  function emptyProjectPage(label){$('content').innerHTML=`${head(label,'Selecciona o crea un proyecto para continuar.',btn('Nuevo Proyecto','newProject()',true,'＋'))}<div class="panel"><div class="panelbody" style="padding:30px;text-align:center"><h2 style="font-size:18px;margin:0 0 8px">Todavía no hay un proyecto activo</h2><p class="subtle">El motor PostgreSQL 19 está conectado. Crea un proyecto para habilitar esta sección.</p><button class="btn primary" onclick="newProject()">Crear proyecto</button></div></div>`}
  window.go=(page)=>{if(!pages[page])return;state.page=page;rt.table=null;window.render();toggleSidebar(false);$('content').scrollTop=0};
  window.render=()=>{
    document.querySelectorAll('.navitem').forEach(b=>b.classList.toggle('active',b.dataset.page===state.page));
    fillProjectSelect();
    if(!rt.authenticated){return;}
    if(state.page==='dashboard'){dashboard();return;}
    if(state.page==='tables'){if(!rt.projectId){emptyProjectPage('Tablas');return;}tablesPage();return;}
    if(state.page==='sql'){if(!rt.projectId){emptyProjectPage('SQL Studio');return;}sqlPage();return;}
    if(state.page==='database'){
      const c=$('content');const v=rt.health?.postgresql||'19 (sin confirmar)';c.innerHTML=`${head('Database Engine','Instancias y bases de datos persistidas en PostgreSQL 19.',btn('Abrir tablas','go(\'tables\')',true))}<div class="panel">${panelHead('Instancia local','server')}<div class="panelbody"><p><strong>Motor:</strong> PostgreSQL ${esc(v)}</p><p class="subtle">Cada proyecto DragonBase se provisiona en una base PostgreSQL independiente. El plano de control reside en control.projects.</p><div class="tag">Servicio nativo de Windows · Solo loopback</div></div></div>`;return;
    }
    const original=window.__dragonbaseOriginalRender;
    if(original){original();const c=$('content');c.insertAdjacentHTML('afterbegin','<div class="table-note" style="margin-bottom:12px">Este módulo todavía conserva controles visuales de la maqueta. Sus operaciones reales se conectarán en fases posteriores.</div>');}
  };
  function showConnectionState(title, description) {
    const content = $('content');
    if (!content) return;
    content.innerHTML = `${head(title, description, btn('Reintentar conexión','window.DragonBaseRuntime.retry()',true,'↻'))}
      <div class="panel"><div class="panelbody" style="padding:28px;display:flex;align-items:center;gap:16px">
        <div class="projectlogo" style="width:48px;height:48px;flex:0 0 48px">${dragonMark()}</div>
        <div><strong>Datos reales protegidos</strong><p class="subtle" style="margin:5px 0 0">El Studio no mostrará datos de demostración como si fueran información de PostgreSQL. Cuando la conexión y la autenticación estén listas, aquí aparecerán tus proyectos y tablas reales.</p></div>
      </div></div>`;
  }
  rt.retry=async()=>{try{await connect(true);window.render();toast('Conexión restablecida')}catch(e){showError(e)}};
  window.addEventListener('DOMContentLoaded', async()=>{
    try{
      const health=await fetch('/api/v1/health').then(r=>{if(!r.ok)throw new Error('Engine no disponible');return r.json()});
      rt.online=true;rt.health=health;
      if(rt.platformToken || rt.key){try{await connect();window.render();}catch(e){rt.key='';sessionStorage.removeItem('dragonbase_admin_key');status('Motor disponible · autentícate',false);showConnectionState('Motor disponible · falta autenticación','El servicio PostgreSQL 19 responde. Inicia sesión en DragonBase Platform o utiliza la llave administrativa local.');authPrompt(e.message);}}
      else {status(`PostgreSQL ${health.postgresql} · Requiere llave`,false);showConnectionState('Motor disponible · autenticación requerida','Inicia sesión en DragonBase Platform o utiliza la llave administrativa local para consultar proyectos.');authPrompt();}
    }catch(e){status('Sin conexión con DragonBase Engine',false);showConnectionState('DragonBase está desconectado','No se pudo contactar la API local. Comprueba que PostgreSQL 19 y DragonBase API estén iniciados y vuelve a intentar.');console.warn('DragonBase backend no detectado:',e.message);}
  });
})();
