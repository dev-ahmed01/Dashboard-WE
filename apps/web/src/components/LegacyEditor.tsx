import {useEffect, useState} from 'react'
import {ArrowLeft, Save, Lock, RotateCcw} from 'lucide-react'

type SchemaField = {
  key: string; label: string; kind: string; supported: boolean
  mode?: string | null; global_key?: string | null; section_id?: string | null
  default?: unknown; has_saved: boolean; value: unknown
}
type SchemaSection = {id: string; name: string; order: number; fields: SchemaField[]}
type EditorSchema = {
  name?: string | null; version?: number | null; object_key?: string | null
  sections: SchemaSection[]; unknown_fields: {key: string; value: unknown}[]
  field_count: number; saved_count: number
}
type PageRow = {id: number; title: string; slug: string; status: string; seo?: Record<string, unknown> | null}
type Pub = {is_published: boolean; version: number; public_path: string | null; published_at: string | null}
type EditorResponse = {
  page: PageRow; schema: EditorSchema; editable: boolean; archived: boolean
  concurrency_token: string; seo: Record<string, unknown> | null; publication: Pub | null; note: string | null
}
type Props = {
  moduleName: string; pageId: number; busy: boolean
  api: <T>(path: string, options?: RequestInit) => Promise<T>
  json: (o: unknown) => string
  notify: (msg: string) => void
  action: (fn: () => Promise<void>) => Promise<void>
  onClose: () => void
  onSaved: () => void
}

function toText(v: unknown): string {
  if (v === null || v === undefined) return ''
  if (typeof v === 'object') return JSON.stringify(v, null, 2)
  return String(v)
}
const STRUCTURED = new Set(['repeater', 'list', 'html', 'richtext'])

