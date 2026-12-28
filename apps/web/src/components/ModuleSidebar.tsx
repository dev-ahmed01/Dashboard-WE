import {useEffect, useState} from 'react'
import {Blocks, ChevronRight, FileText, Grid3X3, Home, Inbox, Layers, LayoutTemplate, LogOut, MapPin, Scale, ShieldAlert} from 'lucide-react'
import type {LucideIcon} from 'lucide-react'
import BrandLogo from './BrandLogo'

type SiteNav = 'Shared Content' | 'Leads'
type ModuleItem = {name: string; label: string}
type Props = {
  active: string
  isAdmin: boolean
  onNavigate: (name: SiteNav) => void
  onOpenModule: (name: string) => void
  onSignOut: () => void
  api: <T>(path: string, options?: RequestInit) => Promise<T>
}

const moduleIcons: Record<string, LucideIcon> = {
  home: Home,
  category: LayoutTemplate,
  solution: Layers,
  properties: Grid3X3,
  city: MapPin,
  country: MapPin,
  legal: Scale,
  enquiries: Inbox,
  error: ShieldAlert,
  property_archive: Grid3X3,
  solution_archive: Layers
}
const moduleOrder = ['home','category','solution','properties','city','country','property_archive','solution_archive','legal','enquiries','error']

export default function ModuleSidebar({active, onNavigate, onOpenModule, onSignOut, api}: Props) {
  const [modules, setModules] = useState<ModuleItem[]>([])
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'failed'>('loading')

  useEffect(() => {
    let mounted = true
    api<ModuleItem[]>('/api/modules')
      .then(rows => {
        if (!mounted) return
        const seen = new Set<string>()
        const items = rows.filter(item => {
          if (!item.name || seen.has(item.name)) return false
          seen.add(item.name)
          return true
        })
        items.sort((a, b) => {
          const ai = moduleOrder.indexOf(a.name), bi = moduleOrder.indexOf(b.name)
          return (ai < 0 ? 99 : ai) - (bi < 0 ? 99 : bi) || a.label.localeCompare(b.label)
        })
        setModules(items)
        setLoadState('ready')
      })
      .catch(() => { if (mounted) setLoadState('failed') })
    return () => { mounted = false }
  }, [api])

  return <aside className="sidebar category-sidebar">
    <BrandLogo />
    <nav className="navigation" aria-label="Workspace modules">
      <p className="side-label">Modules</p>
      {modules.map(module => {
        const ModuleIcon = moduleIcons[module.name] || FileText
        const selected = active === 'module:' + module.name
        return <button key={module.name} className={'nav-item' + (selected ? ' active' : '')}
          type="button" onClick={() => onOpenModule(module.name)} aria-current={selected ? 'page' : undefined}>
          <ModuleIcon size={18}/><span>{module.label}</span><ChevronRight className="right-chevron" size={15}/>
        </button>
      })}
      {loadState === 'loading' && <p className="we-sidebar-message">Loading modules…</p>}
      {loadState === 'failed' && <p className="we-sidebar-message">Modules unavailable. Refresh to retry.</p>}
      {loadState === 'ready' && !modules.length && <p className="we-sidebar-message">No modules available.</p>}
    </nav>
    <nav className="navigation we-admin-nav" aria-label="Site tools">
      <p className="side-label">Site</p>
      <button className={'nav-item' + (active === 'Leads' ? ' active' : '')}
        type="button" onClick={() => onNavigate('Leads')} aria-current={active === 'Leads' ? 'page' : undefined}>
        <Inbox size={18}/><span>Leads</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      <button className={'nav-item' + (active === 'Shared Content' ? ' active' : '')}
        type="button" onClick={() => onNavigate('Shared Content')} aria-current={active === 'Shared Content' ? 'page' : undefined}>
        <Blocks size={18}/><span>Shared Components</span><ChevronRight className="right-chevron" size={15}/>
      </button>
    </nav>
    <button className="logout" type="button" onClick={onSignOut}><LogOut size={17}/> Sign out</button>
  </aside>
}
