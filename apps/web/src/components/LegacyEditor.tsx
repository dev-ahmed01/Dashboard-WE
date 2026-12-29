import {useEffect, useState} from 'react'
import {ArrowLeft, Save, Lock, RotateCcw, Eye} from 'lucide-react'

type SchemaField = {
  key: string; label: string; kind: string; supported: boolean
  editable: boolean; shared: boolean
  mode?: string | null; global_key?: string | null; section_id?: string | null
  default?: unknown; has_saved: boolean; value: unknown
}
type Coverage = {saved_fields: number; placed: number; unresolved: {key: string; reason: string}[]; parity: 'ok' | 'incomplete' | 'unknown'}
type PreviewResult = {available: boolean; html: string | null; reason?: string; warnings: string[]; note?: string; coverage?: Coverage}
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
  const [seo, setSeo] = useState<Record<string, unknown>>({})
  const [seoDirty, setSeoDirty] = useState(false)
  const [preview, setPreview] = useState<PreviewResult | null>(null)
  const [previewing, setPreviewing] = useState(false)

  function load() {
    api<EditorResponse>(`/api/modules/${moduleName}/pages/${pageId}/legacy-editor`).then(d => {
      setData(d); setToken(d.concurrency_token); setTitle(d.page.title)
      setSeo((d.seo || {}) as Record<string, unknown>); setSeoDirty(false); setPreview(null)
      const seed: Record<string, string> = {}
      for (const s of d.schema.sections) for (const f of s.fields) seed[f.key] = f.has_saved ? toText(f.value) : ''
      setEdited(seed); setDirty(new Set())
    }).catch(() => {})
  }
  function setSeoField(k: string, v: string) { setSeo(s => ({...s, [k]: v})); setSeoDirty(true) }
  function runPreview() {
    setPreviewing(true)
    api<PreviewResult>(`/api/modules/${moduleName}/pages/${pageId}/legacy-preview`)
      .then(setPreview).catch(() => setPreview({available: false, html: null, reason: 'request_failed', warnings: []}))
      .finally(() => setPreviewing(false))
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
      if (!f || !f.editable) continue   // shared/static/unsupported never submitted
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
    const payload: Record<string, unknown> = {values, expected_updated_at: token, title}
    if (seoDirty) payload.seo = seo
    action(async () => {
      try {
        const r = await api<{page: PageRow; concurrency_token: string}>(
          `/api/modules/${moduleName}/pages/${pageId}/legacy`,
          {method: 'PATCH', body: json(payload)})
        setToken(r.concurrency_token); setDirty(new Set()); setSeoDirty(false); setPreview(null)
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
        const hint = <span style={{opacity: .55, fontSize: '11px'}}> ({f.kind}){f.shared ? ' · shared/static' : ''} · <code>{f.key}</code>{!f.has_saved && f.default != null ? ' · default (not saved)' : ''}</span>
        // Not editable per-page: unsupported kind, or static/global/shared content.
        if (!f.editable) return <label key={f.key} style={{display: 'block', margin: '10px 0'}}>
          {f.label}{hint} <span style={{color: '#b8860b', fontSize: '11px'}}><Lock size={10}/> {f.shared ? 'shared — edit elsewhere' : 'read-only'}</span>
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

    <fieldset style={{margin: '14px 0', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px'}}>
      <legend style={{padding: '0 6px', fontSize: '13px', fontWeight: 600}}>SEO</legend>
      {(['title', 'description', 'canonical'] as const).map(k => <label key={k} style={{display: 'block', margin: '8px 0'}}>
        {k[0].toUpperCase() + k.slice(1)} <code style={{opacity: .55, fontSize: '11px'}}>seo.{k}</code>
        {k === 'description'
          ? <textarea value={String(seo[k] ?? '')} rows={2} onChange={e => setSeoField(k, e.target.value)} style={{width: '100%'}}/>
          : <input value={String(seo[k] ?? '')} onChange={e => setSeoField(k, e.target.value)} style={{width: '100%'}}/>}
      </label>)}
      {Object.keys(seo).some(k => !['title', 'description', 'canonical'].includes(k)) &&
        <div style={{fontSize: '11px', opacity: .6, marginTop: '4px'}}>Other preserved SEO keys are kept unchanged on save.</div>}
    </fieldset>

    <fieldset style={{margin: '14px 0', padding: '12px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px'}}>
      <legend style={{padding: '0 6px', fontSize: '13px', fontWeight: 600}}>Publication history</legend>
      {data.publication?.is_published
        ? <div style={{fontSize: '13px'}}>Latest stored snapshot <strong>v{data.publication.version}</strong>
            {data.publication.published_at ? ` · ${new Date(data.publication.published_at).toLocaleString()}` : ''}
            <div style={{fontSize: '11px', opacity: .65, marginTop: '2px'}}>Snapshot of a past render — not proof the page is live now. Publishing legacy pages to the live site is disabled pending template-parity verification.</div></div>
        : <div style={{fontSize: '13px', opacity: .7}}>No publication snapshots recorded.</div>}
    </fieldset>

    <div style={{display: 'flex', gap: '8px', marginTop: '12px', flexWrap: 'wrap'}}>
      <button type="button" className="row-action" disabled={busy || (dirty.size === 0 && !seoDirty)} onClick={save}><Save size={15}/> Save draft</button>
      <button type="button" className="quiet-action" disabled={busy || (dirty.size === 0 && !seoDirty)} onClick={load}><RotateCcw size={15}/> Discard changes</button>
      <button type="button" className="quiet-action" disabled={busy || previewing} onClick={runPreview}><Eye size={15}/> {previewing ? 'Rendering…' : 'Preview draft'}</button>
    </div>

    {preview && (preview.available
      ? <div style={{marginTop: '14px'}}>
          {(() => {
            const cov = preview.coverage
            const parity = cov?.parity || 'unknown'
            const color = parity === 'ok' ? '#1a7f37' : parity === 'incomplete' ? '#c0392b' : '#b8860b'
            const msg = parity === 'ok' ? `verified — all ${cov?.placed} saved value(s) placed`
              : parity === 'incomplete' ? `NOT verified — ${cov?.unresolved.length} saved value(s) not placed by this template (${(cov?.unresolved || []).map(u => u.key).join(', ')})`
              : 'not verifiable — this page has no saved values to place, so a clean preview does not prove parity'
            return <div className="small-label" style={{color}}>DRAFT PREVIEW — original template, not live · parity: {parity.toUpperCase()} — {msg}</div>
          })()}
          <iframe title="Legacy draft preview" srcDoc={preview.html || ''} sandbox="" style={{width: '100%', height: '460px', marginTop: '6px', border: '1px solid var(--line,#e5e5e5)', borderRadius: '8px', background: '#fff'}}/>
        </div>
      : <div className="alert" role="status" style={{marginTop: '12px', padding: '12px 14px', border: '1px solid #e0b000', background: '#fff8e1', borderRadius: '8px', fontSize: '13px'}}>
          Preview unavailable ({preview.reason || 'unknown'}). The original template HTML couldn't be rendered safely, so no preview is shown — this never falls back to a generic layout.
        </div>)}
  </>
}