export default function LegacyEditor({moduleName, pageId, busy, api, json, notify, action, onClose, onSaved}: Props) {
  const [data, setData] = useState<EditorResponse | null>(null)
  const [title, setTitle] = useState('')
  const [edited, setEdited] = useState<Record<string, string>>({})
  const [dirty, setDirty] = useState<Set<string>>(new Set())
  const [token, setToken] = useState('')

  function load() {
    api<EditorResponse>(`/api/modules/${moduleName}/pages/${pageId}/legacy-editor`).then(d => {
      setData(d); setToken(d.concurrency_token); setTitle(d.page.title)
      const seed: Record<string, string> = {}
      for (const s of d.schema.sections) for (const f of s.fields) seed[f.key] = f.has_saved ? toText(f.value) : ''
      setEdited(seed); setDirty(new Set())
    }).catch(() => {})
  }
  useEffect(load, [pageId, moduleName]) // eslint-disable-line react-hooks/exhaustive-deps

  function setField(key: string, v: string) {
    setEdited(e => ({...e, [key]: v}))
    setDirty(d => new Set(d).add(key))
  }

  function fieldByKey(key: string): SchemaField | undefined {
    for (const s of data?.schema.sections || []) { const f = s.fields.find(x => x.key === key); if (f) return f }
    return undefined
  }

  // Build the partial payload: ONLY changed, supported fields. Structured kinds
  // (or fields that were stored as objects) are parsed back to JSON so we never
  // convert a nested value into a string.
  function buildValues(): Record<string, unknown> | null {
    const out: Record<string, unknown> = {}
    for (const key of dirty) {
      const f = fieldByKey(key)
      if (!f || !f.supported) continue
      const raw = edited[key]
      const wantsJson = STRUCTURED.has(f.kind) || (f.value !== null && typeof f.value === 'object')
      if (f.kind === 'number') { out[key] = raw === '' ? null : Number(raw); continue }
      if (f.kind === 'boolean' || f.kind === 'checkbox') { out[key] = raw === 'true'; continue }
      if (wantsJson && raw.trim() !== '' && /^[[{]/.test(raw.trim())) {
        try { out[key] = JSON.parse(raw) } catch { notify(`Invalid JSON in "${f.label}" — fix it before saving`); return null }
      } else { out[key] = raw }
    }
    return out
  }

  function save() {
    if (!data || !data.editable) return
    const values = buildValues()
    if (values === null) return
    action(async () => {
      try {
        const r = await api<{page: PageRow; concurrency_token: string}>(
          `/api/modules/${moduleName}/pages/${pageId}/legacy`,
          {method: 'PATCH', body: json({values, expected_updated_at: token, title})})
        setToken(r.concurrency_token); setDirty(new Set())
        notify('Saved'); onSaved()
      } catch (e) {
        const msg = String((e as Error).message || '')
        if (msg.includes('409')) { notify('This page changed since you opened it — reloading'); load() }
        else notify(msg || 'Save failed')
      }
    })
  }

  if (!data) return <div className="empty">Loading editor…</div>
  const s = data.schema

  return <>
    <button type="button" className="quiet-action" onClick={onClose}><ArrowLeft size={14}/> Back</button>
    <h2 style={{marginTop: '8px'}}>{title || 'Edit legacy page'}</h2>

    <div className="alert" role="status" style={{display: 'flex', gap: '8px', alignItems: 'flex-start', margin: '10px 0', padding: '12px 14px', border: '1px solid #b7d7c2', background: '#f1f8f4', borderRadius: '8px', fontSize: '13px'}}>
      <span><strong>Legacy-compatible editor.</strong> Fields come from this page's preserved template snapshot
        (<code>{s.name || 'template'}</code> v{s.version ?? '—'}, {s.saved_count}/{s.field_count} fields have saved content).
        Edits are merged into the stored content — unedited fields, nested values, SEO and the template snapshot are kept exactly.
        Saving updates the draft only; publishing to the live site stays disabled until template-parity rendering is verified.</span>
    </div>

    <div className="detail-grid" style={{display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: '10px', margin: '10px 0 16px', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', fontSize: '13px'}}>
      <div><div className="small-label">SLUG</div><code>/{data.page.slug}/</code></div>
      <div><div className="small-label">STATUS</div><span className={`status ${data.page.status}`}>{data.page.status}</span></div>
      <div><div className="small-label">TEMPLATE</div><code>{s.object_key || s.name || '—'}</code></div>
      <div><div className="small-label">LIVE PUBLICATION</div>{
        data.publication?.is_published ? `stored snapshot v${data.publication.version} · not verified live` : 'none'
      }</div>
    </div>

    <label style={{display: 'block', margin: '8px 0'}}>Page title<input value={title} onChange={e => { setTitle(e.target.value) }} style={{width: '100%'}}/></label>

    {s.sections.map(sec => <fieldset key={sec.id} style={{margin: '14px 0', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px'}}>
      <legend style={{padding: '0 6px', fontSize: '13px', fontWeight: 600}}>{sec.name}</legend>
      {sec.fields.map(f => {
        const common = {value: edited[f.key] ?? '', style: {width: '100%'}}
        const hint = <span style={{opacity: .55, fontSize: '11px'}}> ({f.kind}){f.global_key ? ' · shared' : ''} · <code>{f.key}</code>{!f.has_saved && f.default != null ? ' · default (not saved)' : ''}</span>
        if (!f.supported) return <label key={f.key} style={{display: 'block', margin: '10px 0'}}>
          {f.label}{hint} <span style={{color: '#b8860b', fontSize: '11px'}}><Lock size={10}/> read-only</span>
          <textarea readOnly rows={2} value={toText(f.has_saved ? f.value : f.default)} style={{width: '100%', background: '#faf7ec'}}/>
        </label>
        if (f.kind === 'boolean' || f.kind === 'checkbox') return <label key={f.key} style={{display: 'block', margin: '10px 0'}}>
          <input type="checkbox" checked={edited[f.key] === 'true'} onChange={e => setField(f.key, e.target.checked ? 'true' : 'false')}/> {f.label}{hint}
        </label>
        const isArea = STRUCTURED.has(f.kind) || f.kind === 'textarea' || (f.value !== null && typeof f.value === 'object')
        return <label key={f.key} style={{display: 'block', margin: '10px 0'}}>
          {f.label}{hint}
          {isArea
            ? <textarea {...common} rows={STRUCTURED.has(f.kind) ? 5 : 3} onChange={e => setField(f.key, e.target.value)} placeholder={toText(f.default)}/>
            : <input {...common} type={f.kind === 'number' ? 'number' : 'text'} onChange={e => setField(f.key, e.target.value)} placeholder={toText(f.default)}/>}
        </label>
      })}
    </fieldset>)}

    {s.unknown_fields.length > 0 && <div style={{margin: '12px 0', padding: '12px', border: '1px dashed #c9a100', borderRadius: '8px'}}>
      <div className="small-label">STORED FIELDS NOT IN THE TEMPLATE (preserved, read-only)</div>
      {s.unknown_fields.map(u => <label key={u.key} style={{display: 'block', margin: '8px 0'}}>
        <code>{u.key}</code><textarea readOnly rows={2} value={toText(u.value)} style={{width: '100%', background: '#faf7ec'}}/>
      </label>)}
    </div>}

    {(data.seo) && <div style={{margin: '12px 0', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', fontSize: '12px'}}>
      <div className="small-label">SEO METADATA (preserved — edited only via supported SEO fields)</div>
      <pre style={{whiteSpace: 'pre-wrap', margin: '4px 0 0'}}>{json(data.seo)}</pre>
    </div>}

    <div style={{display: 'flex', gap: '8px', marginTop: '12px', flexWrap: 'wrap'}}>
      <button type="button" className="row-action" disabled={busy || dirty.size === 0} onClick={save}><Save size={15}/> Save draft</button>
      <button type="button" className="quiet-action" disabled={busy || dirty.size === 0} onClick={load}><RotateCcw size={15}/> Discard changes</button>
    </div>
  </>
}
