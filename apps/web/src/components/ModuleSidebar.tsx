import {Archive, ChevronRight, Grid3X3, Layers, LayoutTemplate, LogOut, Scale, Blocks,
  Library, Search, Image, Users, Inbox, Radio} from 'lucide-react'
import {MODULE_NAV} from '../modules'
import type {ModuleNav} from '../modules'
import BrandLogo from './BrandLogo'

type OtherNav='Shared Content'|'Archived'|'Templates'|'SEO'|'Media Library'|'Team Access'|'Leads'|'Publishing'
type Props={active:string;isAdmin:boolean;onNavigate:(module:ModuleNav|OtherNav)=>void;onSignOut:()=>void}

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
    <nav className="navigation we-admin-nav" aria-label="Site tools">
      <button className={'nav-item'+(active==='Leads'?' active':'')}
        type="button" onClick={()=>onNavigate('Leads')} aria-current={active==='Leads'?'page':undefined}>
        <Inbox size={18}/><span>Leads</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      <button className={'nav-item'+(active==='Publishing'?' active':'')}
        type="button" onClick={()=>onNavigate('Publishing')} aria-current={active==='Publishing'?'page':undefined}>
        <Radio size={18}/><span>Publishing</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      <button className={'nav-item'+(active==='Templates'?' active':'')}
        type="button" onClick={()=>onNavigate('Templates')} aria-current={active==='Templates'?'page':undefined}>
        <Library size={18}/><span>Template Library</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      <button className={'nav-item'+(active==='SEO'?' active':'')}
        type="button" onClick={()=>onNavigate('SEO')} aria-current={active==='SEO'?'page':undefined}>
        <Search size={18}/><span>SEO &amp; Redirects</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      <button className={'nav-item'+(active==='Media Library'?' active':'')}
        type="button" onClick={()=>onNavigate('Media Library')} aria-current={active==='Media Library'?'page':undefined}>
        <Image size={18}/><span>Media Library</span><ChevronRight className="right-chevron" size={15}/>
      </button>
      {isAdmin&&<button className={'nav-item'+(active==='Team Access'?' active':'')}
        type="button" onClick={()=>onNavigate('Team Access')} aria-current={active==='Team Access'?'page':undefined}>
        <Users size={18}/><span>Team Access</span><ChevronRight className="right-chevron" size={15}/>
      </button>}
    </nav>
    <button className="logout" type="button" onClick={onSignOut}><LogOut size={17}/> Sign out</button>
  </aside>
}
