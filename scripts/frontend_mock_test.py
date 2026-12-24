"""Browser integration test for the Studio bridge against a deterministic fake API."""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
html = (ROOT / 'frontend' / 'DragonBase.html').read_text(encoding='utf-8')
bridge = (ROOT / 'frontend' / 'dragonbase-bridge.js').read_text(encoding='utf-8')
modules = (ROOT / 'frontend' / 'dragonbase-modules.js').read_text(encoding='utf-8')

project_id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
second_project_id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
rows = [
    {'id': 1, 'correo': 'admin@dragonbase.local', 'nombre': 'Administrador', 'rol': 'admin', 'activo': True, 'created_at': '2026-12-17T10:00:00Z'},
    {'id': 2, 'correo': 'demo@dragonbase.local', 'nombre': 'Demo', 'rol': 'usuario', 'activo': True, 'created_at': '2026-12-17T10:05:00Z'},
]
columns = [
    {'name':'id','data_type':'bigint','udt_name':'int8','nullable':False,'primary':True,'unique':False,'column_default':None,'identity':True,'generated':False,'foreign':None},
    {'name':'correo','data_type':'text','udt_name':'text','nullable':False,'primary':False,'unique':True,'column_default':None,'identity':False,'generated':False,'foreign':None},
    {'name':'nombre','data_type':'text','udt_name':'text','nullable':False,'primary':False,'unique':False,'column_default':None,'identity':False,'generated':False,'foreign':None},
    {'name':'rol','data_type':'text','udt_name':'text','nullable':False,'primary':False,'unique':False,'column_default':"'usuario'::text",'identity':False,'generated':False,'foreign':None},
    {'name':'activo','data_type':'boolean','udt_name':'bool','nullable':False,'primary':False,'unique':False,'column_default':'true','identity':False,'generated':False,'foreign':None},
    {'name':'created_at','data_type':'timestamp with time zone','udt_name':'timestamptz','nullable':False,'primary':False,'unique':False,'column_default':'now()','identity':False,'generated':False,'foreign':None},
]

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, executable_path='/usr/bin/chromium', args=['--no-sandbox'])
    page = browser.new_page(viewport={'width': 1500, 'height': 1000})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))

    def handler(route):
        url = urlparse(route.request.url)
        path, method = url.path, route.request.method
        if route.request.method == 'OPTIONS':
            route.fulfill(status=204, headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Methods':'GET,POST,PATCH,DELETE,OPTIONS','Access-Control-Allow-Headers':'X-DragonBase-Key,Content-Type'})
            return
        data, status = {}, 200
        if path == '/api/v1/health':
            data = {'status':'online','service':'DragonBase Engine','version':'0.9.1-native-pg19','postgresql':'19.0','control_database':'dragonbase_control'}
        elif path == '/api/v1/projects' and method == 'GET':
            data = {'items':[{'id':project_id,'name':'DragonBase Demo','slug':'dragonbase-demo','database_name':'db_dragonbase_demo','created_at':'2026-12-17T10:00:00Z'},{'id':second_project_id,'name':'Proyecto alterno','slug':'proyecto-alterno','database_name':'db_proyecto_alterno','created_at':'2026-12-17T10:10:00Z'}]}
        elif path == '/api/v1/engine':
            data = {'postgres_version':'19.0','control_database':'dragonbase_control','started_at':'2026-12-17T09:00:00Z','control_size':'9 MB','database_count':2}
        elif path.endswith('/tables') and method == 'GET':
            requested_project = path.split('/')[4]
            if requested_project == second_project_id:
                data = {'items':[{'schema':'public','name':'configuracion','kind':'TABLE','columns':3,'estimated_rows':1}]}
            else:
                data = {'items':[{'schema':'public','name':'usuarios','kind':'TABLE','columns':6,'estimated_rows':2},{'schema':'public','name':'videojuegos','kind':'TABLE','columns':7,'estimated_rows':3}]}
        elif path.endswith('/tables') and method == 'POST':
            data = {'schema':'public','name':'prueba','columns':columns,'primary_key':['id'],'indexes':[],'foreign_keys':[],'total_rows':0}; status=201
        elif path.endswith('/tables/public/usuarios') and method == 'GET':
            data = {'schema':'public','name':'usuarios','columns':columns,'primary_key':['id'],'indexes':[{'name':'usuarios_pkey','definition':'PRIMARY KEY (id)'}],'foreign_keys':[],'total_rows':len(rows),'rows':rows[:100],'limit':100,'offset':0}
        elif path.endswith('/tables/public/usuarios/rows') and method == 'POST':
            payload = route.request.post_data_json['values']
            row = {'id': 3, **payload, 'rol':payload.get('rol','usuario'),'activo':payload.get('activo',True),'created_at':'2026-12-17T10:30:00Z'}
            rows.append(row); data=row; status=201
        elif '/tables/public/usuarios/rows/' in path and method == 'PATCH':
            row_id = int(path.rsplit('/',1)[-1]); payload = route.request.post_data_json['values']
            row = next(r for r in rows if r['id']==row_id); row.update(payload); data=row
        elif '/tables/public/usuarios/rows/' in path and method == 'DELETE':
            row_id = int(path.rsplit('/',1)[-1]); rows[:] = [r for r in rows if r['id'] != row_id]; data={'deleted':True,'id':str(row_id)}
        elif path.endswith('/sql/execute'):
            q = route.request.post_data_json['query'].upper()
            data = {'command':'SELECT','columns':['total'],'rows':[{'total':len(rows)}] if 'COUNT' in q else [{'id':1,'correo':'admin@dragonbase.local'}], 'rowCount':1,'truncated':False,'maxRows':500}
        elif path.endswith('/storage/buckets') and method == 'GET':
            data = {'items': []}
        elif path.endswith('/metrics') and method == 'GET':
            data = {'pretty':'2 MB','count':2,'estimated_rows':5,'inserted':3,'updated':1,'deleted':0,
                    'table_stats':[{'schema':'public','table':'usuarios','estimated_rows':2,'inserted':2,'updated':1,'deleted':0,'size_pretty':'32 kB'}]}
        elif path.endswith('/functions') and method == 'GET':
            data = {'items':[{'schema':'public','name':'normalizar_texto','kind':'FUNCTION','arguments':'value text','result_type':'text','language':'sql','security_definer':False,'description':'Normaliza texto'}], 'read_only_catalog':True,'limit':500}
        elif path.endswith('/extensions') and method == 'GET':
            data = {'items':[{'name':'plpgsql','version':'1.0','schema':'pg_catalog'}], 'install_enabled':False}
        elif path == '/api/v1/configuration/status':
            data = {'version':'0.10.0-native-pg19-studio','items':[{'key':'DRAGONBASE_SMTP','label':'Correo SMTP','configured':True,'required':False,'source':'.env local'}], 'smtp_ready':True,'secure_reports_ready':True,'frontend_ready':True,'secrets_exposed':False}
        else:
            data, status = {'detail':f'No mock route: {method} {path}'}, 404
        route.fulfill(status=status, content_type='application/json', headers={'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'X-DragonBase-Key,Content-Type','Access-Control-Allow-Methods':'GET,POST,PATCH,DELETE,OPTIONS'}, body=json.dumps(data))

    page.route('http://mock-api/api/v1/**', handler)
    page_html = re.sub(r'<script src="/dragonbase-(?:bridge|modules)\.js[^"]*"></script>', '', html)
    page.evaluate("""(() => { const values = new Map(); const storage = {getItem:k => values.has(k) ? values.get(k) : null, setItem:(k,v) => values.set(k,String(v)), removeItem:k => values.delete(k), clear:() => values.clear()}; Object.defineProperty(window,'sessionStorage',{configurable:true,value:storage}); Object.defineProperty(window,'localStorage',{configurable:true,value:storage}); })();""")
    page.set_content(page_html)
    bridge_mock = bridge.replace("const API = '/api/v1';", "const API = 'http://mock-api/api/v1';").replace("fetch('/api/v1/health')", "fetch('http://mock-api/api/v1/health')").replace("sessionStorage.getItem('dragonbase_admin_key') || ''", "'mock-test-key'").replace("sessionStorage.setItem('dragonbase_admin_key', value);", "/* storage skipped in mock test */").replace("history: JSON.parse(localStorage.getItem('dragonbase_sql_history') || '[]'),", "history: [],").replace("localStorage.setItem('dragonbase_sql_history',JSON.stringify(rt.history));", "/* storage skipped in mock test */").replace("localStorage.removeItem('dragonbase_sql_history');", "/* storage skipped in mock test */")
    page.add_script_tag(content=bridge_mock)
    page.add_script_tag(content=modules)
    page.evaluate("document.dispatchEvent(new Event('DOMContentLoaded', {bubbles:true}))")
    page.wait_for_timeout(350)
    assert 'PostgreSQL' in page.locator('.topstatus').inner_text()
    preview_dir = Path(os.getenv('DRAGONBASE_PREVIEW_DIR', '')) if os.getenv('DRAGONBASE_PREVIEW_DIR') else None
    if preview_dir:
        preview_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(preview_dir / 'DragonBase_PG19_Dashboard.png'), full_page=True)

    page.locator('[data-page="tables"]').first.click()
    page.wait_for_selector('#realTablesGrid')
    assert page.locator('#realTablesGrid tbody tr').count() == 2
    if preview_dir:
        page.screenshot(path=str(preview_dir / 'DragonBase_PG19_Tables.png'), full_page=True)
    page.locator('button:has-text("Abrir tabla")').first.click()
    page.wait_for_selector('#realTableTabContent')
    assert page.locator('#realTableTabContent tbody tr').count() == 2
    page.locator('button:has-text("Estructura")').click()
    page.wait_for_function("document.querySelectorAll('#realTableTabContent tbody tr').length === 6")
    assert page.locator('#realTableTabContent tbody tr').count() == 6
    page.get_by_role('button', name='Datos', exact=True).click()
    page.locator('#realTableFilter').fill('admin@dragonbase.local')
    assert page.locator('#realTableTabContent tbody tr:visible').count() == 1
    page.locator('#realTableFilter').fill('')
    assert page.locator('#realTableTabContent tbody tr:visible').count() == 2
    page.locator('button:has-text("Insertar fila")').first.click()
    page.wait_for_selector('#realrow_correo', state='visible')
    page.wait_for_selector('#realrow_nombre', state='visible')
    page.wait_for_timeout(120)  # allow modal focus timer to finish before filling fields
    page.locator('#realrow_correo').fill('prueba@dragonbase.local')
    page.locator('#realrow_nombre').fill('Usuario de prueba')
    page.wait_for_function("document.querySelector('#realrow_correo')?.value === 'prueba@dragonbase.local' && document.querySelector('#realrow_nombre')?.value === 'Usuario de prueba'")
    with page.expect_response(lambda r: r.url.endswith('/tables/public/usuarios/rows') and r.request.method == 'POST') as insert_response:
        page.locator('#modalConfirm').click()
    page.wait_for_function("document.querySelectorAll('#realTableTabContent tbody tr').length === 3")
    posted_values = insert_response.value.request.post_data_json.get('values', {})
    assert posted_values.get('correo') == 'prueba@dragonbase.local' and posted_values.get('nombre') == 'Usuario de prueba', posted_values
    assert any(r.get('correo') == 'prueba@dragonbase.local' and r.get('nombre') == 'Usuario de prueba' for r in rows), rows

    page.locator('button:has-text("Editar")').first.click()
    page.locator('#editreal_nombre').fill('Administrador actualizado')
    with page.expect_response(lambda r: '/tables/public/usuarios/rows/1' in r.url and r.request.method == 'PATCH'):
        page.locator('#modalConfirm').click()
    assert rows[0]['nombre'] == 'Administrador actualizado'

    page.locator('[data-page="sql"]').first.click()
    page.wait_for_selector('#realSqlEditor')
    page.locator('#realSqlEditor').fill('SELECT COUNT(*) AS total FROM public.usuarios;')
    with page.expect_response(lambda r: r.url.endswith('/sql/execute') and r.request.method == 'POST'):
        page.locator('button:has-text("Ejecutar · Ctrl+Enter")').click()
    page.wait_for_selector('#realSqlResult .tablewrap')
    assert 'SELECT' in page.locator('#realSqlMeta').inner_text()
    if preview_dir:
        page.screenshot(path=str(preview_dir / 'DragonBase_PG19_SQL_Studio.png'), full_page=True)

    page.locator('[data-page="dashboard"]').first.click()
    page.wait_for_selector('.kpis')
    assert page.locator('.kpis .kpi').count() == 4

    # Switching projects must update the bridge context, not only the legacy UI state.
    page.select_option('#projectSelect', value=second_project_id)
    page.wait_for_function("window.DragonBaseRuntime.projectId === 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'")
    page.locator('[data-page="tables"]').first.click()
    page.wait_for_function("document.querySelector('#realTablesGrid')?.innerText.includes('configuracion')")
    assert 'configuracion' in page.locator('#realTablesGrid').inner_text()
    assert 'usuarios' not in page.locator('#realTablesGrid').inner_text()

    # New Studio modules must bind to real API contracts and render explicit empty states.
    page.locator('[data-page="storage"]').first.click()
    page.wait_for_selector('#dbBuckets')
    assert 'No hay buckets todavía' in page.locator('#dbBuckets').inner_text()

    page.locator('[data-page="metrics"]').first.click()
    page.wait_for_selector('#dbMetricTables tbody tr')
    assert '32 kB' in page.locator('#dbMetricTables').inner_text()

    page.locator('[data-page="secrets"]').first.click()
    page.wait_for_selector('#dbSecretStatus tbody tr')
    assert 'Configurado' in page.locator('#dbSecretStatus').inner_text()
    assert 'DRAGONBASE_SMTP' in page.locator('#dbSecretStatus').inner_text()

    page.locator('[data-page="functions"]').first.click()
    page.wait_for_selector('#dbFunctions tbody tr')
    assert 'normalizar_texto' in page.locator('#dbFunctions').inner_text()

    page.locator('[data-page="extensions"]').first.click()
    page.wait_for_selector('#dbExtensions tbody tr')
    assert 'plpgsql' in page.locator('#dbExtensions').inner_text()

    print({'page_errors': errors, 'real_tables': 2, 'insert_edit': 'passed', 'sql_studio': 'passed', 'dashboard': 'passed', 'project_switch': 'passed', 'storage_metrics_secrets_functions_extensions': 'passed'})
    assert not errors, errors
    browser.close()
