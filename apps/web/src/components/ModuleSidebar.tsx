import {useEffect, useState} from 'react'
import {ChevronRight, LogOut, Inbox, Boxes, FileText, RefreshCw} from 'lucide-react'
import BrandLogo from './BrandLogo'

type ModuleLite = {name: string; label: string; singleton: boolean; page_count: number}
type Props = {
  activeModule: string
  activeNav: string
  isAdmin: boolean
  api: <T>(path: string, options?: RequestInit) => Promise<T>
  onPickModule: (name: string) => void
  onNavigate: (nav: 'Leads') => void
  onSignOut: () => void
  reloadKey?: number
}

// The admin's structure comes entirely from WE main (modules.manifest.json).
// Modules are grouped by the SINGLETON flag defined in WE's function files:
//   - multiply  -> "Modules"  (category, solution, property, city, country, legal)
//   - singleton -> "Other"    (home, enquiries, error, archives) -- one page each
export default function ModuleSidebar({activeModule, activeNav, isAdmin, api, onPickModule, onNavigate, onSignOut, reloadKey}: Props) {
  const [mods, setMods] = useState<ModuleLite[]>([])

  useEffect(() => {
    api<ModuleLite[]>('/api/modules').then(setMods).catch(() => setMods([]))
  }, [reloadKey]) // eslint-disable-line react-hooks/exhaustive-deps

  const multiply = mods.filter(m => !m.singleton)
  const singles = mods.filter(m => m.singleton)

  const item = (m: ModuleLite) =>
    <button key={m.name} type="button"
      className={'nav-item' + (activeNav === 'Modules' && activeModule === m.name ? ' active' : '')}
      onClick={() => onPickModule(m.name)}
      aria-current={activeNav === 'Modules' && activeModule === m.name ? 'page' : undefined}>
      <FileText size={17}/><span>{m.label}</span>
      {!m.singleton && <span style={{marginLeft: 'auto', opacity: .6, fontSize: '11px'}}>{m.page_count}</span>}
      <ChevronRight className="right-chevron" size={15}/>
    </button>

  return <aside className="sidebar category-sidebar">
    <BrandLogo />
    <nav className="navigation" aria-label="Modules">
      <p className="side-label"><Boxes size={11} style={{verticalAlign: '-1px', marginRight: 6}}/>Modules</p>
      {multiply.map(item)}
      {!multiply.length && <div className="empty" style={{padding: '12px', fontSize: '12px'}}>Loading from WE…</div>}
    </nav>
    <nav className="navigation" aria-label="Other pages">
      <p className="side-label">Other</p>
      {singles.map(item)}
    </nav>
    <nav className="navigation we-admin-nav" aria-label="Site tools">
      <p className="side-label">Leads</p>
      <button className={'nav-item' + (activeNav === 'Leads' ? ' active' : '')}
        type="button" onClick={() => onNavigate('Leads')} aria-current={activeNav === 'Leads' ? 'page' : undefined}>
        <Inbox size={17}/><span>Leads</span><ChevronRight className="right-chevron" size={15}/>
      </button>
    </nav>
    {isAdmin && <small style={{padding: '10px 13px', color: '#777', fontSize: '10px', display: 'flex', gap: 6, alignItems: 'center'}}>
      <RefreshCw size={11}/> Definitions live from WE main
    </small>}
    <button className="logout" type="button" onClick={onSignOut}><LogOut size={17}/> Sign out</button>
  </aside>
}
