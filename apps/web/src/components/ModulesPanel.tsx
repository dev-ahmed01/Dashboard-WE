import {useEffect, useState} from 'react'
import {Boxes, Plus, RefreshCw, Trash2, ArrowLeft, Save} from 'lucide-react'

type Field = {name: string; label: string; type: string}
type Module = {name: string; label: string; table: string; admin_form: Field[]; field_count: number; page_count: number}
type PageRow = {id: number; module: string; title: string; slug: string; values: Record<string, unknown>; status: string}
type Props = {
  busy: boolean
  isAdmin: boolean
  action: (fn: () => Promise<void>) => Promise<void>
  api: <T>(path: string, options?: RequestInit) => Promise<T>
  json: (o: unknown) => string
  notify: (msg: string) => void
}

export default function ModulesPanel({busy, isAdmin, action, api, json, notify}: Props) {
  const [mods, setMods] = useState<Module[]>([])
  const [sel, setSel] = useState('')
  const [mod, setMod] = useState<Module | null>(null)
  const [pages, setPages] = useState<PageRow[]>([])
  const [openId, setOpenId] = useState<number | null>(null)
  const [fields, setFields] = useState<Field[]>([])
  const [vals, setVals] = useState<Record<string, string>>({})
  const [title, setTitle] = useState('')
  const [adding, setAdding] = useState(false)

  function loadMods() {
    return api<Module[]>('/api/modules').then(m => {
      setMods(m); setSel(p => (m.some(x => x.name === p) ? p : (m[0]?.name || '')))
    }).catch(() => {})
  }
  useEffect(() => { loadMods() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  function loadPages(name: string) { api<PageRow[]>(`/api/modules/${name}/pages`).then(setPages).catch(() => {}) }
  useEffect(() => {
    if (!sel) { setMod(null); setPages([]); return }
    api<Module>(`/api/modules/${sel}`).then(setMod).catch(() => {})
    loadPages(sel); setOpenId(null); setAdding(false)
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
    setAdding(true); setOpenId(null); setTitle('')
    setVals(Object.fromEntries(mod.admin_form.map(f => [f.name, ''])))
  }
  function openPage(id: number) {
    api<{page: PageRow; fields: Field[]}>(`/api/modules/${sel}/pages/${id}`).then(d => {
      setOpenId(id); setAdding(false); setFields(d.fields); setTitle(d.page.title)
      setVals(Object.fromEntries(d.fields.map(f => [f.name, String(d.page.values?.[f.name] ?? '')])))
    }).catch(() => {})
  }
  function back() { setOpenId(null); setAdding(false) }

  function create() {
    if (!mod || !title.trim()) return
    action(async () => {
      const p = await api<PageRow>(`/api/modules/${sel}/pages`, {method: 'POST', body: json({title, values: clean(vals)})})
      notify('Page created'); setAdding(false); refresh(); openPage(p.id)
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
      <div><div className="small-label">CONTENT</div><h1>Modules</h1>
        <p>Modules come from the WE repo. Pick a module, add pages, and the fields you enter are stored in the database.</p></div>
      {isAdmin && <button type="button" className="row-action" disabled={busy} onClick={sync}><RefreshCw size={15}/> Sync from WE</button>}
    </div>
    <div style={{display: 'grid', gridTemplateColumns: '240px 1fr', gap: '24px', alignItems: 'start'}}>
      <aside><nav className="navigation" aria-label="Modules">
        {mods.map(m => <button key={m.name} type="button" className={'nav-item' + (m.name === sel ? ' active' : '')} onClick={() => setSel(m.name)}>
          <Boxes size={16}/><span>{m.label}</span><span style={{marginLeft: 'auto', opacity: .7, fontSize: '12px'}}>{m.page_count}</span>
        </button>)}
        {!mods.length && <div className="empty">No modules yet. Click “Sync from WE”.</div>}
      </nav></aside>
      <section>
        {!mod ? <div className="empty">{mods.length ? 'Select a module.' : 'Sync modules from the WE repo to begin.'}</div>
          : (openId != null || adding) ? <>
            <button type="button" className="quiet-action" onClick={back}><ArrowLeft size={14}/> Back to {mod.label}</button>
            <h2 style={{marginTop: '8px'}}>{adding ? `New ${mod.label} page` : 'Edit page'}</h2>
            <label style={{display: 'block', margin: '8px 0'}}>Page title<input value={title} onChange={e => setTitle(e.target.value)} style={{width: '100%'}}/></label>
            {formFields.map(f => <label key={f.name} style={{display: 'block', margin: '10px 0'}}>
              {f.label} <span style={{opacity: .5, fontSize: '11px'}}>({f.type})</span>
              {f.type === 'textarea' || f.type === 'repeater'
                ? <textarea value={vals[f.name] || ''} onChange={e => setVals({...vals, [f.name]: e.target.value})} rows={f.type === 'repeater' ? 4 : 3} style={{width: '100%'}} placeholder={f.type === 'repeater' ? 'One item per line, or JSON' : ''}/>
                : f.type === 'checkbox'
                  ? <input type="checkbox" checked={vals[f.name] === 'true'} onChange={e => setVals({...vals, [f.name]: e.target.checked ? 'true' : ''})}/>
                  : <input value={vals[f.name] || ''} onChange={e => setVals({...vals, [f.name]: e.target.value})} style={{width: '100%'}}/>}
            </label>)}
            <div style={{display: 'flex', gap: '8px', marginTop: '12px'}}>
              {adding ? <button type="button" className="row-action" disabled={busy || !title.trim()} onClick={create}><Plus size={15}/> Create page</button>
                : <button type="button" className="row-action" disabled={busy} onClick={save}><Save size={15}/> Save</button>}
              {openId != null && isAdmin && <button type="button" className="quiet-action danger" onClick={() => del(openId)}><Trash2 size={15}/> Delete</button>}
            </div>
          </> : <>
            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', gap: '12px'}}>
              <div><h2 style={{margin: 0}}>{mod.label}</h2><small>{mod.field_count} fields · table <code>{mod.table}</code> · {mod.page_count} page(s)</small></div>
              {isAdmin && <button type="button" className="row-action" onClick={startAdd}><Plus size={15}/> Add page</button>}
            </div>
            <div className="list-table">
              <div className="list-header"><span>No.</span><span>Page</span><span>URL</span><span>Status</span><span>Action</span></div>
              {pages.map((p, i) => <div className="list-row" key={p.id}>
                <span className="number">{String(i + 1).padStart(2, '0')}</span>
                <strong>{p.title}</strong><span>/{p.slug}/</span><span className={`status ${p.status}`}>{p.status}</span>
                <div className="row-actions"><button type="button" className="quiet-action" onClick={() => openPage(p.id)}>Open</button></div>
              </div>)}
              {!pages.length && <div className="empty">No pages yet in this module.</div>}
            </div>
          </>}
      </section>
    </div>
  </>
}
