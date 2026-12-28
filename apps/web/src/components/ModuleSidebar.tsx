import {ChevronRight, Grid3X3, Layers, LayoutTemplate, LogOut, Scale, Blocks, Inbox, MapPin, FolderTree, Boxes} from 'lucide-react'
import {MODULE_NAV} from '../modules'
import type {ModuleNav} from '../modules'
import BrandLogo from './BrandLogo'

type OtherNav='Shared Content'|'Leads'|'Categories'|'Modules'
type Props={active:string;isAdmin:boolean;onNavigate:(module:ModuleNav|OtherNav)=>void;onSignOut:()=>void}

export default function ModuleSidebar({active,onNavigate,onSignOut}:Props){
  const icons=[LayoutTemplate,Layers,Grid3X3,MapPin,Scale]
  return <aside className="sidebar category-sidebar">
    <BrandLogo />
    <nav className="navigation" aria-label="Modules">
      <p className="side-label">Module</p>
      {MODULE_NAV.map((module,index)=>{
        const ModuleIcon=icons[index]
        return <button key={module} className={'nav-item '+(active===module?'active':'')}
          type="button" onClick={()=>onNavigate(module)} aria-current={active===module?'page':undefined}>
          <ModuleIcon size={18}/><span>{module}</span><ChevronRight className="right-chevron" size={15}/>
        </button>
      })}
      <button className={'nav-item we-shared-nav'+(active==='Shared Content'?' active':'')}
        type="button" onClick={()=>onNavigate('Shared Content')}
        aria-current={active==='Shared Content'?'page':undefined}>
        <Blocks size={18}/><span>Shared Components</span><ChevronRight className="right-chevron" size={15}/>
      </button>
    </nav>
    <nav className="navigation we-admin-nav" aria-label="Site tools">
      <p className="side-label">Site</p>
      <button className={'nav-item'+(active==='Leads'?' active':'')}
        type="button" onClick={()=>onNavigate('Leads')} aria-current={active==='Leads'?'page':undefined}>
        <Inbox size={18}/><span>Leads</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      <button className={'nav-item'+(active==='Modules'?' active':'')}
        type="button" onClick={()=>onNavigate('Modules')} aria-current={active==='Modules'?'page':undefined}>
        <Boxes size={18}/><span>Modules</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      <button className={'nav-item'+(active==='Categories'?' active':'')}
        type="button" onClick={()=>onNavigate('Categories')} aria-current={active==='Categories'?'page':undefined}>
        <FolderTree size={18}/><span>Categories</span><ChevronRight className="right-chevron" size={15}/>
      </button>
    </nav>
    <button className="logout" type="button" onClick={onSignOut}><LogOut size={17}/> Sign out</button>
  </aside>
}
