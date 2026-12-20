import {Archive, ChevronRight, Grid3X3, Layers, LayoutTemplate, LogOut, Scale, Blocks} from 'lucide-react'
import {MODULE_NAV} from '../modules'
import type {ModuleNav} from '../modules'
import BrandLogo from './BrandLogo'

type Props={active:string;isAdmin:boolean;onNavigate:(module:ModuleNav|'Shared Content'|'Archived')=>void;onSignOut:()=>void}

export default function ModuleSidebar({active,isAdmin,onNavigate,onSignOut}:Props){
  const icons=[LayoutTemplate,Layers,Grid3X3,Scale]
  return <aside className="sidebar category-sidebar">
    <BrandLogo />
    <nav className="navigation" aria-label="Page modules">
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
      {isAdmin&&<button className={'nav-item we-archived-nav'+(active==='Archived'?' active':'')}
        type="button" onClick={()=>onNavigate('Archived')}
        aria-current={active==='Archived'?'page':undefined}>
        <Archive size={18}/><span>Archived</span><ChevronRight className="right-chevron" size={15}/>
      </button>}
    </nav>
    <button className="logout" type="button" onClick={onSignOut}><LogOut size={17}/> Sign out</button>
  </aside>
}
