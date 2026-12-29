import {describe, it, expect, vi} from 'vitest'
import {render, screen, fireEvent, waitFor, within} from '@testing-library/react'
import ModulesPanel from './ModulesPanel'

const MODULE = {name: 'city', label: 'City', singleton: false, table: 'city_pages', field_count: 1,
  page_count: 3, admin_form: [{name: 'hero_heading', label: 'Hero heading', type: 'text'}]}

// Active list (backend already excludes archived legacy pages).
const ACTIVE = [
  {id: 2, module: 'city', title: 'Legacy Office', slug: 'legacy-office', values: {}, status: 'published', legacy_locked: true, legacy_archived: false, legacy_page_id: 42},
  {id: 3, module: 'city', title: 'Fresh Page', slug: 'fresh', values: {}, status: 'draft', legacy_locked: false, legacy_archived: false, legacy_page_id: null},
  {id: 4, module: 'city', title: 'JSON Page', slug: 'json-page', values: {}, status: 'draft', legacy_locked: false, legacy_archived: false, legacy_page_id: null},
]
// Archived list: module page 1 -> legacy page 81 (soft-deleted), the production case.
const ARCHIVED = [
  {id: 1, module: 'city', title: '2 Person Office', slug: 'managed-office/2-person-office', values: {}, status: 'archived', legacy_locked: true, legacy_archived: true, legacy_page_id: 81},
]

const DETAIL: Record<number, unknown> = {
  1: {page: {id: 1, module: 'city', title: '2 Person Office', slug: 'managed-office/2-person-office', status: 'archived',
      legacy_locked: true, legacy_archived: true, legacy_page_id: 81, seo: {description: 'old'}, template_snapshot: {name: 'Property'},
      values: {hero_heading: 'Two person office'}},
    fields: MODULE.admin_form, columns: [], publication: {is_published: true, version: 2, public_path: 'managed-office/2-person-office/index.html', published_at: '2026-10-01T00:00:00Z', bytes: 5, html: '<h1>x</h1>'}},
  2: {page: {id: 2, module: 'city', title: 'Legacy Office', slug: 'legacy-office', status: 'published',
      legacy_locked: true, legacy_archived: false, legacy_page_id: 42, seo: {description: 'seo'}, template_snapshot: {name: 'Solution'},
      values: {hero_heading: 'Old heading', old_only_field: 'kept value', config: {a: 1, b: [2, 3]}}},
    fields: MODULE.admin_form, columns: [], publication: {is_published: true, version: 3, public_path: 'city/legacy-office/index.html', published_at: '2026-12-01T00:00:00Z', bytes: 10, html: '<h1>x</h1>'}},
  3: {page: {id: 3, module: 'city', title: 'Fresh Page', slug: 'fresh', status: 'draft',
      legacy_locked: false, legacy_archived: false, legacy_page_id: null, seo: null, template_snapshot: null, values: {hero_heading: 'Hi'}},
    fields: MODULE.admin_form, columns: [], publication: {is_published: false, version: 0, public_path: null, published_at: null, bytes: 0, html: null}},
  4: {page: {id: 4, module: 'city', title: 'JSON Page', slug: 'json-page', status: 'draft',
      legacy_locked: false, legacy_archived: false, legacy_page_id: null, seo: null, template_snapshot: null,
      values: {hero_heading: 'Hi', meta: {a: 1, b: [2, 3]}}},
    fields: MODULE.admin_form, columns: [], publication: {is_published: false, version: 0, public_path: null, published_at: null, bytes: 0, html: null}},
}

function makeApi() {
  return vi.fn(async (path: string) => {
    if (path === '/api/modules/city') return MODULE
    if (path === '/api/modules/city/pages') return ACTIVE
    if (path === '/api/modules/city/pages/archived') return ARCHIVED
    const m = path.match(/\/api\/modules\/city\/pages\/(\d+)$/)
    if (m) return DETAIL[Number(m[1])]
    return {}
  })
}

