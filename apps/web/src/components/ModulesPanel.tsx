import {useEffect, useState} from 'react'
import {Plus, RefreshCw, Trash2, ArrowLeft, Save, Upload, Eye} from 'lucide-react'

type Field = {name: string; label: string; type: string}
type Column = {name: string; type: string}
type Module = {name: string; label: string; table: string; admin_form: Field[]; field_count: number; page_count: number}
type PageRow = {id: number; module: string; title: string; slug: string; values: Record<string, unknown>; status: string; legacy_page_id?: number | null}
type Pub = {is_published: boolean; version: number; public_path: string | null; published_at: string | null; bytes: number; html: string | null}
type LegacyField = {name: string; label: string; kind: string; value: unknown}
type LegacyDetail = {page_id: number; template_category: string; seo: Record<string, unknown>; fields: LegacyField[]}
type PageDetail = {page: PageRow; fields: Field[]; columns: Column[]; publication: Pub; legacy?: LegacyDetail | null}
type Props = {
  selectedModule: string
  onOpenLegacy: (pageId: number) => void
  onOpenLegacyManager: (moduleName: string) => void
  onManageCategories: () => void
  busy: boolean
  isAdmin: boolean
  action: (fn: () => Promise<void>) => Promise<void>
  api: <T>(path: string, options?: RequestInit) => Promise<T>
  json: (o: unknown) => string
  notify: (msg: string) => void
}

