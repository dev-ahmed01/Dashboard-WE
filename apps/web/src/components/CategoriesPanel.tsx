import {useEffect, useState} from 'react'
import {FolderTree, Plus, Trash2, X} from 'lucide-react'

type Category={id:number;name:string;slug:string;description:string;position:number;status:string;page_count:number;updated_at:string}
type PageRow={id:number;title:string;slug:string;status:string;category_id:number|null}
type Props={
  busy:boolean
  isAdmin:boolean
  action:(fn:()=>Promise<void>)=>Promise<void>
  api:<T>(path:string,options?:RequestInit)=>Promise<T>
  json:(o:unknown)=>string
  notify:(msg:string)=>void
}

export default function CategoriesPanel({busy,isAdmin,action,api,json,notify}:Props){
  const [cats,setCats]=useState<Category[]>([])
  const [selected,setSelected]=useState<string>('')
  const [pages,setPages]=useState<PageRow[]>([])
  const [allPages,setAllPages]=useState<PageRow[]>([])
  const [newName,setNewName]=useState('')
  const [assignId,setAssignId]=useState('')
  const [loading,setLoading]=useState(false)

  function loadCats(){
    return api<Category[]>('/api/categories').then(list=>{
      setCats(list)
      setSelected(prev=>list.some(c=>c.slug===prev)?prev:(list[0]?.slug||''))
    }).catch(()=>{})
  }
  useEffect(()=>{loadCats()},[]) // eslint-disable-line react-hooks/exhaustive-deps

  function loadPages(slug:string){
    if(!slug){setPages([]);return}
    setLoading(true)
    api<{category:Category;pages:PageRow[]}>(`/api/categories/${slug}/pages`)
      .then(d=>setPages(d.pages)).catch(()=>{}).finally(()=>setLoading(false))
  }
  useEffect(()=>{loadPages(selected)},[selected]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(()=>{api<PageRow[]>('/api/pages').then(setAllPages).catch(()=>{})},[pages])

  const current=cats.find(c=>c.slug===selected)||null
  const assignable=allPages.filter(p=>p.category_id!==(current?current.id:-1))

  function createCat(){
    const name=newName.trim()
    if(!name)return
    action(async()=>{
      const c=await api<Category>('/api/categories',{method:'POST',body:json({name})})
      setNewName('');notify('Category created')
      await loadCats();setSelected(c.slug)
    })
  }
  function deleteCat(c:Category){
    if(!window.confirm(`Delete category "${c.name}"? Its ${c.page_count} page(s) become uncategorised — the pages themselves are not deleted.`))return
    action(async()=>{await api(`/api/categories/${c.slug}`,{method:'DELETE'});notify('Category deleted');await loadCats()})
  }
  function assignPage(){
    if(!assignId||!current)return
    const slug=current.slug
    action(async()=>{await api(`/api/categories/${slug}/pages/${assignId}`,{method:'POST'});setAssignId('');notify('Page added');loadPages(slug);await loadCats()})
  }
  function removePage(p:PageRow){
    if(!current)return
    const slug=current.slug
    action(async()=>{await api(`/api/categories/${slug}/pages/${p.id}`,{method:'DELETE'});notify('Page removed');loadPages(slug);await loadCats()})
  }

  return <>
    <div className="page-top"><div>
      <div className="small-label">CONTENT</div><h1>Page Categories</h1>
      <p>Group pages under a category, then pick a category from the menu to see its pages as rows.</p>
    </div></div>
    <div className="we-cats-layout" style={{display:'grid',gridTemplateColumns:'280px 1fr',gap:'24px',alignItems:'start'}}>
      <aside className="we-cats-menu">
        <nav className="navigation" aria-label="Categories">
          {cats.map(c=><button key={c.slug} type="button"
            className={'nav-item'+(c.slug===selected?' active':'')}
            onClick={()=>setSelected(c.slug)} aria-current={c.slug===selected?'page':undefined}>
            <FolderTree size={16}/><span>{c.name}</span>
            <span className="we-cats-count" style={{marginLeft:'auto',opacity:.7,fontSize:'12px'}}>{c.page_count}</span>
          </button>)}
          {!cats.length&&<div className="empty">No categories yet.</div>}
        </nav>
        {isAdmin&&<div className="we-cats-new" style={{marginTop:'12px',display:'flex',gap:'8px'}}>
          <input value={newName} onChange={e=>setNewName(e.target.value)} placeholder="New category name"
            onKeyDown={e=>{if(e.key==='Enter')createCat()}} style={{flex:1,minWidth:0}}/>
          <button type="button" className="row-action" disabled={busy||!newName.trim()} onClick={createCat}><Plus size={15}/> Add</button>
        </div>}
      </aside>
      <section className="we-cats-pages">
        {current?<>
          <div className="we-cats-pages-head" style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:'12px',gap:'12px'}}>
            <div><h2 style={{margin:0}}>{current.name}</h2><small>{current.page_count} page(s) · /{current.slug}/</small></div>
            {isAdmin&&<button type="button" className="quiet-action danger" onClick={()=>deleteCat(current)}><Trash2 size={15}/> Delete category</button>}
          </div>
          {isAdmin&&<div className="we-cats-assign" style={{display:'flex',gap:'8px',marginBottom:'12px'}}>
            <select value={assignId} onChange={e=>setAssignId(e.target.value)} style={{flex:1,minWidth:0}}>
              <option value="">Add an existing page to this category…</option>
              {assignable.map(p=><option key={p.id} value={p.id}>{p.title} (/{p.slug}/)</option>)}
            </select>
            <button type="button" className="row-action" disabled={busy||!assignId} onClick={assignPage}><Plus size={15}/> Add page</button>
          </div>}
          <div className="list-table">
            <div className="list-header"><span>No.</span><span>Page name</span><span>URL</span><span>Status</span><span>Action</span></div>
            {pages.map((p,i)=><div className="list-row" key={p.id}>
              <span className="number">{String(i+1).padStart(2,'0')}</span>
              <strong>{p.title}</strong><span>/{p.slug}/</span>
              <span className={`status ${p.status}`}>{p.status}</span>
              <div className="row-actions">{isAdmin&&<button type="button" className="quiet-action" onClick={()=>removePage(p)}><X size={14}/> Remove</button>}</div>
            </div>)}
            {!pages.length&&!loading&&<div className="empty">No pages in this category yet.</div>}
          </div>
        </>:<div className="empty">{cats.length?'Select a category from the menu.':'Create a category to get started.'}</div>}
      </section>
    </div>
  </>
}
