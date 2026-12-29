import {describe, it, expect, vi} from 'vitest'
import {render, screen, fireEvent, waitFor, within} from '@testing-library/react'
import ModulesPanel from './ModulesPanel'

const MODULE = {name: 'city', label: 'City', singleton: false, table: 'city_pages', field_count: 1,
  page_count: 2, admin_form: [{name: 'hero_heading', label: 'Hero heading', type: 'text'}]}

const LIST = [
  {id: 1, module: 'city', title: 'Legacy Office', slug: 'legacy-office', values: {}, status: 'published', legacy_locked: true, legacy_page_id: 42},
  {id: 2, module: 'city', title: 'Fresh Page', slug: 'fresh', values: {}, status: 'draft', legacy_locked: false, legacy_page_id: null},
]

const DETAIL: Record<number, unknown> = {
  1: {
    page: {id: 1, module: 'city', title: 'Legacy Office', slug: 'legacy-office', status: 'published',
      legacy_locked: true, legacy_page_id: 42, seo: {description: 'legacy seo'},
      template_snapshot: {name: 'Solution'}, values: {hero_heading: 'Old heading', old_only_field: 'kept value'}},
    fields: MODULE.admin_form, columns: [{name: 'hero_heading', type: 'text'}],
    publication: {is_published: true, version: 3, public_path: 'city/legacy-office/index.html', published_at: '2026-12-01T00:00:00Z', bytes: 10, html: '<h1>x</h1>'},
  },
  2: {
    page: {id: 2, module: 'city', title: 'Fresh Page', slug: 'fresh', status: 'draft',
      legacy_locked: false, legacy_page_id: null, seo: null, template_snapshot: null, values: {hero_heading: 'Hi'}},
    fields: MODULE.admin_form, columns: [{name: 'hero_heading', type: 'text'}],
    publication: {is_published: false, version: 0, public_path: null, published_at: null, bytes: 0, html: null},
  },
}

function makeApi() {
  return vi.fn(async (path: string) => {
    if (path === '/api/modules/city') return MODULE
    if (path === '/api/modules/city/pages') return LIST
    const m = path.match(/\/api\/modules\/city\/pages\/(\d+)$/)
    if (m) return DETAIL[Number(m[1])]
    return {}
  })
}

function renderPanel(api: ReturnType<typeof makeApi>) {
  return render(<ModulesPanel busy={false} isAdmin={true} moduleName="city" api={api as never}
    action={async (fn) => { await fn() }} json={JSON.stringify} notify={() => {}} />)
}

describe('ModulesPanel legacy compatibility', () => {
  it('shows a legacy lock badge in the list', async () => {
    renderPanel(makeApi())
    expect(await screen.findByText('Legacy Office')).toBeTruthy()
    expect(screen.getByText('legacy')).toBeTruthy()  // badge on the locked row
  })

  it('locked legacy page is read-only: notice shown, no Save/Delete/Publish, values preserved', async () => {
    renderPanel(makeApi())
    fireEvent.click(await screen.findByText('View'))  // locked rows show "View"
    expect(await screen.findByText(/Protected legacy page/i)).toBeTruthy()
    // mutating actions are hidden
    expect(screen.queryByText('Save')).toBeNull()
    expect(screen.queryByText('Delete')).toBeNull()
    expect(screen.queryByText('Publish')).toBeNull()
    expect(screen.queryByText('Republish')).toBeNull()
    // title + manifest field are read-only
    const title = screen.getByDisplayValue('Legacy Office') as HTMLInputElement
    expect(title.readOnly).toBe(true)
    expect((screen.getByDisplayValue('Old heading') as HTMLInputElement).readOnly).toBe(true)
    // a stored value absent from the manifest is kept and shown, not discarded
    expect(screen.getByText('old_only_field')).toBeTruthy()
    expect(screen.getByDisplayValue('kept value')).toBeTruthy()
    // SEO + template + legacy id remain visible; publication preview still offered
    expect(screen.getByText('SEO METADATA')).toBeTruthy()
    expect(screen.getByText('TEMPLATE SNAPSHOT')).toBeTruthy()
    expect(screen.getByText('LEGACY PAGE ID')).toBeTruthy()
    expect(screen.getByText('Preview static')).toBeTruthy()
  })

  it('new (non-legacy) page stays fully editable and publishable', async () => {
    renderPanel(makeApi())
    const freshRow = (await screen.findByText('Fresh Page')).closest('.list-row') as HTMLElement
    fireEvent.click(within(freshRow).getByText('Open'))
    await waitFor(() => expect(screen.getByText('Save')).toBeTruthy())
    expect(screen.getByText('Publish')).toBeTruthy()
    expect(screen.getByText('Delete')).toBeTruthy()
    expect(screen.queryByText(/Protected legacy page/i)).toBeNull()
    expect((screen.getByDisplayValue('Fresh Page') as HTMLInputElement).readOnly).toBe(false)
  })
})
