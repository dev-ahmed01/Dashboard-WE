import {describe, it, expect, vi} from 'vitest'
import {render, screen, fireEvent, waitFor} from '@testing-library/react'
import LegacyEditor from './LegacyEditor'

const SCHEMA = {
  name: 'Solution', version: 3, object_key: 'templates/solution.html', field_count: 4, saved_count: 1,
  sections: [
    {id: 'hero', name: 'Hero', order: 0, fields: [
      {key: 'section_1_field_1', label: 'Hero heading', kind: 'text', supported: true, editable: true, shared: false, section_id: 'hero',
       default: 'Default heading', has_saved: true, value: 'Saved heading'},
    ]},
    {id: 'body', name: 'Body', order: 1, fields: [
      {key: 'section_2_field_3', label: 'Body HTML', kind: 'html', supported: true, editable: true, shared: false, section_id: 'body',
       default: 'Default body copy', has_saved: false, value: null},
      {key: 'section_3_field_5', label: 'Benefits', kind: 'repeater', supported: true, editable: true, shared: false, section_id: 'body',
       default: null, has_saved: true, value: [{t: 'a'}, {t: 'b'}]},
      {key: '__design__', label: 'Design blob', kind: 'json', supported: false, editable: false, shared: false, section_id: 'body',
       default: null, has_saved: true, value: {raw: 1}},
      {key: 'footer_note', label: 'Footer', kind: 'text', supported: true, editable: false, shared: true, section_id: 'body',
       mode: 'global', default: null, has_saved: true, value: 'Shared footer'},
    ]},
  ],
  unknown_fields: [{key: 'legacy_only_key', value: {nested: [1, 2]}}],
}
const EDITOR = {
  page: {id: 7, title: 'Virtual Office', slug: 'managed-office/virtual-office', status: 'published', seo: {title: 'VO'}},
  schema: SCHEMA, editable: true, archived: false, concurrency_token: '2026-12-29T00:00:00+00:00',
  seo: {title: 'VO'}, publication: {is_published: true, version: 2, public_path: 'x', published_at: null}, note: null,
}

function makeApi(patchSpy?: (body: unknown) => void) {
  return vi.fn(async (path: string, options?: RequestInit) => {
    if (path.endsWith('/legacy-editor')) return EDITOR
    if (path.endsWith('/legacy') && options?.method === 'PATCH') {
      patchSpy?.(JSON.parse(String(options.body)))
      return {page: EDITOR.page, concurrency_token: '2026-12-29T01:00:00+00:00'}
    }
    return {}
  })
}

function renderEditor(api: ReturnType<typeof makeApi>, onSaved = () => {}) {
  render(<LegacyEditor moduleName="solution" pageId={7} busy={false} api={api as never}
    json={JSON.stringify} notify={() => {}} action={async (fn) => { await fn() }}
    onClose={() => {}} onSaved={onSaved}/>)
}

