/* DragonBase v0.9 Studio service screens. Keeps the approved dark/cherry-red shell. */
(() => {
  'use strict';
  window.DragonBaseModulesBuild = '0.10.0-studio';
  const rt = window.DragonBaseRuntime;
  if (!rt) { console.error('DragonBase modules: DragonBaseRuntime was not initialized.'); return; }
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
  const fmt = (v) => v == null ? '—' : (typeof v === 'object' ? JSON.stringify(v) : String(v));
  const clientKeyName = 'dragonbase_public_api_key';
  const clientTokenName = 'dragonbase_user_access_token';
  const clientKey = () => sessionStorage.getItem(clientKeyName) || '';
  const clientToken = () => sessionStorage.getItem(clientTokenName) || '';
  const path = () => `/projects/${encodeURIComponent(rt.projectId)}`;
  const panel = (title, body, action='') => `<section class="panel"><div class="panelhead"><div class="paneltitle">${esc(title)}</div>${action}</div><div class="panelbody">${body}</div></section>`;
  const pageHead = (title, desc, action='') => `<div class="pagehead"><div class="titleblock"><h1>${esc(title)}</h1><p>${esc(desc)}</p></div><div class="headactions">${action}</div></div>`;
  const table = (headers, rows) => `<div class="tablewrap"><table class="data-table"><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.length?rows.map(r=>`<tr>${r.map(v=>`<td>${v}</td>`).join('')}</tr>`).join(''):`<tr><td colspan="${headers.length}" class="subtle">Sin registros.</td></tr>`}</tbody></table></div>`;
  const note = (text, kind='') => `<div class="sql-message ${kind}">${esc(text)}</div>`;
  const isLive = node => Boolean(node && node !== EMPTY_DOM_TARGET && node.isConnected);
  const setHTML = (id, html) => { const node=$(id); if (!isLive(node)) return false; node.innerHTML=html; return true; };
  const setText = (id, value) => { const node=$(id); if (!isLive(node)) return false; node.textContent=String(value ?? ''); return true; };
  const project = () => rt.projectId;
  let pendingSecureReportId = null;
  async function request(pathname, options={}) { return rt.request(pathname, options); }
  function activeNav(page) { document.querySelectorAll('.navitem').forEach(b=>b.classList.toggle('active',b.dataset.page===page)); }
  function showError(e) { toast(e?.message || 'Error en DragonBase', 'error'); }
  function requireProject() { if (!project()) throw new Error('Selecciona un proyecto.'); }
  function keyHeaders(extra={}) { const h = new Headers(extra); if(clientKey()) h.set('X-DragonBase-API-Key',clientKey()); if(clientToken())h.set('Authorization',`Bearer ${clientToken()}`); return h; }
  function openForm(title, html, label, callback) { openModal(title, html, label, callback); }

  async function apiKeysPage() {
    const c=$('content'); c.innerHTML=pageHead('API Keys','Administra credenciales públicas y de servidor para cada proyecto.',`<button class="btn primary" onclick="dbCreateApiKey()">＋ Crear API Key</button>`)+panel('Credenciales del proyecto',`<div class="subtle" style="margin-bottom:10px">Las llaves se muestran completas únicamente al crearlas. DragonBase guarda hashes, no los secretos originales.</div><div id="dbApiKeys">Cargando llaves…</div>`);
    try { const r=await request(`${path()}/api-keys`); $('dbApiKeys').innerHTML=table(['Etiqueta','Tipo','Prefijo','Permisos','Último uso','Estado','Acción'],(r.items||[]).map(k=>[
      esc(k.label),esc(k.kind==='service'?'Service':'Public'),`<code>${esc(k.key_prefix)}</code>`,esc((k.scopes||[]).join(', ')),esc(k.last_used_at||'Nunca'),k.revoked_at?'<span class="pill">Revocada</span>':'<span class="pill success">Activa</span>',k.revoked_at?'—':`<button class="btn small danger" onclick="dbRevokeApiKey('${esc(k.id)}')">Revocar</button>`])); }
    catch(e){$('dbApiKeys').innerHTML=note(e.message,'error')}
  }
  window.dbCreateApiKey=()=>openForm('Crear API Key',`<div class="formrow"><label>Nombre</label><input id="dbKeyLabel" class="field full" placeholder="Aplicación web"></div><div class="formrow"><label>Tipo de llave</label><select id="dbKeyKind" class="field full"><option value="public">Public — cliente / frontend</option><option value="service">Service — servidor privado</option></select></div><div class="formrow"><label>Permisos (uno por línea; vacío = conjunto estándar)</label><textarea id="dbKeyScopes" class="field full" rows="5" placeholder="data:read&#10;data:write&#10;auth:signup&#10;auth:login&#10;storage:read&#10;storage:write&#10;realtime:connect"></textarea></div><p class="table-note">La service key es privilegiada: nunca la incluyas en código de navegador.</p>`,'Crear llave',async()=>{const label=$('dbKeyLabel').value.trim(),kind=$('dbKeyKind').value,scopes=$('dbKeyScopes').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);if(!label)return toast('Escribe un nombre','error');try{const out=await request(`${path()}/api-keys`,{method:'POST',body:JSON.stringify({label,kind,scopes})});if(out.kind==='public')sessionStorage.setItem(clientKeyName,out.key);closeModal();openForm('Copia tu API Key',`<p class="table-note">Esta es la única ocasión en que se mostrará completa. Guárdala en un gestor de secretos.</p><textarea id="dbNewApiKey" class="field full" rows="3" readonly>${esc(out.key)}</textarea><p><strong>${esc(out.kind)}</strong> · ${esc(out.label)}</p>`,'Copiar llave',()=>{navigator.clipboard.writeText($('dbNewApiKey').value).then(()=>toast('API Key copiada')).catch(()=>toast('Selecciona y copia la llave manualmente'))});apiKeysPage();}catch(e){showError(e)}});
  window.dbRevokeApiKey=async(id)=>{if(!confirm('¿Revocar esta API Key? Las aplicaciones que la usan dejarán de conectarse.'))return;try{await request(`${path()}/api-keys/${encodeURIComponent(id)}`,{method:'DELETE'});toast('API Key revocada');apiKeysPage()}catch(e){showError(e)}};

  async function authUsersPage(){
    const c=$('content');
    c.innerHTML=pageHead('Autenticación','Cuentas, contraseñas protegidas, JWT y sesiones del proyecto.')+
      panel('Prueba de autenticación de cliente',`<div class="formrow"><label>Public API Key</label><input id="dbAuthClientKey" class="field full" type="password" value="${esc(clientKey())}" placeholder="dbs_live_…"></div><div class="formrow"><label>Nombre para registro</label><input id="dbAuthName" class="field full" placeholder="Nombre visible"></div><div class="formrow"><label>Correo</label><input id="dbAuthEmail" class="field full" type="email" placeholder="usuario@ejemplo.com"></div><div class="formrow"><label>Contraseña (mínimo 12 caracteres)</label><input id="dbAuthPassword" class="field full" type="password" minlength="12"></div><div class="toolbar"><button class="btn primary" onclick="dbAuthSignup()">Registrar cuenta</button><button class="btn" onclick="dbAuthLogin()">Iniciar sesión</button><button class="btn" onclick="dbAuthMe()">Comprobar sesión</button><button class="btn danger" onclick="dbAuthLogout()">Cerrar sesión</button></div><div id="dbAuthClientResult" class="table-note" style="margin-top:10px">${clientToken()?'Hay un token de acceso guardado en esta sesión del navegador.':'No hay una sesión de cliente guardada.'}</div><p class="table-note">Esta prueba crea cuentas reales en el proyecto seleccionado. La API Key pública puede usarse en frontend; nunca pegues aquí una Service API Key ni la publiques.</p>`)+
      panel('Usuarios registrados','<div id="dbAuthUsers">Consultando usuarios…</div>');
    try{const r=await request(`${path()}/auth/users`);$('dbAuthUsers').innerHTML=table(['Correo','Nombre','Rol','Estado','Creación','Acción'],(r.items||[]).map(u=>[esc(u.email),esc(u.display_name),esc(u.app_role),u.disabled?'<span class="pill">Deshabilitado</span>':'<span class="pill success">Activo</span>',esc(new Date(u.created_at).toLocaleString('es-MX')),`<button class="btn small ${u.disabled?'':'danger'}" onclick="dbAuthToggleUser('${esc(u.id)}',${!u.disabled})">${u.disabled?'Habilitar':'Deshabilitar'}</button>`]));}catch(e){$('dbAuthUsers').innerHTML=note(e.message,'error')}
  }
  function dbClientHeaders(){const key=$('dbAuthClientKey')?.value.trim()||clientKey();if(!key)throw new Error('Introduce una Public API Key del proyecto.');sessionStorage.setItem(clientKeyName,key);return {'X-DragonBase-API-Key':key,'Content-Type':'application/json'};}
  async function dbAuthCall(route,body){const response=await fetch(`${rt.apiBase}${route}`,{method:'POST',headers:dbClientHeaders(),body:JSON.stringify(body)});const data=await response.json().catch(()=>({}));if(!response.ok)throw new Error(data.detail||`HTTP ${response.status}`);return data;}
  function authResult(text,isError=false){const out=$('dbAuthClientResult');if(out)out.innerHTML=note(text,isError?'error':'');}
  window.dbAuthSignup=async()=>{try{const result=await dbAuthCall(`/public/${encodeURIComponent(project())}/auth/signup`,{email:$('dbAuthEmail').value.trim(),password:$('dbAuthPassword').value,display_name:$('dbAuthName').value.trim()});sessionStorage.setItem(clientTokenName,result.access_token);sessionStorage.setItem('dragonbase_refresh_token',result.refresh_token);authResult(`Cuenta creada: ${result.user.email}. Token de acceso guardado en sessionStorage.`);authUsersPage();}catch(e){authResult(e.message,true)}};
  window.dbAuthLogin=async()=>{try{const result=await dbAuthCall(`/public/${encodeURIComponent(project())}/auth/login`,{email:$('dbAuthEmail').value.trim(),password:$('dbAuthPassword').value});sessionStorage.setItem(clientTokenName,result.access_token);sessionStorage.setItem('dragonbase_refresh_token',result.refresh_token);authResult(`Sesión iniciada para ${result.user.email}. Token guardado en sessionStorage.`);}catch(e){authResult(e.message,true)}};
  window.dbAuthMe=async()=>{try{const token=clientToken();if(!token)throw new Error('Primero inicia sesión.');const r=await fetch(`${rt.apiBase}/auth/me`,{headers:{Authorization:`Bearer ${token}`}});const data=await r.json();if(!r.ok)throw new Error(data.detail||'Sesión no válida.');authResult(`Sesión activa: ${data.user.email} · rol ${data.user.app_role||data.user.role||'authenticated'}.`);}catch(e){authResult(e.message,true)}};
  window.dbAuthLogout=async()=>{try{const refresh=sessionStorage.getItem('dragonbase_refresh_token');if(refresh)await dbAuthCall(`/public/${encodeURIComponent(project())}/auth/logout`,{refresh_token:refresh});sessionStorage.removeItem(clientTokenName);sessionStorage.removeItem('dragonbase_refresh_token');authResult('Sesión cerrada.');}catch(e){authResult(e.message,true)}};
  window.dbAuthToggleUser=async(id,disabled)=>{if(!confirm(`${disabled?'¿Deshabilitar':'¿Habilitar'} esta cuenta?`))return;try{await request(`${path()}/auth/users/${encodeURIComponent(id)}`,{method:'PATCH',body:JSON.stringify({disabled})});toast(disabled?'Cuenta deshabilitada y sesiones revocadas':'Cuenta habilitada');authUsersPage()}catch(e){showError(e)}};

  async function storagePage(){
    const c=$('content');
    c.innerHTML=pageHead('Storage','Buckets y objetos guardados en el almacenamiento local de DragonBase.',`<button class="btn primary" onclick="dbCreateBucket()">＋ Crear bucket</button>`)+panel('Buckets de almacenamiento','<div id="dbBuckets"><div class="skeleton">Consultando PostgreSQL…</div></div>');
    const target=$('dbBuckets');
    try{
      const r=await request(`${path()}/storage/buckets`);
      if(!isLive(target)) return;
      const items=Array.isArray(r.items)?r.items:[];
      target.innerHTML=items.length
        ? table(['Nombre','Visibilidad','Límite','Tipos MIME','Acciones'],items.map(b=>[
            `<strong>${esc(b.name)}</strong>`,
            b.public?'<span class="pill success">Público</span>':'<span class="pill">Privado</span>',
            `${(Number(b.max_file_size||0)/1024/1024).toFixed(1)} MB`,
            esc((b.allowed_mime_types||[]).join(', ')||'Todos'),
            `<button class="btn small" onclick="dbOpenBucket('${esc(b.name)}')">Ver archivos</button> <button class="btn small danger" onclick="dbDeleteBucket('${esc(b.name)}')">Eliminar</button>`
          ]))
        : `<div class="empty-state"><strong>No hay buckets todavía</strong><p class="subtle">Crea un bucket para almacenar archivos en el entorno local de este proyecto.</p><button class="btn primary" onclick="dbCreateBucket()">＋ Crear primer bucket</button></div>`;
      target.insertAdjacentHTML('beforeend',`<p class="table-note">${items.length} bucket(s) · almacenamiento local persistente · los objetos privados requieren autorización.</p>`);
    }catch(e){
      if(!isLive(target)) return;
      target.innerHTML=note(e.message,'error')+`<div class="toolbar"><button class="btn" onclick="window.dbRefreshStorage()">Reintentar</button></div>`;
    }
  }
  window.dbRefreshStorage=()=>storagePage();

  window.dbCreateBucket=()=>openForm('Crear bucket',`<div class="formrow"><label>Nombre (minúsculas, números, punto, guion)</label><input id="dbBucketName" class="field full" placeholder="imagenes"></div><div class="formrow"><label>Visibilidad</label><select id="dbBucketPublic" class="field full"><option value="false">Privado</option><option value="true">Público</option></select></div><div class="formrow"><label>Tamaño máximo en MB</label><input id="dbBucketSize" class="field full" type="number" min="1" max="250" value="25"></div><div class="formrow"><label>MIME permitidos (separados por coma; vacío = todos)</label><input id="dbBucketMime" class="field full" placeholder="image/png,image/jpeg"></div>`,'Crear bucket',async()=>{const name=$('dbBucketName').value.trim(),mimes=$('dbBucketMime').value.split(',').map(x=>x.trim()).filter(Boolean);try{await request(`${path()}/storage/buckets`,{method:'POST',body:JSON.stringify({name,public:$('dbBucketPublic').value==='true',max_file_size:Number($('dbBucketSize').value)*1024*1024,allowed_mime_types:mimes})});closeModal();storagePage();toast('Bucket creado')}catch(e){showError(e)}});
  window.dbDeleteBucket=async(name)=>{if(!confirm(`¿Eliminar el bucket ${name} y todos sus archivos?`))return;try{const r=await request(`${path()}/storage/buckets/${encodeURIComponent(name)}`,{method:'DELETE'});toast(`Bucket eliminado · ${r.objects} objetos`);storagePage()}catch(e){showError(e)}};
  window.dbOpenBucket=async(name)=>{if(!clientKey())return openForm('Clave pública de Storage',`<div class="formrow"><label>Public API Key</label><input id="dbClientKey" class="field full" type="password"></div>`,'Conectar',()=>{sessionStorage.setItem(clientKeyName,$('dbClientKey').value.trim());closeModal();dbOpenBucket(name)});try{const res=await fetch(`${rt.apiBase}/public/${encodeURIComponent(project())}/storage/${encodeURIComponent(name)}`,{headers:keyHeaders()});const data=await res.json();if(!res.ok)throw new Error(data.detail||'Error Storage');const rows=(data.items||[]).map(o=>[esc(o.object_key),esc(o.content_type),`${o.size_bytes} bytes`,esc(String(o.etag||'').slice(0,12)),esc(new Date(o.created_at).toLocaleString('es-MX'))]);openForm(`Objetos · ${name}`,`${table(['Ruta','Tipo','Tamaño','ETag','Creado'],rows)}<div class="formrow"><label>Archivo nuevo</label><input id="dbStorageFile" class="field full" type="file"></div><div class="formrow"><label>Ruta del objeto</label><input id="dbStoragePath" class="field full" placeholder="carpeta/archivo.png"></div><p class="table-note">Subida multipart con límite configurado en el bucket.</p>`,'Subir archivo',async()=>{const file=$('dbStorageFile').files[0],key=$('dbStoragePath').value.trim();if(!file||!key)return toast('Selecciona un archivo y una ruta','error');const form=new FormData();form.append('file',file);const res=await fetch(`${rt.apiBase}/public/${encodeURIComponent(project())}/storage/${encodeURIComponent(name)}/${key.split('/').map(encodeURIComponent).join('/')}`,{method:'PUT',headers:keyHeaders(),body:form});const out=await res.json();if(!res.ok)throw new Error(out.detail||'No se pudo subir');closeModal();toast('Archivo almacenado');dbOpenBucket(name)});}catch(e){showError(e)}};

  async function rlsPage(){const c=$('content');c.innerHTML=pageHead('Políticas RLS','Row-Level Security aplicado dentro de PostgreSQL.',`<button class="btn primary" onclick="dbNewPolicy()">＋ Nueva política</button>`)+panel('Políticas instaladas','<div id="dbPolicies">Cargando políticas de PostgreSQL…</div>');try{const r=await request(`${path()}/rls`);$('dbPolicies').innerHTML=table(['Esquema','Tabla','Política','Operación','USING','WITH CHECK','Eliminar'],(r.items||[]).map(p=>[esc(p.schema),esc(p.table),esc(p.name),esc(p.command),`<code>${esc(p.using||'—')}</code>`,`<code>${esc(p.with_check||'—')}</code>`,`<button class="btn small danger" onclick="dbDeletePolicy('${esc(p.schema)}','${esc(p.table)}','${esc(p.name)}')">Eliminar</button>`]));}catch(e){$('dbPolicies').innerHTML=note(e.message,'error')}}
  window.dbNewPolicy=()=>openForm('Nueva política RLS',`<div class="formrow"><label>Tabla</label><input id="dbRlsTable" class="field full" value="usuarios"></div><div class="formrow"><label>Esquema</label><input id="dbRlsSchema" class="field full" value="public"></div><div class="formrow"><label>Nombre de política</label><input id="dbRlsName" class="field full" placeholder="usuarios_solo_propietario"></div><div class="formrow"><label>Comando</label><select id="dbRlsCommand" class="field full"><option>SELECT</option><option>INSERT</option><option>UPDATE</option><option>DELETE</option><option>ALL</option></select></div><div class="formrow"><label>Regla</label><select id="dbRlsMode" class="field full"><option value="public_read">Lectura pública</option><option value="authenticated">Solo autenticados</option><option value="owner">Solo propietario (columna)</option><option value="service_role">Solo service key</option><option value="app_role">Rol de usuario de aplicación</option></select></div><div class="formrow"><label>Columna owner (solo regla propietario)</label><input id="dbRlsOwner" class="field full" placeholder="user_id"></div><div class="formrow"><label>Rol de aplicación (solo regla app_role)</label><input id="dbRlsAppRole" class="field full" placeholder="admin"></div><p class="table-note">La política se crea realmente en PostgreSQL. Al habilitar RLS, la tabla aplica denegación por defecto si no hay una política que permita la operación.</p>`,'Crear política',async()=>{try{const out=await request(`${path()}/rls`,{method:'POST',body:JSON.stringify({schema:$('dbRlsSchema').value.trim(),table:$('dbRlsTable').value.trim(),name:$('dbRlsName').value.trim(),command:$('dbRlsCommand').value,mode:$('dbRlsMode').value,owner_column:$('dbRlsOwner').value.trim()||null,app_role:$('dbRlsAppRole').value.trim()||null})});closeModal();toast(`Política ${out.name} creada`);rlsPage()}catch(e){showError(e)}});
  window.dbDeletePolicy=async(schema,table,name)=>{if(!confirm(`¿Eliminar la política ${name}?`))return;try{await request(`${path()}/rls/${encodeURIComponent(schema)}/${encodeURIComponent(table)}/${encodeURIComponent(name)}`,{method:'DELETE'});rlsPage();toast('Política eliminada')}catch(e){showError(e)}};

  async function metricsPage(){
    const c=$('content');
    c.innerHTML=pageHead('Métricas','Uso real de PostgreSQL para el proyecto activo.')+
      `<div class="kpis" id="dbMetrics"><div class="subtle">Consultando estadísticas…</div></div>`+
      panel('Actividad por tabla','<div id="dbMetricTables">Consultando tablas…</div>');
    const cards=$('dbMetrics'), target=$('dbMetricTables');
    try{
      const r=await request(`${path()}/metrics`);
      if(!isLive(cards)) return;
      cards.innerHTML=[
        ['Tamaño de base',esc(r.pretty)],
        ['Tablas',esc(r.count)],
        ['Filas estimadas',Number(r.estimated_rows||0).toLocaleString('es-MX')],
        ['Inserciones',Number(r.inserted||0).toLocaleString('es-MX')],
        ['Actualizaciones',Number(r.updated||0).toLocaleString('es-MX')],
        ['Eliminaciones',Number(r.deleted||0).toLocaleString('es-MX')]
      ].map(([k,v])=>`<div class="kpi"><div class="kpi-label">${k}</div><div class="kpi-value">${v}</div></div>`).join('');
      if(isLive(target)){
        const rows=(r.table_stats||[]).map(t=>[
          `<strong>${esc(t.schema)}.${esc(t.table)}</strong>`,
          Number(t.estimated_rows||0).toLocaleString('es-MX'),
          Number(t.inserted||0).toLocaleString('es-MX'),
          Number(t.updated||0).toLocaleString('es-MX'),
          Number(t.deleted||0).toLocaleString('es-MX'),
          esc(t.size_pretty||'—')
        ]);
        target.innerHTML=table(['Tabla','Filas aprox.','INSERT','UPDATE','DELETE','Tamaño'],rows);
      }
    }catch(e){
      if(isLive(cards)) cards.innerHTML=note(e.message,'error')+`<button class="btn" onclick="window.dbRefreshMetrics()">Reintentar</button>`;
      if(isLive(target)) target.innerHTML=note(e.message,'error');
    }
  }
  window.dbRefreshMetrics=()=>metricsPage();

  async function auditPage(){
    const c=$('content');
    c.innerHTML=pageHead('Auditoría','Eventos administrativos persistidos en DragonBase Control.')+panel('Registro de auditoría','<div id="dbAudit">Cargando eventos…</div>');
    const target=$('dbAudit');
    try{
      const r=await request(`${path()}/audit`);
      if(!isLive(target)) return;
      target.innerHTML=table(['Fecha','Actor','Acción','Entidad','Detalles'],(r.items||[]).map(x=>[
        esc(new Date(x.created_at).toLocaleString('es-MX')),esc(x.actor_id||x.actor||'—'),
        esc(x.action),esc(x.resource_type||x.entity||'—'),`<code>${esc(JSON.stringify(x.metadata||x.details||{}))}</code>`
      ]));
    }catch(e){if(isLive(target))target.innerHTML=note(e.message,'error');}
  }

  async function migrationsPage(){
    const c=$('content');
    c.innerHTML=pageHead('Migraciones','Versiona cambios de esquema y aplica scripts SQL transaccionales.',`<button class="btn primary" onclick="dbNewMigration()">＋ Nueva migración</button>`)+panel('Migraciones del proyecto','<div id="dbMigrations">Consultando historial…</div>');
    const target=$('dbMigrations');
    try{
      const r=await request(`${path()}/migrations`);
      if(!isLive(target)) return;
      target.innerHTML=table(['Versión','Nombre','Checksum','Estado','Creada','Acción'],(r.items||[]).map(m=>[
        esc(m.version),esc(m.name),`<code>${esc(String(m.checksum||'').slice(0,12))}</code>`,
        m.status==='applied'?'<span class="pill success">Aplicada</span>':'<span class="pill">Pendiente</span>',
        esc(m.created_at?new Date(m.created_at).toLocaleString('es-MX'):'—'),
        m.status==='applied'?'—':`<button class="btn small" onclick="dbApplyMigration('${esc(m.version)}')">Aplicar</button>`
      ]));
    }catch(e){if(isLive(target))target.innerHTML=note(e.message,'error');}
  }
  window.dbNewMigration=()=>openForm('Crear migración SQL',`<div class="formrow"><label>Versión única</label><input id="dbMigrationVersion" class="field full" placeholder="0002"></div><div class="formrow"><label>Nombre</label><input id="dbMigrationName" class="field full" placeholder="add_profile_table"></div><div class="formrow"><label>SQL</label><textarea id="dbMigrationSql" class="field full" rows="10" placeholder="CREATE TABLE..."></textarea></div><p class="table-note">La migración se registra con SHA-256 y se aplica dentro de una transacción. Haz respaldo antes de cambios destructivos.</p>`,'Guardar migración',async()=>{try{await request(`${path()}/migrations`,{method:'POST',body:JSON.stringify({version:$('dbMigrationVersion').value.trim(),name:$('dbMigrationName').value.trim(),sql:$('dbMigrationSql').value})});closeModal();migrationsPage();toast('Migración registrada')}catch(e){showError(e)}});
  window.dbApplyMigration=async(version)=>{if(!confirm(`¿Aplicar la migración ${version} en PostgreSQL?`))return;try{const r=await request(`${path()}/migrations/${encodeURIComponent(version)}/apply`,{method:'POST'});toast(`Migración aplicada · ${r.statements||0} sentencias`);migrationsPage()}catch(e){showError(e)}};

  async function documentDbPage(){const c=$('content');c.innerHTML=pageHead('Document DB','Colecciones de documentos JSONB con aislamiento por propietario.')+panel('Compatibilidad documental',`<p>DragonBase almacena documentos JSONB dentro de PostgreSQL. Cada registro pertenece a un usuario autenticado y las políticas RLS aplican el aislamiento.</p><div class="formrow"><label>Public API Key</label><input id="dbDocKey" class="field full" type="password" placeholder="dbs_live_…"></div><div class="formrow"><label>Access Token del usuario</label><input id="dbDocToken" class="field full" type="password" placeholder="JWT de /auth/login"></div><div class="formrow"><label>Colección</label><input id="dbDocCollection" class="field full" value="profiles"></div><button class="btn primary" onclick="dbConnectDocs()">Consultar documentos</button><div id="dbDocResult" style="margin-top:12px"></div>`);}
  window.dbConnectDocs=async()=>{const key=$('dbDocKey').value.trim(),token=$('dbDocToken').value.trim(),collection=$('dbDocCollection').value.trim();if(!key||!token)return toast('Se requiere API Key y Access Token','error');sessionStorage.setItem(clientKeyName,key);sessionStorage.setItem(clientTokenName,token);try{const res=await fetch(`${rt.apiBase}/public/${encodeURIComponent(project())}/documents/${encodeURIComponent(collection)}`,{headers:keyHeaders()});const data=await res.json();if(!res.ok)throw new Error(data.detail||'No se pudo consultar Document DB');$('dbDocResult').innerHTML=table(['Document ID','Datos','Actualizado'],(data.items||[]).map(d=>[esc(d.document_id),`<code>${esc(JSON.stringify(d.data))}</code>`,esc(new Date(d.updated_at).toLocaleString('es-MX'))]));}catch(e){$('dbDocResult').innerHTML=note(e.message,'error')}};

  async function realtimePage(){
    const c=$('content');
    c.innerHTML=pageHead('Realtime','Flujo de cambios PostgreSQL capturados mediante triggers y WebSocket.')+
      panel('Conexión en tiempo real',`<p class="subtle">Este canal transmite metadatos de cambios, no filas completas. En esta versión, la conexión requiere una Service API Key en un entorno servidor confiable. El ticket es de un solo uso y expira en 60 segundos. No pegues una Service Key en una página pública.</p><div class="formrow"><label>Service API Key (solo entorno local confiable)</label><input id="dbRealtimeKey" class="field full" type="password" autocomplete="off" placeholder="dbs_live_…"></div><button class="btn primary" onclick="dbStartRealtime()">Conectar Realtime</button> <button class="btn" onclick="dbStopRealtime()">Desconectar</button><div id="dbRealtimeStatus" class="tag" style="margin-top:12px">Desconectado</div><pre id="dbRealtimeEvents" class="codearea" style="min-height:180px;max-height:300px;overflow:auto;margin-top:10px">Los cambios aparecerán aquí.</pre>`);
    // Changing screens closes the socket and prevents callbacks from writing into stale DOM.
    window.dbStopRealtime();
  }
  let ws=null;
  let realtimeGeneration=0;
  window.dbStopRealtime=()=>{
    realtimeGeneration++;
    if(ws){try{ws.close(1000,'DragonBase view changed')}catch(_){}ws=null;}
    setText('dbRealtimeStatus','Desconectado');
  };
  window.dbStartRealtime=async()=>{
    const key=$('dbRealtimeKey').value.trim();
    const statusNode=$('dbRealtimeStatus');
    const eventsNode=$('dbRealtimeEvents');
    if(!isLive(statusNode)||!isLive(eventsNode)) return;
    if(!key)return toast('Introduce una Service API Key de entorno confiable','error');
    const generation=++realtimeGeneration;
    if(ws){try{ws.close()}catch(_){}ws=null;}
    setText('dbRealtimeStatus','Solicitando ticket de un solo uso…');
    try{
      const r=await fetch(`${rt.apiBase}/public/${encodeURIComponent(project())}/realtime/ticket`,{
        method:'POST',headers:{'X-DragonBase-API-Key':key}
      });
      const d=await r.json().catch(()=>({}));
      if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:`No se pudo obtener ticket (HTTP ${r.status}).`);
      if(generation!==realtimeGeneration||!isLive(statusNode)) return;
      const protocol=location.protocol==='https:'?'wss:':'ws:';
      const socket=new WebSocket(`${protocol}//${location.host}${d.websocket}?ticket=${encodeURIComponent(d.ticket)}`);
      ws=socket;
      setText('dbRealtimeStatus','Conectando…');
      socket.onopen=()=>{
        if(generation!==realtimeGeneration||!isLive(statusNode)){try{socket.close()}catch(_){}return;}
        setText('dbRealtimeStatus','WebSocket conectado');
      };
      socket.onmessage=e=>{
        if(generation!==realtimeGeneration||!isLive(eventsNode))return;
        eventsNode.textContent=(eventsNode.textContent==='Los cambios aparecerán aquí.'?'':eventsNode.textContent)+`\n${new Date().toLocaleTimeString()}  ${e.data}`;
        eventsNode.scrollTop=eventsNode.scrollHeight;
      };
      socket.onerror=()=>{
        if(generation===realtimeGeneration&&isLive(statusNode))setText('dbRealtimeStatus','Error de conexión');
      };
      socket.onclose=()=>{
        if(generation===realtimeGeneration&&isLive(statusNode))setText('dbRealtimeStatus','Desconectado');
        if(ws===socket)ws=null;
      };
    }catch(e){
      if(generation===realtimeGeneration&&isLive(statusNode))setText('dbRealtimeStatus',e.message);
      showError(e);
    }
  };

  async function reportsPage(){
    requireProject();
    const c=$('content');
    c.innerHTML=pageHead('Informes y documentos','Genera informes de datos de tu empresa o ejercicio con cifrado AES-256, verificación del propietario y descarga de un solo uso.')+
      `<div class="pagegrid" style="grid-template-columns:minmax(0,1.35fr) minmax(280px,.85fr)">
        <section class="panel"><div class="panelhead"><div class="paneltitle"><span style="color:var(--red)">▤</span> Configurar informe protegido</div></div><div class="panelbody">
          <div class="formrow"><label>Empresa u organización</label><input class="field full" id="dbReportOrg" maxlength="120" placeholder="Nombre de la empresa"></div>
          <div class="formrow"><label>Título del informe</label><input class="field full" id="dbReportTitle" maxlength="140" value="Informe de datos"></div>
          <div class="formrow"><label>Periodo / ejercicio / cuatrimestre</label><input class="field full" id="dbReportPeriod" maxlength="100" placeholder="Ejercicio 2026 · Segundo cuatrimestre"></div>
          <div class="formrow"><label>Destinatario (marca de agua)</label><input class="field full" id="dbReportRecipient" maxlength="120" value="Dirección de la empresa"></div>
          <div class="formrow"><label>Nombre del propietario o responsable</label><input class="field full" id="dbReportOwnerName" maxlength="120" placeholder="Nombre del responsable de la cuenta"></div>
          <div class="formrow"><label>Correo del propietario (recibirá la verificación y la contraseña PDF)</label><input class="field full" id="dbReportOwnerEmail" type="email" maxlength="254" placeholder="propietario@empresa.com"></div>
          <div class="formrow"><label>Correo del destinatario (recibirá el código de descarga de un solo uso)</label><input class="field full" id="dbReportRecipientEmail" type="email" maxlength="254" placeholder="destinatario@empresa.com"></div>
          <div class="formrow"><label>Vigencia del código de descarga</label><select class="field full" id="dbReportAccessHours"><option value="24">24 horas (recomendado)</option><option value="48">48 horas (máximo)</option></select></div>
          <div class="formrow"><label>Clasificación del documento</label><select class="field full" id="dbReportClass"><option value="CONFIDENCIAL">Confidencial</option><option value="INTERNO">Uso interno</option><option value="PUBLICO">Público</option></select></div>
          <div class="formrow"><label>Tabla de origen</label><select class="field full" id="dbReportTable" onchange="dbLoadReportColumns()"><option value="">Cargando tablas…</option></select></div>
          <div class="formrow"><label>Columnas que incluirá el informe</label><div id="dbReportColumns" class="feature-card">Selecciona una tabla para cargar sus columnas.</div></div>
          <div class="formrow"><label>Filtrar por fecha (opcional)</label><select class="field full" id="dbReportDateColumn"><option value="">Sin filtro de fecha</option></select></div>
          <div class="toolbar"><div style="flex:1;min-width:135px"><label class="table-note" for="dbReportFrom">Desde</label><input class="field full" type="date" id="dbReportFrom"></div><div style="flex:1;min-width:135px"><label class="table-note" for="dbReportTo">Hasta</label><input class="field full" type="date" id="dbReportTo"></div></div>
          <div class="formrow"><label>Resumen o notas ejecutivas</label><textarea class="field full" id="dbReportSummary" rows="4" maxlength="3000" placeholder="Describe el objetivo, resultados o contexto del informe..."></textarea></div>
          <div class="formrow"><label>Máximo de registros (1–1,000)</label><input class="field full" type="number" id="dbReportMaxRows" min="1" max="1000" value="500"></div>
          <div class="toolbar" style="margin-top:14px"><button class="btn primary" id="dbReportSecureRequest" onclick="dbRequestSecureReport()">Solicitar verificación y proteger PDF</button><span class="subtle" id="dbReportStatus" style="font-size:10px">La verificación se envía al correo del propietario.</span></div>
          <div id="dbReportOwnerVerify" class="feature-card" style="display:none;margin-top:12px"><strong>Confirmación del propietario</strong><p class="table-note">Introduce el código de seis dígitos enviado al correo del propietario. Vence en 10 minutos y admite cinco intentos.</p><div class="formrow"><label>Código de verificación</label><input class="field full" id="dbReportVerifyCode" inputmode="numeric" maxlength="6" placeholder="000000"></div><button class="btn primary" id="dbReportVerifyButton" onclick="dbVerifySecureReport()">Confirmar y emitir documento</button></div>
          <p class="table-note">El PDF se cifra con AES-256. La contraseña de apertura se envía al propietario verificado; el destinatario recibe por separado un código de descarga de un solo uso con vigencia de 24 o 48 horas. El código se invalida después de descargar.</p>
          <p class="table-note" style="color:var(--yellow)">Importante: la vigencia controla el código de descarga, no la contraseña incorporada al PDF. Una vez que una persona conoce la contraseña y tiene el archivo, no es posible revocarlos en una copia offline. Para revocación remota se requiere un visor en línea sin descarga.</p>
        </div></section>
        <section class="panel"><div class="panelhead"><div class="paneltitle">Informes generados</div><button class="btn small" onclick="dbLoadReportHistory()">Actualizar</button></div><div class="panelbody"><div id="dbReportHistory" class="subtle">Consultando historial…</div><div class="mutedline"></div><div class="table-note">Las solicitudes y descargas se auditan. El PDF cifrado se almacena temporalmente en el vault hasta su vencimiento o eliminación del proyecto.</div><div class="table-note" style="margin-top:10px"><a href="/report-access" target="_blank" rel="noopener">Abrir portal de descarga para destinatarios</a></div></div></section>
      </div>`;
    try{
      const result=await request(`${path()}/tables`);
      const items=(result.items||[]).filter(t=>t.schema==='public' && (t.kind==='TABLE'||t.kind==='BASE TABLE'));
      const select=$('dbReportTable');
      select.innerHTML=items.length?items.map(t=>`<option value="${esc(t.schema)}|${esc(t.name)}">${esc(t.schema)}.${esc(t.name)} · ${Number(t.estimated_rows||0).toLocaleString('es-MX')} filas aprox.</option>`).join(''):'<option value="">No hay tablas públicas</option>';
      if(items.length) await window.dbLoadReportColumns();
      await window.dbLoadReportHistory();
    }catch(e){$('dbReportStatus').textContent=e.message;showError(e)}
  }

  window.dbRequestSecureReport=async()=>{
    const btn=$('dbReportSecureRequest'),status=$('dbReportStatus');
    const selected=$('dbReportTable')?.value||'';
    if(!selected)return toast('Selecciona una tabla de origen','error');
    const [schema,tableName]=selected.split('|');
    const columns=[...document.querySelectorAll('[data-report-column]:checked')].map(el=>el.value);
    if(!columns.length)return toast('Selecciona al menos una columna','error');
    const dateColumn=$('dbReportDateColumn').value||null;
    const dateFrom=$('dbReportFrom').value||null,dateTo=$('dbReportTo').value||null;
    if((dateFrom||dateTo)&&!dateColumn)return toast('Selecciona una columna de fecha para filtrar el periodo','error');
    const payload={
      organization:$('dbReportOrg').value.trim(),report_title:$('dbReportTitle').value.trim(),
      period_label:$('dbReportPeriod').value.trim()||'Periodo no especificado',
      recipient:$('dbReportRecipient').value.trim()||'Propietario verificado',
      owner_name:$('dbReportOwnerName').value.trim(),owner_email:$('dbReportOwnerEmail').value.trim(),
      recipient_email:$('dbReportRecipientEmail').value.trim(),access_hours:Number($('dbReportAccessHours').value),
      classification:$('dbReportClass').value,schema_name:schema,table_name:tableName,columns,
      summary:$('dbReportSummary').value.trim(),date_column:dateColumn,date_from:dateFrom,date_to:dateTo,
      max_rows:Math.max(1,Math.min(1000,Number($('dbReportMaxRows').value)||500))
    };
    if(!payload.report_title||!payload.owner_name||!payload.owner_email||!payload.recipient_email)return toast('Completa título, propietario y los dos correos','error');
    if(payload.owner_email.trim().toLowerCase()===payload.recipient_email.trim().toLowerCase())return toast('Usa dos correos distintos: uno para la contraseña PDF y otro para el código de descarga.','error');
    btn.disabled=true;status.textContent='Generando PDF cifrado y enviando verificación…';
    try{
      const result=await request(`${path()}/reports/secure/request`,{method:'POST',body:JSON.stringify(payload)});
      if (!result?.report_id || result.status !== 'pending_owner_verification' || !result.owner_email) {
        throw new Error('La API no confirmó la creación de la solicitud ni la aceptación SMTP del correo al propietario.');
      }
      pendingSecureReportId=result.report_id;
      $('dbReportOwnerVerify').style.display='block';
      $('dbReportVerifyCode').value='';
      status.textContent=`Solicitud ${result.report_id} creada. DragonBase confirmó la aceptación SMTP para ${result.owner_email}. Revisa también Spam.`;
      toast('Código aceptado por el servidor de correo para el propietario');
      await window.dbLoadReportHistory();
    }catch(e){status.textContent=e.message;showError(e)}
    finally{btn.disabled=false}
  };

  window.dbVerifySecureReport=async()=>{
    const btn=$('dbReportVerifyButton'),status=$('dbReportStatus');
    const code=$('dbReportVerifyCode')?.value.trim()||'';
    if(!pendingSecureReportId)return toast('Primero solicita un informe protegido','error');
    if(!/^\d{6}$/.test(code))return toast('Introduce el código de seis dígitos','error');
    btn.disabled=true;status.textContent='Verificando propietario y enviando accesos…';
    try{
      const result=await request(`${path()}/reports/secure/${encodeURIComponent(pendingSecureReportId)}/verify-owner`,{method:'POST',body:JSON.stringify({verification_code:code})});
      if (!result?.report_id || result.status !== 'ready' || !result.recipient_email) {
        throw new Error('La API no confirmó la autorización ni la entrega de los dos correos posteriores.');
      }
      status.textContent=`Informe ${result.report_id} autorizado. DragonBase confirmó la aceptación SMTP de los correos para el propietario y ${result.recipient_email}.`;
      $('dbReportOwnerVerify').style.display='none';
      pendingSecureReportId=null;
      toast('Propietario verificado. Documento emitido.');
      await window.dbLoadReportHistory();
    }catch(e){status.textContent=e.message;showError(e)}
    finally{btn.disabled=false}
  };

  window.dbLoadReportColumns=async()=>{
    const select=$('dbReportTable');if(!select?.value)return;
    const [schema,name]=select.value.split('|');
    const box=$('dbReportColumns');
    if(box)box.textContent='Cargando columnas…';
    try{
      const meta=await request(`${path()}/tables/${encodeURIComponent(schema)}/${encodeURIComponent(name)}?limit=1`);
      const sensitive=/(password|passwd|secret|token|api[_-]?key|key_hash|refresh|credential|private[_-]?key)/i;
      const columns=(meta.columns||[]).filter(col=>!sensitive.test(col.name));
      if(!columns.length){box.innerHTML=note('La tabla no tiene columnas habilitadas para exportación.','error');return}
      box.innerHTML=`<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px">${columns.map((col,i)=>`<label style="display:flex;align-items:center;gap:7px;font-size:10.5px;color:#c8cdd5"><input type="checkbox" data-report-column value="${esc(col.name)}" ${i<8?'checked':''}> <span>${esc(col.name)} <small class="subtle">${esc(col.data_type)}</small></span></label>`).join('')}</div><p class="table-note">${columns.length} columnas exportables. Campos sensibles excluidos automáticamente.</p>`;
      const dateSelect=$('dbReportDateColumn');
      const dates=columns.filter(col=>['date','timestamp without time zone','timestamp with time zone'].includes(String(col.data_type||'').toLowerCase()));
      dateSelect.innerHTML='<option value="">Sin filtro de fecha</option>'+dates.map(col=>`<option value="${esc(col.name)}">${esc(col.name)}</option>`).join('');
    }catch(e){box.innerHTML=note(e.message,'error')}
  };

  window.dbGenerateReport=async()=>{
    toast('La exportación inmediata está deshabilitada. Usa la verificación de propietario y descarga de un solo uso.','warning');
  };

  window.dbRevokeSecureReport=async(reportId)=>{
    if(!confirm('¿Revocar este informe? Se invalidará el código de descarga y se eliminará la copia cifrada del servidor.'))return;
    try{
      await request(`${path()}/reports/secure/${encodeURIComponent(reportId)}`,{method:'DELETE'});
      toast('Informe revocado y copia temporal eliminada');
      await window.dbLoadReportHistory();
    }catch(e){showError(e)}
  };

  window.dbLoadReportHistory=async()=>{
    const target=$('dbReportHistory');if(!target)return;
    try{
      const result=await request(`${path()}/reports/history?limit=20`);
      const items=result.items||[];
      target.innerHTML=items.length?table(['Informe','Origen','Filas','Destinatario','Estado','Vence / Acción'],items.map(item=>{
        const m=item.metadata||{};
        const state=item.delivery_status||'registro';
        const stateLabel=state==='ready'?'Disponible':state==='pending_owner_verification'?'Pendiente de OTP':state==='redeemed'?'Descargado':state==='expired'?'Vencido':state==='revoked'?'Revocado':state;
        const pill=state==='ready'?'<span class="pill success">Disponible</span>':state==='pending_owner_verification'?'<span class="pill">Pendiente</span>':`<span class="pill">${esc(stateLabel)}</span>`;
        const revoke=['ready','pending_owner_verification'].includes(state)?`<button class="btn small danger" onclick="dbRevokeSecureReport('${esc(item.report_id)}')">Revocar</button>`:esc(item.access_expires_at?new Date(item.access_expires_at).toLocaleString('es-MX'):'—');
        return [esc(m.title||'Informe DragonBase'),`<code>${esc(m.schema||'public')}.${esc(m.table||'')}</code>`,`${Number(m.rows_included||0).toLocaleString('es-MX')}${m.truncated?' +':''}`,esc(item.recipient||'—'),pill,revoke];
      })):'<div class="empty">Todavía no hay informes generados para este proyecto.</div>';
    }catch(e){target.innerHTML=note(e.message,'error')}
  };

  async function backupsPage(){const c=$('content');c.innerHTML=pageHead('Copias de seguridad','Consulta respaldos creados por el script local de Windows.')+panel('Respaldos disponibles','<div id="dbBackups">Buscando respaldos…</div>');try{const r=await request('/operations/backups');$('dbBackups').innerHTML=`<p class="table-note">Carpeta: <code>${esc(r.path)}</code>. Para crear un respaldo ejecuta RESPALDAR_DRAGONBASE.bat. Los archivos se guardan fuera de la base de datos.</p>`+table(['Archivo','Tamaño','Modificado'],(r.items||[]).map(b=>[esc(b.name),`${(b.size_bytes/1024/1024).toFixed(2)} MB`,esc(new Date(b.modified_at).toLocaleString('es-MX'))]));}catch(e){$('dbBackups').innerHTML=note(e.message,'error')}}
  async function schedulesPage(){
    const c=$('content');
    c.innerHTML=pageHead('Tareas programadas','Programa eventos por intervalo; el worker los entrega mediante webhooks firmados.')+
      panel('Nueva tarea',`<form id="dbScheduleForm" class="formrow"><label>Nombre</label><input class="field full" name="name" minlength="2" maxlength="80" required placeholder="Sincronización nocturna"><label>Evento</label><input class="field full" name="event" minlength="3" maxlength="100" required value="schedule.run"><label>Intervalo en segundos (mínimo 60)</label><input class="field full" name="interval_seconds" type="number" min="60" max="31536000" value="3600" required><label>Payload JSON</label><textarea class="field full" name="payload" rows="3">{}</textarea><button class="btn primary" type="submit">Crear tarea</button></form>`)+
      panel('Tareas registradas','<div id="dbSchedules">Consultando tareas…</div>');
    const target=$('dbSchedules');
    try{
      const r=await request(`${path()}/schedules`);
      if(!target.isConnected)return;
      target.innerHTML=table(['Nombre','Evento','Intervalo','Próxima ejecución','Estado','Acción'],(r.items||[]).map(j=>[
        esc(j.name),esc(j.event_name),`${Number(j.interval_seconds)} s`,esc(j.next_run_at?new Date(j.next_run_at).toLocaleString('es-MX'):'—'),j.enabled?'<span class="pill success">Activa</span>':'<span class="pill">Pausada</span>',
        `<button class="btn small danger" onclick="dbDeleteSchedule('${esc(j.id)}')">Eliminar</button>`
      ]));
    }catch(e){if(target.isConnected)target.innerHTML=note(e.message,'error')}
    const form=$('dbScheduleForm');
    if(form)form.onsubmit=async ev=>{ev.preventDefault();const f=new FormData(form);let payload;try{payload=JSON.parse(f.get('payload')||'{}');if(!payload||Array.isArray(payload)||typeof payload!=='object')throw new Error('El payload debe ser un objeto JSON.')}catch(err){return toast(err.message,'error')}
      try{await request(`${path()}/schedules`,{method:'POST',body:JSON.stringify({name:f.get('name'),event:f.get('event'),interval_seconds:Number(f.get('interval_seconds')),payload})});toast('Tarea programada creada');await schedulesPage()}catch(err){showError(err)}
    };
  }
  window.dbDeleteSchedule=async id=>{if(!confirm('¿Eliminar esta tarea programada?'))return;try{await request(`${path()}/schedules/${encodeURIComponent(id)}`,{method:'DELETE'});toast('Tarea eliminada');await schedulesPage()}catch(e){showError(e)}};

  async function webhooksPage(){const c=$('content');c.innerHTML=pageHead('Webhooks','Registro de destinos HTTPS para eventos de proyecto.',`<button class="btn primary" onclick="dbNewWebhook()">＋ Registrar webhook</button>`)+panel('Destinos registrados','<div id="dbWebhooks">Cargando…</div><p class="table-note">El worker persistente procesa entregas HTTPS firmadas, reintenta fallos transitorios y conserva el historial. Los destinos antiguos sin secreto de firma permanecen pausados hasta rotarlos.</p>');try{const r=await request(`${path()}/webhooks`);$('dbWebhooks').innerHTML=table(['Nombre','URL','Evento','Estado'],(r.items||[]).map(w=>[esc(w.name),esc(w.url),esc(w.event),w.enabled?'<span class="pill success">Activo</span>':'<span class="pill">Pausado</span>']));}catch(e){$('dbWebhooks').innerHTML=note(e.message,'error')}}
  window.dbNewWebhook=()=>openForm('Registrar webhook',`<div class="formrow"><label>Nombre</label><input id="dbWebhookName" class="field full"></div><div class="formrow"><label>URL HTTPS</label><input id="dbWebhookUrl" class="field full" placeholder="https://api.example.com/hook"></div><div class="formrow"><label>Evento</label><input id="dbWebhookEvent" class="field full" value="database.change"></div>`,'Guardar',async()=>{try{await request(`${path()}/webhooks`,{method:'POST',body:JSON.stringify({name:$('dbWebhookName').value.trim(),url:$('dbWebhookUrl').value.trim(),event:$('dbWebhookEvent').value.trim(),enabled:true})});closeModal();webhooksPage();toast('Webhook registrado')}catch(e){showError(e)}});

  async function healthPage(){const c=$('content');c.innerHTML=pageHead('Estado del sistema','Comprobación del servicio de API y del motor PostgreSQL.')+panel('Estado de DragonBase','<div id="dbHealth">Consultando…</div>');try{const r=await fetch('/api/v1/health').then(x=>x.json());const e=await request('/engine');$('dbHealth').innerHTML=`<div class="kpis"><div class="kpi"><div class="kpi-label">API</div><div class="kpi-value" style="color:var(--green)">Online</div></div><div class="kpi"><div class="kpi-label">PostgreSQL</div><div class="kpi-value">${esc(r.postgresql)}</div></div><div class="kpi"><div class="kpi-label">Bases de datos</div><div class="kpi-value">${esc(e.database_count)}</div></div><div class="kpi"><div class="kpi-label">Versión engine</div><div class="kpi-value">${esc(r.version)}</div></div></div>`}catch(e){$('dbHealth').innerHTML=note(e.message,'error')}}


  const DB_TEST_HISTORY_KEY = 'dragonbase_activities_test_history_v1';
  function readDbTestHistory(){
    try { const value=JSON.parse(localStorage.getItem(DB_TEST_HISTORY_KEY)||'[]'); return Array.isArray(value)?value:[]; }
    catch (_) { return []; }
  }
  function renderDbTestHistory(){
    const history=readDbTestHistory();
    const latest=history[0];
    const current=$('dbTestCurrent');
    const past=$('dbTestHistory');
    if(current){
      if(!latest){current.innerHTML='<div class="empty">Todavía no se han ejecutado comprobaciones desde esta pantalla.</div>';}
      else {
        const rows=(latest.checks||[]).map(x=>[
          esc(x.name),
          x.status==='PASS'?'<span class="pill success">APROBADA</span>':x.status==='FAIL'?'<span class="pill" style="border-color:rgba(217,31,67,.55);color:#ff8295;background:rgba(217,31,67,.10)">FALLIDA</span>':'<span class="status-pill off">OMITIDA</span>',
          `${Number(x.ms||0)} ms`,
          esc(x.detail||'—')
        ]);
        current.innerHTML=`<p class="table-note">Última ejecución: ${esc(new Date(latest.at).toLocaleString('es-MX'))} · ${latest.pass} aprobadas · ${latest.fail} fallidas · ${latest.skip} omitidas</p>`+table(['Comprobación','Resultado','Duración','Detalle'],rows);
      }
    }
    if(past){
      past.innerHTML=history.length?table(['Fecha','Aprobadas','Fallidas','Omitidas','Duración'],history.slice(0,15).map(run=>[
        esc(new Date(run.at).toLocaleString('es-MX')),
        `<span class="pill success">${Number(run.pass)||0}</span>`,
        Number(run.fail)?`<span class="pill" style="border-color:rgba(217,31,67,.55);color:#ff8295;background:rgba(217,31,67,.10)">${Number(run.fail)}</span>`:String(Number(run.fail)||0),
        String(Number(run.skip)||0),
        `${Number(run.duration_ms)||0} ms`
      ])):'<div class="empty">El historial aparecerá aquí después de la primera ejecución.</div>';
    }
  }
  async function runDbReadOnlyCheck(name, callback){
    const started=performance.now();
    try { const detail=await callback(); return {name,status:'PASS',ms:Math.round(performance.now()-started),detail:String(detail||'Comprobación completada')}; }
    catch(error){ return {name,status:'FAIL',ms:Math.round(performance.now()-started),detail:String(error?.message||error||'Error desconocido').slice(0,260)}; }
  }
  function skippedDbCheck(name, detail){return {name,status:'SKIP',ms:0,detail};}
  async function fetchDbJson(url){
    const response=await fetch(url,{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
    const body=await response.text(); let data={};
    try{data=body?JSON.parse(body):{}}catch(_){data={detail:body.slice(0,180)}}
    if(!response.ok)throw new Error(data.detail||data.message||`HTTP ${response.status}`);
    if(!data||typeof data!=='object'||Array.isArray(data))throw new Error('La API no devolvió un objeto JSON válido.');
    return data;
  }
  async function activitiesTestsPage(){
    const c=$('content');
    c.innerHTML=pageHead('Actividades y pruebas','Comprobaciones reales de solo lectura para revisar API, PostgreSQL, Portal multiusuario y el proyecto activo.',`<button class="btn primary" id="dbRunReadOnlyTests" onclick="dbRunActivitiesTests()">▶ Ejecutar comprobaciones</button>`)+
      `<div class="splitstats"><div class="mini-stat"><small>Última ejecución</small><strong id="dbTestLastRun">Sin ejecutar</strong></div><div class="mini-stat"><small>Resultado</small><strong id="dbTestLastStatus">—</strong></div><div class="mini-stat"><small>Historial guardado</small><strong id="dbTestHistoryCount">0</strong></div></div>`+
      panel('Resultados de la última ejecución','<div id="dbTestCurrent"><div class="empty">Pulsa “Ejecutar comprobaciones” para iniciar las pruebas.</div></div>')+
      panel('Historial de pruebas','<div id="dbTestHistory"><div class="empty">Todavía no hay ejecuciones guardadas.</div></div>',`<button class="btn small" onclick="dbClearActivitiesTestHistory()">Borrar historial local</button>`)+
      panel('Pruebas manuales pendientes',`<ol class="table-note" style="font-size:11px;line-height:1.8;padding-left:20px;margin:0"><li>Crear una cuenta de plataforma y confirmar el correo.</li><li>Crear una organización y un proyecto desde Portal multiusuario.</li><li>Invitar una segunda cuenta con rol de solo lectura.</li><li>Comprobar con la segunda cuenta que no puede administrar el proyecto.</li><li>Probar una cuenta externa sin invitación y confirmar que no puede acceder al proyecto ajeno.</li></ol><p class="table-note">Estas comprobaciones requieren intervención y cuentas reales. No se marcan como aprobadas automáticamente.</p>`);
    const history=readDbTestHistory();
    $('dbTestHistoryCount').textContent=String(history.length);
    if(history[0]){
      $('dbTestLastRun').textContent=new Date(history[0].at).toLocaleString('es-MX');
      $('dbTestLastStatus').textContent=`${history[0].pass} OK · ${history[0].fail} fallidas · ${history[0].skip} omitidas`;
      renderDbTestHistory();
    }
  }
  window.dbRunActivitiesTests=async()=>{
    const button=$('dbRunReadOnlyTests');
    if(button){button.disabled=true;button.textContent='Ejecutando…';}
    const checks=[];
    checks.push(await runDbReadOnlyCheck('API · /api/v1/health',async()=>{
      const data=await fetchDbJson('/api/v1/health');
      if(data.status!=='online')throw new Error(`Estado recibido: ${data.status||'no informado'}`);
      return `API en línea · PostgreSQL ${data.postgresql||'versión no informada'}`;
    }));
    checks.push(await runDbReadOnlyCheck('Preparación multiusuario · /api/v1/ready',async()=>{
      const data=await fetchDbJson('/api/v1/ready');
      if(data.status!=='ready')throw new Error(`Estado recibido: ${data.status||'no informado'}`);
      if(Number(data.postgresql_major)!==19)throw new Error(`Se esperaba PostgreSQL 19; el servidor informó ${data.postgresql_major??'desconocido'}.`);
      if(data.multi_tenant!==true)throw new Error('La API no confirmó multi_tenant=true.');
      return 'ready · PostgreSQL 19 · multi_tenant=true';
    }));
    checks.push(await runDbReadOnlyCheck('Portal multiusuario · /platform',async()=>{
      const response=await fetch('/platform',{method:'GET',cache:'no-store',headers:{'Accept':'text/html'}});
      const html=await response.text();
      if(!response.ok)throw new Error(`El portal respondió HTTP ${response.status}.`);
      if(!html.includes('DragonBase Platform')||!html.includes('id="loginForm"')||!html.includes('id="registerForm"'))throw new Error('La página respondió, pero faltan controles principales del portal.');
      return 'HTTP 200 · formulario de acceso y registro detectados';
    }));
    if(rt.authenticated&&rt.projectId){
      checks.push(await runDbReadOnlyCheck('Proyecto activo · catálogo de tablas',async()=>{
        const data=await request(`${path()}/tables`);
        const count=Array.isArray(data.items)?data.items.length:Array.isArray(data.tables)?data.tables.length:null;
        return count===null?'El endpoint respondió correctamente.':`${count} tablas devueltas por el proyecto activo.`;
      }));
      checks.push(await runDbReadOnlyCheck('Tareas programadas · consulta del scheduler',async()=>{
        const data=await request(`${path()}/schedules`);
        const count=Array.isArray(data.items)?data.items.length:null;
        return count===null?'El endpoint respondió correctamente.':`${count} tareas registradas.`;
      }));
    }else{
      checks.push(skippedDbCheck('Proyecto activo · catálogo de tablas','Inicia sesión y selecciona un proyecto para ejecutar esta comprobación.'));
      checks.push(skippedDbCheck('Tareas programadas · consulta del scheduler','Inicia sesión y selecciona un proyecto para ejecutar esta comprobación.'));
    }
    const at=new Date().toISOString();
    const pass=checks.filter(x=>x.status==='PASS').length;
    const fail=checks.filter(x=>x.status==='FAIL').length;
    const skip=checks.filter(x=>x.status==='SKIP').length;
    const run={at,checks,pass,fail,skip,duration_ms:checks.reduce((sum,x)=>sum+x.ms,0)};
    const history=readDbTestHistory();history.unshift(run);
    try{localStorage.setItem(DB_TEST_HISTORY_KEY,JSON.stringify(history.slice(0,20)));}
    catch(_){toast('No se pudo guardar el historial local del navegador.','error');}
    if(button){button.disabled=false;button.textContent='▶ Ejecutar comprobaciones';}
    $('dbTestHistoryCount').textContent=String(Math.min(history.length,20));
    $('dbTestLastRun').textContent=new Date(at).toLocaleString('es-MX');
    $('dbTestLastStatus').textContent=`${pass} OK · ${fail} fallidas · ${skip} omitidas`;
    renderDbTestHistory();
    if(fail)toast(`Pruebas terminadas: ${pass} aprobadas, ${fail} fallidas y ${skip} omitidas.`,'error');
    else toast(`Pruebas terminadas: ${pass} aprobadas y ${skip} omitidas.`);
  };
  window.dbClearActivitiesTestHistory=()=>{
    if(!confirm('¿Borrar el historial de pruebas guardado en este navegador?'))return;
    localStorage.removeItem(DB_TEST_HISTORY_KEY);activitiesTestsPage();toast('Historial local borrado.');
  };

  async function genericPage(page){
    async function secretsPage(){
    const c=$('content');
    c.innerHTML=pageHead('Secretos y configuración','Diagnóstico seguro de variables locales. Los valores de secretos nunca se envían al navegador.')+
      panel('Estado de configuración',`<div id="dbSecretStatus">Comprobando configuración del servidor…</div>`) +
      panel('Administración local',`<p class="subtle">Los secretos se administran en el archivo protegido <code>%LOCALAPPDATA%\\DragonBase\\.env</code>. DragonBase solo informa si cada valor está configurado; no permite leerlo desde el navegador.</p><div class="toolbar"><button class="btn" onclick="window.dbRefreshSecrets()">Actualizar diagnóstico</button><button class="btn" onclick="window.open('/docs','_blank','noopener')">Documentación API</button></div>`);
    const target=$('dbSecretStatus');
    try{
      const result=await request('/configuration/status');
      if(!isLive(target))return;
      const rows=(result.items||[]).map(x=>[
        `<strong>${esc(x.label)}</strong><div class="table-note"><code>${esc(x.key)}</code> · ${esc(x.source)}</div>`,
        x.configured?'<span class="pill success">Configurado</span>':'<span class="pill">No configurado</span>',
        x.required?'<span class="tag">Requerido</span>':'<span class="subtle">Opcional</span>'
      ]);
      target.innerHTML=table(['Variable','Estado','Uso'],rows)+
        `<p class="table-note">${result.secrets_exposed===false?'Los valores permanecen ocultos. ':''}Informes seguros: ${result.secure_reports_ready?'preparados':'requieren revisar SMTP y la clave maestra'}. Interfaz: ${result.frontend_ready?'disponible':'no encontrada'}.</p>`;
    }catch(e){if(isLive(target))target.innerHTML=note(e.message,'error');}
  }
  window.dbRefreshSecrets=()=>secretsPage();

  async function functionsPage(){
    requireProject();
    const c=$('content');
    c.innerHTML=pageHead('Funciones SQL','Catálogo real de funciones y procedimientos PostgreSQL del proyecto seleccionado.')+
      panel('Rutinas de base de datos','<div id="dbFunctions">Consultando pg_catalog…</div>')+
      `<p class="table-note">Esta vista es de solo lectura. La creación y modificación de funciones arbitrarias está bloqueada en SQL Studio por seguridad; no se presenta como ejecución de código de usuario.</p>`;
    const target=$('dbFunctions');
    try{
      const r=await request(`${path()}/functions`);
      if(!isLive(target))return;
      const rows=(r.items||[]).map(f=>[
        `<strong>${esc(f.schema)}.${esc(f.name)}</strong><div class="table-note">${esc(f.description||'Sin descripción')}</div>`,
        `<span class="pill">${esc(f.kind)}</span>`,
        `<code>${esc(f.arguments||'')}</code>`,
        `<code>${esc(f.result_type||'—')}</code>`,
        esc(f.language),
        f.security_definer?'<span class="pill" style="border-color:#d97757;color:#ffb09a">SECURITY DEFINER</span>':'<span class="pill">Invoker</span>'
      ]);
      target.innerHTML=table(['Rutina','Tipo','Argumentos','Retorno','Lenguaje','Seguridad'],rows)+
        `<p class="table-note">${rows.length} rutina(s) visibles · máximo ${Number(r.limit||500)}. El catálogo no ejecuta ninguna función.</p>`;
    }catch(e){if(isLive(target))target.innerHTML=note(e.message,'error');}
  }

  async function extensionsPage(){
    requireProject();
    const c=$('content');
    c.innerHTML=pageHead('Extensiones PostgreSQL','Consulta las extensiones que ya están instaladas en esta base de datos.')+
      panel('Extensiones activas','<div id="dbExtensions">Consultando pg_extension…</div>')+
      `<p class="table-note">Por seguridad, DragonBase no instala extensiones automáticamente desde Studio. La instalación requiere administración controlada del servidor PostgreSQL.</p>`;
    const target=$('dbExtensions');
    try{
      const r=await request(`${path()}/extensions`);
      if(!isLive(target))return;
      target.innerHTML=table(['Extensión','Versión','Esquema'],(r.items||[]).map(x=>[esc(x.name),esc(x.version),esc(x.schema)]));
    }catch(e){if(isLive(target))target.innerHTML=note(e.message,'error');}
  }

  async function apiReferencePage(){
    const c=$('content');
    c.innerHTML=pageHead('Referencia de API','Rutas reales publicadas por el contrato OpenAPI de esta instalación.')+
      panel('Rutas REST','<div id="dbApiRoutes">Cargando OpenAPI…</div>');
    const target=$('dbApiRoutes');
    try{
      const response=await fetch('/openapi.json',{headers:{'Accept':'application/json'}});
      if(!response.ok)throw new Error(`OpenAPI respondió HTTP ${response.status}`);
      const spec=await response.json();
      if(!isLive(target))return;
      const rows=[];
      for(const [url,methods] of Object.entries(spec.paths||{})){
        for(const [method,op] of Object.entries(methods||{})){
          if(!['get','post','put','patch','delete'].includes(method))continue;
          rows.push([
            `<span class="pill">${esc(method.toUpperCase())}</span>`,
            `<code>${esc(url)}</code>`,
            esc(op.summary||op.operationId||'Operación REST'),
            esc((op.tags||[]).join(', ')||'DragonBase')
          ]);
        }
      }
      rows.sort((a,b)=>a[1].localeCompare(b[1]));
      target.innerHTML=`<div class="toolbar"><input id="dbApiRouteSearch" class="field" placeholder="Filtrar por ruta, método o descripción…" oninput="window.dbFilterApiRoutes(this.value)"><span class="tag">${rows.length} operaciones</span></div>`+
        table(['Método','Ruta','Operación','Grupo'],rows)+
        `<p class="table-note">Contrato: OpenAPI ${esc(spec.openapi||'')}. Para probar una ruta con autenticación utiliza <a href="/docs" target="_blank" rel="noopener">Swagger UI</a>.</p>`;
    }catch(e){if(isLive(target))target.innerHTML=note(e.message,'error');}
  }
  window.dbFilterApiRoutes=(q)=>{
    const value=String(q||'').toLowerCase();
    document.querySelectorAll('#dbApiRoutes tbody tr').forEach(row=>{
      row.style.display=row.textContent.toLowerCase().includes(value)?'':'none';
    });
  };

  const screens={
      api:['API Gateway','Administra las llaves de tus proyectos y consulta las rutas REST.','apikeys'],
      auth:['Autenticación','Usuarios, sesiones y tokens JWT del proyecto.','users'],
      users:['Usuarios y sesiones','Cuentas creadas y estado de autenticación.','users'],
      rls:['Políticas RLS','Seguridad por filas ejecutada por PostgreSQL.','rls'],
      apikeys:['API Keys','Credenciales públicas y de servicio.','apikeys'],
      storage:['Storage','Buckets y objetos persistentes.','storage'],
      buckets:['Buckets','Contenedores de archivos del proyecto.','storage'],
      storagepolicies:['Políticas de archivos','La visibilidad de bucket se aplica en las rutas Storage.','storage'],
      realtime:['Realtime','Eventos de tablas y WebSockets.','realtime'],
      documentdb:['Document DB','Documentos JSONB por usuario autenticado.','documentdb'],
      migrations:['Migraciones','Historial SQL y ejecución transaccional.','migrations'],
      audit:['Auditoría','Eventos administrativos persistidos.','audit'],
      metrics:['Métricas','Uso real de base y estadísticas de tablas.','metrics'],
      health:['Estado del sistema','Salud del API y PostgreSQL.','health'],
      backups:['Copias de seguridad','Respaldos locales en la carpeta compartida.','backups'],
      reports:['Informes y documentos','Genera PDF de datos reales con logo DragonBase, clasificación y marca de agua individualizada.','reports'],
      tests:['Actividades y pruebas','Ejecuta comprobaciones de solo lectura y consulta el historial local.','tests'],
      webhooks:['Webhooks','Registro de destinos de eventos.','webhooks'],
      edge:['Funciones del servidor','La ejecución de código de usuario no se habilita en esta entrega.','planned'],
      push:['Notificaciones push','Requiere integración posterior con un proveedor push.','planned'],
      hosting:['Hosting','Requiere infraestructura de publicación y dominio.','planned'],
      scheduler:['Tareas programadas','Programa eventos por intervalo; el worker entrega eventos mediante webhooks firmados.','schedules'],
      functions:['Funciones SQL','Consulta rutinas PostgreSQL existentes en el proyecto activo.','functions'],
      views:['Vistas','Las vistas PostgreSQL se consultan desde el catálogo de tablas.','tables'],
      indexes:['Índices','Los índices existentes se muestran al abrir una tabla.','tables'],
      triggers:['Triggers','Los triggers PostgreSQL se administran desde SQL Studio.','tables'],
      extensions:['Extensiones','Consulta extensiones ya instaladas en la base del proyecto.','extensions'],
      roles:['Roles y permisos','Roles de ejecución separados y políticas RLS.','rls'],
      secrets:['Secretos','Diagnóstico de secretos y variables locales sin revelar sus valores.','secrets'],
      appcheck:['Integridad de aplicaciones','La validación de aplicaciones requiere una configuración de cliente firmada.','planned'],
      logs:['Logs','Consulta VER_LOGS.bat en Windows para los registros locales de la API.','planned'],
      usage:['Uso y recursos','Consulta el tamaño y las estadísticas de PostgreSQL.','metrics'],
      sdk:['SDK','El paquete JS está en sdk/ y utiliza API Keys de proyecto.','planned'],
      cli:['CLI','El conjunto de comandos se documenta para la siguiente entrega.','planned'],
      localdev:['Desarrollo local','PostgreSQL 19 nativo y DragonBase API se ejecutan como servicios locales de Windows; Docker no es necesario.','health'],
      integrations:['Integraciones','Conecta aplicaciones a través del SDK y las rutas REST.','apikeys'],
      docs:['Referencia de API','Explora las rutas REST publicadas por OpenAPI.','docs'],
      support:['Soporte','Consulta README.md y docs/ para instalación y solución de problemas.','planned'],
      settings:['Configuración','Los secretos se configuran en .env; no se editan desde el navegador.','health']
    };
    const item=screens[page];if(!item)return false;
    const [title,desc,target]=item;
    if(target!=='planned'){const handlers={apikeys:apiKeysPage,users:authUsersPage,rls:rlsPage,storage:storagePage,realtime:realtimePage,schedules:schedulesPage,documentdb:documentDbPage,migrations:migrationsPage,audit:auditPage,metrics:metricsPage,health:healthPage,backups:backupsPage,reports:reportsPage,tests:activitiesTestsPage,webhooks:webhooksPage,secrets:secretsPage,functions:functionsPage,extensions:extensionsPage,docs:apiReferencePage,tables:()=>window.go('tables')}; if(handlers[target]){if(target==='tables'){handlers[target]();return true}await handlers[target]();return true}}
    $('content').innerHTML=pageHead(title,desc)+panel('Estado de implementación',note('Este apartado está documentado, pero el servicio de ejecución todavía no está habilitado. No se presenta como una función operativa.',''));
    return true;
  }

  const originalRender=window.render;
  window.render=function(){
    const page=window.DragonBaseState?.page || (document.querySelector('.navitem.active')?.dataset.page);
    if(page!=='realtime' && typeof window.dbStopRealtime==='function') window.dbStopRealtime();
    const custom=new Set(['api','auth','users','edge','realtime','webhooks','scheduler','push','hosting','storage','buckets','storagepolicies','rls','roles','apikeys','secrets','appcheck','audit','logs','metrics','health','backups','reports','usage','sdk','cli','localdev','integrations','docs','support','settings','tests','documentdb','migrations','views','indexes','triggers','extensions','functions']);
    if(!custom.has(page)) return originalRender.apply(this,arguments);
    activeNav(page);
    const select=$('projectSelect'); if(select&&rt.projects.length){select.innerHTML=rt.projects.map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');select.value=rt.projectId||''}
    if(!rt.authenticated&&page!=='tests'){$('content').innerHTML=pageHead('DragonBase Engine','Autentícate con la llave de administración para abrir este módulo.')+panel('Conexión requerida',note('El motor está disponible, pero el Studio necesita autenticarse.',''));return}
    genericPage(page).catch(showError);
  };
  window.DragonBaseModulesReady = true;
  console.info('DragonBase modules loaded:', window.DragonBaseModulesBuild);
})();