export default function ModulesPanel({selectedModule, onOpenLegacy, onOpenLegacyManager, onManageCategories, busy, isAdmin, action, api, json, notify}: Props) {
  const [sel, setSel] = useState(selectedModule)
  const [mod, setMod] = useState<Module | null>(null)
  const [pages, setPages] = useState<PageRow[]>([])
  const [openId, setOpenId] = useState<number | null>(null)
  const [fields, setFields] = useState<Field[]>([])
  const [columns, setColumns] = useState<Column[]>([])
  const [vals, setVals] = useState<Record<string, string>>({})
  const [title, setTitle] = useState('')
  const [slug, setSlug] = useState('')
  const [status, setStatus] = useState('')
  const [pub, setPub] = useState<Pub | null>(null)
  const [legacy, setLegacy] = useState<LegacyDetail | null>(null)
  const [preview, setPreview] = useState(false)
  const [adding, setAdding] = useState(false)

  function loadMods() {
    return api<Module[]>('/api/modules').then(m => {
      setSel(m.some(x => x.name === selectedModule) ? selectedModule : '')
    }).catch(() => {})
  }
  useEffect(() => { loadMods() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  function loadPages(name: string) { api<PageRow[]>(`/api/modules/${name}/pages`).then(setPages).catch(() => {}) }
  useEffect(() => {
    if (!sel) { setMod(null); setPages([]); return }
    api<Module>(`/api/modules/${sel}`).then(setMod).catch(() => {})
    loadPages(sel); setOpenId(null); setAdding(false); setLegacy(null)
  }, [sel]) // eslint-disable-line react-hooks/exhaustive-deps

  function sync() {
    action(async () => {
      const r = await api<{synced: number}>('/api/modules/sync', {method: 'POST'})
      notify(`Synced ${r.synced} modules from WE`); await loadMods()
    })
  }

  function clean(v: Record<string, string>) {
    const o: Record<string, unknown> = {}
    for (const [k, val] of Object.entries(v)) if (val !== '') o[k] = val
    return o
  }
  function refresh() { loadPages(sel); loadMods() }

  function startAdd() {
    if (!mod) return
    setAdding(true); setOpenId(null); setLegacy(null); setTitle('')
    setVals(Object.fromEntries(mod.admin_form.map(f => [f.name, ''])))
  }
  function openPage(id: number) {
    api<PageDetail>(`/api/modules/${sel}/pages/${id}`).then(d => {
      setOpenId(id); setAdding(false); setPreview(false)
      setFields(d.fields); setColumns(d.columns || [])
      setTitle(d.page.title); setSlug(d.page.slug); setStatus(d.page.status); setPub(d.publication)
      setLegacy(d.legacy || null)
      setVals(Object.fromEntries(d.fields.map(f => [f.name, String(d.page.values?.[f.name] ?? '')])))
    }).catch(() => {})
  }
  function back() { setOpenId(null); setAdding(false); setPreview(false); setLegacy(null) }

  function publish() {
    if (openId == null) return
    action(async () => {
      const r = await api<{page: PageRow; publication: Pub}>(`/api/modules/${sel}/pages/${openId}/publish`, {method: 'POST'})
      setPub(r.publication); setStatus(r.page.status)
      notify(`Published v${r.publication.version} → ${r.publication.public_path}`); loadPages(sel); loadMods()
    })
  }

  function create() {
    if (!mod || !title.trim()) return
    action(async () => {
      const p = await api<PageRow>(`/api/modules/${sel}/pages`, {method: 'POST', body: json({title, values: clean(vals)})})
      notify('Record created'); setAdding(false); refresh(); openPage(p.id)
    })
  }
  function save() {
    if (openId == null) return
    action(async () => {
      await api(`/api/modules/${sel}/pages/${openId}`, {method: 'PATCH', body: json({title, values: clean(vals)})})
      notify('Saved'); refresh()
    })
  }
  function del(id: number) {
    if (!window.confirm('Delete this page?')) return
    action(async () => { await api(`/api/modules/${sel}/pages/${id}`, {method: 'DELETE'}); notify('Deleted'); back(); refresh() })
  }

  const formFields = adding ? (mod?.admin_form || []) : fields

  return <>
    <div className="page-top">
      <div><div className="small-label">WE CONTENT MODULE</div><h1>{mod?.label || selectedModule}</h1>
        <p>Fields come from the WE module definition. Each record stores its entered values in PostgreSQL under <code>module_pages.values</code>.</p></div>
      <div className="button-group">
        {['category','solution','properties','city','country','legal'].includes(sel) &&
          <button type="button" className="quiet-action" onClick={() => onOpenLegacyManager(sel)}>Original template editor</button>}
        {isAdmin && <button type="button" className="row-action" disabled={busy} onClick={sync}><RefreshCw size={15}/> Sync from WE</button>}
      </div>
    </div>
    <div className="we-module-records">
      <section>
        {!mod ? <div className="empty">Module definition unavailable. Check the WE connection, then reload or sync.</div>
          : (openId != null || adding) ? <>
            <button type="button" className="quiet-action" onClick={back}><ArrowLeft size={14}/> Back to {mod.label}</button>
            <h2 style={{marginTop: '8px'}}>{adding ? `New ${mod.label} record` : title || 'Edit record'}</h2>
            {!adding && <div className="detail-grid" style={{display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: '10px', margin: '10px 0 16px', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', fontSize: '13px'}}>
              <div><div className="small-label">SLUG</div><code>/{slug}/</code></div>
              <div><div className="small-label">STATUS</div><span className={`status ${status}`}>{status}</span></div>
              <div><div className="small-label">STORED IN</div><code>module_pages.values</code></div>
              <div><div className="small-label">DECLARED FIELDS</div>{columns.length || mod.field_count}</div>
              <div><div className="small-label">PUBLISHED</div>{pub?.is_published ? `v${pub.version}` : 'not yet'}</div>
              {pub?.is_published && <div><div className="small-label">STATIC FILE</div><code>{pub.public_path}</code></div>}
              {pub?.published_at && <div><div className="small-label">LAST PUBLISH</div>{new Date(pub.published_at).toLocaleString()}</div>}
            </div>}
            <label style={{display: 'block', margin: '8px 0'}}>Record title<input value={title} disabled={!!legacy} onChange={e => setTitle(e.target.value)} style={{width: '100%'}}/></label>
            {legacy && !adding && <section aria-label="Preserved legacy content" style={{padding: '14px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', margin: '14px 0'}}>
              <h3 style={{margin: '0 0 6px'}}>Original content and saved field values</h3>
              <p>Imported from Pages record #{legacy.page_id} ({legacy.template_category || 'legacy template'}). Original field values and SEO are retained. This page remains read-only here because the new module form uses different field keys. Continue edits and publishing in the original Pages editor until the design and fields are explicitly converted.</p>
              <details open><summary>{legacy.fields.length} saved original content fields</summary>
                {legacy.fields.map(f => <label key={f.name} style={{display: 'block', margin: '10px 0'}}>
                  {f.label} <span style={{opacity: .6, fontSize: '11px'}}><code>{f.name}</code> · {f.kind}</span>
                  <textarea readOnly value={typeof f.value === 'string' ? f.value : JSON.stringify(f.value, null, 2) ?? ''} rows={3} style={{width: '100%'}}/>
                </label>)}
              </details>
              <details style={{marginTop: '10px'}}><summary>Preserved SEO metadata</summary>
                <pre style={{overflowX: 'auto', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere'}}>{JSON.stringify(legacy.seo, null, 2)}</pre>
              </details>
            </section>}
            {!legacy && formFields.map(f => <label key={f.name} style={{display: 'block', margin: '10px 0'}}>
              {f.label} <span style={{opacity: .5, fontSize: '11px'}}>({f.type}) · stored key <code>{f.name}</code></span>
              {f.type === 'textarea' || f.type === 'repeater'
                ? <textarea value={vals[f.name] || ''} onChange={e => setVals({...vals, [f.name]: e.target.value})} rows={f.type === 'repeater' ? 4 : 3} style={{width: '100%'}} placeholder={f.type === 'repeater' ? 'One item per line, or JSON' : ''}/>
                : f.type === 'checkbox'
                  ? <input type="checkbox" checked={vals[f.name] === 'true'} onChange={e => setVals({...vals, [f.name]: e.target.checked ? 'true' : ''})}/>
                  : <input value={vals[f.name] || ''} onChange={e => setVals({...vals, [f.name]: e.target.value})} style={{width: '100%'}}/>}
            </label>)}
            <div style={{display: 'flex', gap: '8px', marginTop: '12px', flexWrap: 'wrap'}}>
              {adding ? <button type="button" className="row-action" disabled={busy || !title.trim()} onClick={create}><Plus size={15}/> Create record</button>
                : !legacy && <button type="button" className="row-action" disabled={busy} onClick={save}><Save size={15}/> Save</button>}
              {openId != null && legacy && <button type="button" className="row-action" onClick={() => onOpenLegacy(legacy.page_id)}>Edit using original template</button>}
              {openId != null && isAdmin && !legacy && <button type="button" className="row-action" disabled={busy} onClick={publish}><Upload size={15}/> {pub?.is_published ? 'Republish' : 'Publish'}</button>}
              {!adding && pub?.html && <button type="button" className="quiet-action" onClick={() => setPreview(p => !p)}><Eye size={15}/> {preview ? 'Hide preview' : 'Preview static'}</button>}
              {openId != null && isAdmin && !legacy && <button type="button" className="quiet-action danger" onClick={() => del(openId)}><Trash2 size={15}/> Delete</button>}
            </div>
            {!adding && preview && pub?.html && <iframe title="Published preview" sandbox="" referrerPolicy="no-referrer" srcDoc={pub.html} style={{width: '100%', height: '420px', marginTop: '14px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', background: '#fff'}}/>}
          </> : <>
            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', gap: '12px'}}>
              <div><h2 style={{margin: 0}}>Stored records</h2><small>{mod.field_count} fields · {mod.page_count} records · <code>module_pages.values</code></small></div>
              <div className="button-group">{sel==='category'&&isAdmin&&<button type="button" className="quiet-action" onClick={onManageCategories}>Manage category groups</button>}{isAdmin && <button type="button" className="row-action" onClick={startAdd}><Plus size={15}/> Add record</button>}</div>
            </div>
            <div className="list-table">
              <div className="list-header"><span>No.</span><span>Record</span><span>URL</span><span>Status</span><span>Action</span></div>
              {pages.map((p, i) => <div className="list-row" key={p.id}>
                <span className="number">{String(i + 1).padStart(2, '0')}</span>
                <strong>{p.title}</strong><span>/{p.slug}/</span><span className={`status ${p.status}`}>{p.status}</span>
                <div className="row-actions"><button type="button" className="quiet-action" onClick={() => openPage(p.id)}>Open</button></div>
              </div>)}
              {!pages.length && <div className="empty">No records in this module.</div>}
            </div>
          </>}
      </section>
    </div>
  </>
}
