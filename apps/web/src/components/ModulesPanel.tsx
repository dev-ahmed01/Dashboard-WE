import {useEffect, useState} from 'react'
import {Boxes, Plus, RefreshCw, Trash2, ArrowLeft, Save, Upload, Eye, Lock, Archive, Pencil} from 'lucide-react'
import LegacyEditor from './LegacyEditor'

type Field = {name: string; label: string; type: string}
type Column = {name: string; type: string}
type Module = {name: string; label: string; singleton: boolean; table: string; admin_form: Field[]; field_count: number; page_count: number}
type PageRow = {
  id: number; module: string; title: string; slug: string
  values: Record<string, unknown>; status: string
  legacy_page_id?: number | null
  legacy_locked?: boolean
  legacy_archived?: boolean
  legacy_editable?: boolean
  seo?: Record<string, unknown> | null
  template_snapshot?: Record<string, unknown> | null
}

// Render any stored value for display: nested objects/arrays become readable,
// pretty-printed JSON (never "[object Object]"); the stored value is unchanged.
function toDisplay(v: unknown): string {
  if (v === null || v === undefined) return ''
  if (typeof v === 'object') return JSON.stringify(v, null, 2)
  return String(v)
}
type Pub = {is_published: boolean; version: number; public_path: string | null; published_at: string | null; bytes: number; html: string | null}
type PageDetail = {page: PageRow; fields: Field[]; columns: Column[]; publication: Pub}
type Props = {
  busy: boolean
  isAdmin: boolean
  action: (fn: () => Promise<void>) => Promise<void>
  api: <T>(path: string, options?: RequestInit) => Promise<T>
  json: (o: unknown) => string
  notify: (msg: string) => void
  moduleName?: string          // when set, show this module directly (sidebar-driven)
  onCountsChanged?: () => void  // ping parent (sidebar) to refresh page counts
}