function renderPanel() {
  const api = makeApi()
  render(<ModulesPanel busy={false} isAdmin={true} moduleName="city" api={api as never}
    action={async (fn) => { await fn() }} json={JSON.stringify} notify={() => {}} />)
  return api
}

describe('ModulesPanel archived + legacy compatibility', () => {
  it('lists only active pages and offers an archived view', async () => {
    renderPanel()
    expect(await screen.findByText('Legacy Office')).toBeTruthy()
    expect(screen.getByText('Fresh Page')).toBeTruthy()
    expect(screen.queryByText('2 Person Office')).toBeNull()      // archived excluded from active list
    expect(screen.getByText('Archived (1)')).toBeTruthy()
  })

  it('archived legacy page (2 Person Office) is shown as not-live and cannot be republished', async () => {
    renderPanel()
    fireEvent.click(await screen.findByText('Archived (1)'))
    const row = (await screen.findByText(/2 Person Office/)).closest('.list-row') as HTMLElement
    fireEvent.click(within(row).getByText('View'))
    expect(await screen.findByText(/Archived legacy page/i)).toBeTruthy()
    expect(screen.getAllByText(/not live/i).length).toBeGreaterThan(0)
    expect(screen.queryByText('Publish')).toBeNull()
    expect(screen.queryByText('Republish')).toBeNull()
    expect(screen.queryByText('Save')).toBeNull()
    expect(screen.queryByText('Delete')).toBeNull()
  })

  it('active legacy page stays protected; nested JSON values render readably (not [object Object])', async () => {
    renderPanel()
    fireEvent.click(await screen.findByText('View'))           // Legacy Office (locked)
    expect(await screen.findByText(/Protected legacy page/i)).toBeTruthy()
    expect(screen.getByText('old_only_field')).toBeTruthy()
    const configField = screen.getByText('config')
    const area = configField.parentElement!.querySelector('textarea') as HTMLTextAreaElement
    expect(area.value).toContain('"a": 1')                      // pretty JSON, not [object Object]
    expect(area.value).not.toContain('[object Object]')
  })

  it('switching from a locked page to Add page works and yields an editable form', async () => {
    renderPanel()
    fireEvent.click(await screen.findByText('View'))           // open locked page first
    await screen.findByText(/Protected legacy page/i)
    fireEvent.click(screen.getByText('Back to City'))
    fireEvent.click(await screen.findByText('Add page'))
    expect(await screen.findByText('Create page')).toBeTruthy()
    expect(screen.queryByText(/Protected legacy page/i)).toBeNull()
    // the add form's inputs are editable (none locked/read-only)
    const inputs = Array.from(document.querySelectorAll('input, textarea')) as (HTMLInputElement | HTMLTextAreaElement)[]
    expect(inputs.length).toBeGreaterThan(0)
    expect(inputs.every(el => !el.readOnly)).toBe(true)
  })

  it('saving a non-legacy page preserves nested JSON objects (never stringified)', async () => {
    const api = renderPanel()
    const row = (await screen.findByText('JSON Page')).closest('.list-row') as HTMLElement
    fireEvent.click(within(row).getByText('Open'))
    await screen.findByText('Save')
    fireEvent.click(screen.getByText('Save'))
    await waitFor(() => {
      const patch = api.mock.calls.find((c: unknown[]) => typeof c[0] === 'string'
        && /\/pages\/4$/.test(c[0] as string) && (c[1] as RequestInit)?.method === 'PATCH')
      expect(patch).toBeTruthy()
      const body = JSON.parse((patch![1] as RequestInit).body as string)
      expect(body.values.meta).toEqual({a: 1, b: [2, 3]})
      expect(typeof body.values.meta).toBe('object')
    })
  })

  it('new page is editable and publishable', async () => {
    renderPanel()
    const row = (await screen.findByText('Fresh Page')).closest('.list-row') as HTMLElement
    fireEvent.click(within(row).getByText('Open'))
    await waitFor(() => expect(screen.getByText('Save')).toBeTruthy())
    expect(screen.getByText('Publish')).toBeTruthy()
    expect((screen.getByDisplayValue('Fresh Page') as HTMLInputElement).readOnly).toBe(false)
  })
})