describe('LegacyEditor', () => {
  it('renders sections and fields from the template snapshot, saved vs default', async () => {
    renderEditor(makeApi())
    expect(await screen.findByDisplayValue('Saved heading')).toBeTruthy()      // saved value shown
    expect(screen.getByText('Hero')).toBeTruthy()
    expect(screen.getByText('Body')).toBeTruthy()
    // default is shown as a hint, not written into the input
    expect(screen.getByText(/default \(not saved\)/i)).toBeTruthy()
  })

  it('shows unsupported fields and unknown stored fields as read-only (preserved)', async () => {
    renderEditor(makeApi())
    await screen.findByDisplayValue('Saved heading')
    expect(screen.getAllByText(/read-only/i).length).toBeGreaterThan(0)         // __design__ unsupported
    expect(screen.getByText('legacy_only_key')).toBeTruthy()                    // unknown field preserved
    // the unsupported design blob is rendered but not editable
    const design = screen.getByDisplayValue(/"raw": 1/)
    expect((design as HTMLTextAreaElement).readOnly).toBe(true)
  })

  it('save sends ONLY edited supported fields + the concurrency token', async () => {
    let body: any = null
    const api = makeApi(b => { body = b })
    renderEditor(api)
    const input = await screen.findByDisplayValue('Saved heading')
    fireEvent.change(input, {target: {value: 'New heading'}})
    fireEvent.click(screen.getByText('Save draft'))
    await waitFor(() => expect(body).not.toBeNull())
    expect(body.expected_updated_at).toBe('2026-12-29T00:00:00+00:00')
    expect(Object.keys(body.values)).toEqual(['section_1_field_1'])             // only the edited field
    expect(body.values.section_1_field_1).toBe('New heading')
    expect('__design__' in body.values).toBe(false)                            // unsupported never sent
  })

  it('parses a structured (repeater) field back to JSON instead of a string on save', async () => {
    let body: any = null
    const api = makeApi(b => { body = b })
    renderEditor(api)
    const benefits = await screen.findByDisplayValue(/"t": "a"/)
    fireEvent.change(benefits, {target: {value: '[{"t":"c"}]'}})
    fireEvent.click(screen.getByText('Save draft'))
    await waitFor(() => expect(body).not.toBeNull())
    expect(Array.isArray(body.values.section_3_field_5)).toBe(true)             // kept as JSON array
    expect(body.values.section_3_field_5[0].t).toBe('c')
  })

  it('Save is disabled until something changes', async () => {
    renderEditor(makeApi())
    await screen.findByDisplayValue('Saved heading')
    expect((screen.getByText('Save draft').closest('button') as HTMLButtonElement).disabled).toBe(true)
  })
})

  it('shared/global field is read-only and never submitted', async () => {
    let body: any = null
    const api = makeApi(b => { body = b })
    renderEditor(api)
    const shared = await screen.findByDisplayValue('Shared footer')
    expect((shared as HTMLTextAreaElement).readOnly).toBe(true)
    expect(screen.getAllByText(/shared — edit elsewhere/i).length).toBeGreaterThan(0)
    // editing a page field + saving must not carry the shared field
    fireEvent.change(screen.getByDisplayValue('Saved heading'), {target: {value: 'X'}})
    fireEvent.click(screen.getByText('Save draft'))
    await waitFor(() => expect(body).not.toBeNull())
    expect('footer_note' in body.values).toBe(false)
  })

  it('SEO edits are sent as seo only when changed', async () => {
    let body: any = null
    const api = makeApi(b => { body = b })
    renderEditor(api)
    await screen.findByDisplayValue('Saved heading')
    const descInput = screen.getByText(/seo.description/i).closest('label')!.querySelector('textarea')!
    fireEvent.change(descInput, {target: {value: 'New meta description'}})
    fireEvent.click(screen.getByText('Save draft'))
    await waitFor(() => expect(body).not.toBeNull())
    expect(body.seo.description).toBe('New meta description')
    expect(body.seo.title).toBe('VO')   // preserved existing seo key
  })

  it('draft preview shows a fail-safe message when the template is unavailable', async () => {
    const api = vi.fn(async (path: string) => {
      if (path.endsWith('/legacy-editor')) return EDITOR
      if (path.endsWith('/legacy-preview')) return {available: false, html: null, reason: 'template_html_unavailable', warnings: []}
      return {}
    })
    renderEditor(api as never)
    await screen.findByDisplayValue('Saved heading')
    fireEvent.click(screen.getByText('Preview draft'))
    expect(await screen.findByText(/Preview unavailable/i)).toBeTruthy()
    expect(screen.getByText(/never falls back to a generic layout/i)).toBeTruthy()
  })

  it('preview reports parity INCOMPLETE when saved values are not placed', async () => {
    const api = vi.fn(async (path: string) => {
      if (path.endsWith('/legacy-editor')) return EDITOR
      if (path.endsWith('/legacy-preview')) return {available: true, html: '<h1>x</h1>', warnings: ['marker_not_found:section_1_field_1'],
        coverage: {saved_fields: 1, placed: 0, unresolved: [{key: 'section_1_field_1', reason: 'marker_not_found'}], parity: 'incomplete'}}
      return {}
    })
    renderEditor(api as never)
    await screen.findByDisplayValue('Saved heading')
    fireEvent.click(screen.getByText('Preview draft'))
    expect(await screen.findByText(/parity: INCOMPLETE/i)).toBeTruthy()
    expect(screen.getByText(/not placed by this template/i)).toBeTruthy()
  })