export default function ModulesPanel({busy, isAdmin, action, api, json, notify, moduleName, onCountsChanged}: Props) {
  const external = moduleName != null  // sidebar-driven mode (module chosen on the left)
  const [mods, setMods] = useState<Module[]>([])
  const [sel, setSel] = useState('')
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
  const [preview, setPreview] = useState(false)
  const [adding, setAdding] = useState(false)
  const [locked, setLocked] = useState(false)          // legacy-backed page: read-only
  const [meta, setMeta] = useState<PageRow | null>(null) // full page (seo, template, legacy id)
  const [origValues, setOrigValues] = useState<Record<string, unknown>>({}) // raw stored values
  const [archived, setArchived] = useState(false)        // backing legacy page is soft-deleted
  const [archivedPages, setArchivedPages] = useState<PageRow[]>([])
  const [showArchived, setShowArchived] = useState(false)
  const [legacyEdit, setLegacyEdit] = useState(false)   // legacy compatibility editor open

  function loadMods() {
    return api<Module[]>('/api/modules').then(m => {
      setMods(m)
      if (!external) setSel(p => (m.some(x => x.name === p) ? p : (m[0]?.name || '')))
    }).catch(() => {})
  }
  // When the sidebar drives which module is shown, follow it; otherwise manage
  // our own internal module list.
  useEffect(() => { if (external) setSel(moduleName!); else loadMods() }, [moduleName, external]) // eslint-disable-line react-hooks/exhaustive-deps

  function loadPages(name: string) { api<PageRow[]>(`/api/modules/${name}/pages`).then(setPages).catch(() => {}) }
  function loadArchived(name: string) { api<PageRow[]>(`/api/modules/${name}/pages/archived`).then(setArchivedPages).catch(() => setArchivedPages([])) }
  function resetPageState() { setOpenId(null); setAdding(false); setPreview(false); setLocked(false); setArchived(false); setMeta(null); setLegacyEdit(false) }
  useEffect(() => {
    if (!sel) { setMod(null); setPages([]); setArchivedPages([]); return }
    api<Module>(`/api/modules/${sel}`).then(setMod).catch(() => {})
    loadPages(sel); loadArchived(sel); resetPageState(); setShowArchived(false)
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
  function refresh() { loadPages(sel); loadMods(); onCountsChanged?.() }

  function startAdd() {
    if (!mod) return
    // Clear any previously-opened (possibly locked) page so it cannot block a new one.
    setLocked(false); setArchived(false); setMeta(null); setOpenId(null); setPreview(false)
    setAdding(true); setTitle('')
    setVals(Object.fromEntries(mod.admin_form.map(f => [f.name, ''])))
  }
  function openPage(id: number) {
    api<PageDetail>(`/api/modules/${sel}/pages/${id}`).then(d => {
      setOpenId(id); setAdding(false); setPreview(false)
      setFields(d.fields); setColumns(d.columns || [])
      setTitle(d.page.title); setSlug(d.page.slug); setStatus(d.page.status); setPub(d.publication)
      setLocked(!!d.page.legacy_locked); setArchived(!!d.page.legacy_archived); setMeta(d.page)
      // Preserve EVERY stored value, including keys that are no longer in the
      // module manifest (legacy fields); render complex values as readable JSON.
      const raw = (d.page.values || {}) as Record<string, unknown>
      setOrigValues(raw)
      const keys = new Set<string>([...d.fields.map(f => f.name), ...Object.keys(raw)])
      setVals(Object.fromEntries([...keys].map(k => [k, toDisplay(raw[k])])))
    }).catch(() => {})
  }
  function back() { resetPageState() }

  function publish() {
    if (openId == null || locked) return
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
      notify('Page created'); setAdding(false); refresh(); openPage(p.id)
    })
  }
  // On save, keep nested objects/arrays exactly as stored -- never write back the
  // JSON string we rendered for display, which would convert them to strings.
  function buildSaveValues() {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(vals)) {
      const orig = origValues[k]
      if (orig !== null && typeof orig === 'object') out[k] = orig
      else if (v !== '') out[k] = v
    }
    return out
  }
  function save() {
    if (openId == null || locked) return
    action(async () => {
      await api(`/api/modules/${sel}/pages/${openId}`, {method: 'PATCH', body: json({title, values: buildSaveValues()})})
      notify('Saved'); refresh()
    })
  }
  function del(id: number) {
    if (locked) return
    if (!window.confirm('Delete this page?')) return
    action(async () => { await api(`/api/modules/${sel}/pages/${id}`, {method: 'DELETE'}); notify('Deleted'); back(); refresh() })
  }

  const formFields = adding ? (mod?.admin_form || []) : fields
  // Stored value keys that are no longer in the module manifest -- preserved and
  // shown (read-only) rather than discarded.
  const legacyExtraKeys = (!adding && openId != null)
    ? Object.keys(vals).filter(k => !formFields.some(f => f.name === k))
    : []

  return <>
    <div className="page-top">
      <div><div className="small-label">{external ? (sel ? (mod?.singleton ? 'OTHER · SINGLE PAGE' : 'MODULE') : 'CONTENT') : 'CONTENT'}</div>
        <h1>{external ? (sel ? (mod?.label || moduleName) : 'Modules') : 'Modules'}</h1>
        <p>{external
          ? (mod?.singleton
            ? 'A single page — its fields come from the WE function file and are stored as one row in the database.'
            : 'Fields come from the WE function file. Each page you add is stored as a row; every heading is a column and its value is the row data.')
          : 'Modules come from the WE repo. Pick a module, add pages, and the fields you enter are stored in the database.'}</p></div>
      {isAdmin && <button type="button" className="row-action" disabled={busy} onClick={sync}><RefreshCw size={15}/> Sync from WE</button>}
    </div>
    <div style={{display: 'grid', gridTemplateColumns: external ? '1fr' : '240px 1fr', gap: '24px', alignItems: 'start'}}>
      {!external && <aside><nav className="navigation" aria-label="Modules">
        {mods.map(m => <button key={m.name} type="button" className={'nav-item' + (m.name === sel ? ' active' : '')} onClick={() => setSel(m.name)}>
          <Boxes size={16}/><span>{m.label}</span><span style={{marginLeft: 'auto', opacity: .7, fontSize: '12px'}}>{m.page_count}</span>
        </button>)}
        {!mods.length && <div className="empty">No modules yet. Click “Sync from WE”.</div>}
      </nav></aside>}
      <section>
        {!mod ? <div className="empty">{external ? (sel ? 'Loading…' : 'Select a module or page from the left.') : (mods.length ? 'Select a module.' : 'Sync modules from the WE repo to begin.')}</div>
          : (legacyEdit && openId != null) ? <LegacyEditor
              moduleName={sel} pageId={openId} busy={busy} api={api} json={json} notify={notify} action={action}
              onClose={() => setLegacyEdit(false)}
              onSaved={() => { refresh(); openPage(openId) }}/>
          : (openId != null || adding) ? <>
            <button type="button" className="quiet-action" onClick={back}><ArrowLeft size={14}/> Back to {mod.label}</button>
            <h2 style={{marginTop: '8px'}}>{adding ? `New ${mod.label} page` : title || 'Edit page'}</h2>
            {!adding && locked && <div className="alert" role="status" style={{display: 'flex', gap: '8px', alignItems: 'flex-start', margin: '10px 0', padding: '12px 14px', border: `1px solid ${archived ? '#c0392b' : '#e0b000'}`, background: archived ? '#fdecea' : '#fff8e1', borderRadius: '8px', fontSize: '13px'}}>
              <Lock size={16} style={{flex: '0 0 auto', marginTop: '1px'}}/>
              {archived
                ? <span><strong>Archived legacy page.</strong> Its backing legacy page is soft-deleted, so this is <strong>not live</strong> and its public URL may no longer resolve. Any stored publication is a saved render snapshot, not proof the page is live. The record and snapshots are preserved for reference; it is read-only and cannot be reactivated or republished.</span>
                : meta?.legacy_editable
                  ? <span><strong>Legacy page.</strong> This page is backed by preserved legacy content. Use <strong>Edit content</strong> to open the legacy-compatible editor, which edits it safely through its original template fields. Its content, SEO, template snapshot and publication history are kept; the generic editor, delete and republish stay disabled.</span>
                  : <span><strong>Protected legacy page.</strong> This page is backed by preserved legacy content and is read-only — its template snapshot has no editable fields, so it can't be opened in the compatibility editor yet. Its content, SEO, template information and publication snapshots are kept; editing, deleting and republishing are disabled.</span>}
            </div>}
            {!adding && <div className="detail-grid" style={{display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: '10px', margin: '10px 0 16px', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', fontSize: '13px'}}>
              {meta?.legacy_page_id != null && <div><div className="small-label">LEGACY PAGE ID</div><code>{meta.legacy_page_id}</code></div>}
              <div><div className="small-label">SLUG</div><code>/{slug}/</code></div>
              <div><div className="small-label">STATUS</div><span className={`status ${status}`}>{status}</span></div>
              <div><div className="small-label">DB TABLE</div><code>{mod.table || '—'}</code></div>
              <div><div className="small-label">COLUMNS</div>{columns.length || mod.field_count}</div>
              <div><div className="small-label">{archived ? 'STORED SNAPSHOT' : 'PUBLISHED'}</div>{
                pub?.is_published
                  ? (archived ? `v${pub.version} · not live` : `v${pub.version}`)
                  : 'not yet'
              }</div>
              {pub?.is_published && <div><div className="small-label">STATIC FILE</div><code>{pub.public_path}</code></div>}
              {pub?.published_at && <div><div className="small-label">LAST PUBLISH</div>{new Date(pub.published_at).toLocaleString()}</div>}
            </div>}
            <label style={{display: 'block', margin: '8px 0'}}>Page title<input value={title} readOnly={locked} onChange={e => setTitle(e.target.value)} style={{width: '100%'}}/></label>
            {formFields.map(f => <label key={f.name} style={{display: 'block', margin: '10px 0'}}>
              {f.label} <span style={{opacity: .5, fontSize: '11px'}}>({f.type}) · column <code>{f.name}</code></span>
              {f.type === 'textarea' || f.type === 'repeater'
                ? <textarea value={vals[f.name] || ''} readOnly={locked} onChange={e => setVals({...vals, [f.name]: e.target.value})} rows={f.type === 'repeater' ? 4 : 3} style={{width: '100%'}} placeholder={f.type === 'repeater' ? 'One item per line, or JSON' : ''}/>
                : f.type === 'checkbox'
                  ? <input type="checkbox" checked={vals[f.name] === 'true'} disabled={locked} onChange={e => setVals({...vals, [f.name]: e.target.checked ? 'true' : ''})}/>
                  : <input value={vals[f.name] || ''} readOnly={locked} onChange={e => setVals({...vals, [f.name]: e.target.value})} style={{width: '100%'}}/>}
            </label>)}
            {!adding && legacyExtraKeys.length > 0 && <div style={{margin: '12px 0', padding: '12px', border: '1px dashed #c9a100', borderRadius: '8px'}}>
              <div className="small-label">LEGACY FIELDS (kept, not in the current module manifest)</div>
              {legacyExtraKeys.map(k => <label key={k} style={{display: 'block', margin: '8px 0'}}>
                <code>{k}</code>
                <textarea value={vals[k] || ''} readOnly rows={2} style={{width: '100%'}}/>
              </label>)}
            </div>}
            {!adding && locked && (meta?.seo || meta?.template_snapshot) && <div style={{margin: '12px 0', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', fontSize: '12px'}}>
              {meta?.seo && <><div className="small-label">SEO METADATA</div><pre style={{whiteSpace: 'pre-wrap', margin: '4px 0 10px'}}>{json(meta.seo)}</pre></>}
              {meta?.template_snapshot && <><div className="small-label">TEMPLATE SNAPSHOT</div><pre style={{whiteSpace: 'pre-wrap', margin: '4px 0 0'}}>{json(meta.template_snapshot)}</pre></>}
            </div>}
            <div style={{display: 'flex', gap: '8px', marginTop: '12px', flexWrap: 'wrap'}}>
              {!adding && locked && !archived && meta?.legacy_editable && <button type="button" className="row-action" disabled={busy} onClick={() => setLegacyEdit(true)}><Pencil size={15}/> Edit content</button>}
              {!locked && (adding ? <button type="button" className="row-action" disabled={busy || !title.trim()} onClick={create}><Plus size={15}/> Create page</button>
                : <button type="button" className="row-action" disabled={busy} onClick={save}><Save size={15}/> Save</button>)}
              {!locked && openId != null && isAdmin && <button type="button" className="row-action" disabled={busy} onClick={publish}><Upload size={15}/> {pub?.is_published ? 'Republish' : 'Publish'}</button>}
              {!adding && pub?.html && <button type="button" className="quiet-action" onClick={() => setPreview(p => !p)}><Eye size={15}/> {preview ? 'Hide preview' : 'Preview static'}</button>}
              {!locked && openId != null && isAdmin && <button type="button" className="quiet-action danger" onClick={() => del(openId)}><Trash2 size={15}/> Delete</button>}
            </div>
            {!adding && preview && pub?.html && <iframe title="Published preview" srcDoc={pub.html} style={{width: '100%', height: '420px', marginTop: '14px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', background: '#fff'}}/>}
          </> : <>
            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', gap: '12px'}}>
              <div><h2 style={{margin: 0}}>{mod.label}</h2><small>{mod.field_count} fields · table <code>{mod.table}</code> · {pages.length} active page(s)</small></div>
              <div style={{display: 'flex', gap: '8px'}}>
                {archivedPages.length > 0 && <button type="button" className="quiet-action" onClick={() => setShowArchived(s => !s)}>
                  <Archive size={15}/> {showArchived ? 'Hide archived' : `Archived (${archivedPages.length})`}
                </button>}
                {isAdmin && <button type="button" className="row-action" onClick={startAdd}><Plus size={15}/> Add page</button>}
              </div>
            </div>
            <div className="list-table">
              <div className="list-header"><span>No.</span><span>Page</span><span>URL</span><span>Status</span><span>Action</span></div>
              {pages.map((p, i) => <div className="list-row" key={p.id}>
                <span className="number">{String(i + 1).padStart(2, '0')}</span>
                <strong>{p.title}{p.legacy_locked && <span title="Legacy-backed, read-only" style={{marginLeft: 6, color: '#b8860b', fontSize: '11px'}}><Lock size={11} style={{verticalAlign: '-1px'}}/> legacy</span>}</strong>
                <span>/{p.slug}/</span><span className={`status ${p.status}`}>{p.status}</span>
                <div className="row-actions"><button type="button" className="quiet-action" onClick={() => openPage(p.id)}>{p.legacy_locked ? 'View' : 'Open'}</button></div>
              </div>)}
              {!pages.length && <div className="empty">No active pages in this module.</div>}
            </div>
            {showArchived && <div className="list-table" style={{marginTop: '16px'}}>
              <div className="small-label" style={{margin: '4px 2px'}}><Archive size={11} style={{verticalAlign: '-1px'}}/> ARCHIVED — backing legacy page deleted; not live (read-only)</div>
              <div className="list-header"><span>No.</span><span>Page</span><span>URL</span><span>Status</span><span>Action</span></div>
              {archivedPages.map((p, i) => <div className="list-row" key={p.id} style={{opacity: .8}}>
                <span className="number">{String(i + 1).padStart(2, '0')}</span>
                <strong>{p.title} <span style={{marginLeft: 6, color: '#c0392b', fontSize: '11px'}}><Archive size={11} style={{verticalAlign: '-1px'}}/> archived</span></strong>
                <span>/{p.slug}/</span><span className="status archived">archived</span>
                <div className="row-actions"><button type="button" className="quiet-action" onClick={() => openPage(p.id)}>View</button></div>
              </div>)}
            </div>}
          </>}
      </section>
    </div>
  </>
}
