import {useState} from 'react'
import {Check, Save, Plus} from 'lucide-react'

type Usage={key:string;pages:number;published_pages:number}
type Props={
  values:Record<string,string>;usage:Usage[];busy:boolean;isAdmin:boolean;
  onChange:(key:string,value:string)=>void;onSave:(keys:string[])=>void;
  onAdd:(key:string)=>void;
}
const groups=[
  {id:'form',title:'Form',description:'Shared enquiry headings, field labels and call-to-action text.',prefix:'module_form_'},
  {id:'experience',title:'Experience',description:'Shared value cards, credibility figures and their captions.',prefix:'module_experience_'},
  {id:'reviews',title:'Reviews',description:'Shared visitor quotes, authors and review attributions.',prefix:'module_reviews_'},
  {id:'other',title:'Other shared fields',description:'Custom shared values used by individual page templates.',prefix:''}
] as const

function nameFor(key:string,prefix:string){
  return key.slice(prefix.length).replace(/^item(\d+)_/,(_,n)=>'Review '+n+' · ')
    .replace(/^value(\d+)_/,(_,n)=>'Value '+n+' · ')
    .replace(/^stat_/, 'Statistic · ').replace(/_/g,' ')
    .replace(/\b\w/g,letter=>letter.toUpperCase())
}
export default function SharedComponentsPanel({values,usage,busy,isAdmin,onChange,onSave,onAdd}:Props){
  const [selected,setSelected]=useState<(typeof groups)[number]['id']>('form')
  const [newField,setNewField]=useState('')
  const active=groups.find(g=>g.id===selected)||groups[0]
  const keys=Object.keys(values).filter(key=>active.id==='other'?!key.startsWith('module_'):key.startsWith(active.prefix)).sort()
  const [saved,setSaved]=useState('')
  const usageMap=new Map(usage.map(item=>[item.key,item]))
  const isLong=(key:string,value:string)=>/(intro|copy|quote|message|description)/.test(key)||value.length>110
  return <section className="we-shared-components" aria-label="Shared Components">
    <header className="we-shared-heading">
      <div><span className="small-label">GLOBAL COMPONENTS</span><h1>Shared Components</h1>
        <p>Manage common content once. Supported changes appear across the live website on the next page load, without republishing each page.</p></div>
      <span className="we-shared-live-label"><Check size={14}/> Site-wide</span>
    </header>
    <div className="we-shared-switch" role="tablist" aria-label="Shared component type">
      {groups.map(group=><button type="button" role="tab" key={group.id}
        className={selected===group.id?'active':''}
        aria-selected={selected===group.id} onClick={()=>{setSelected(group.id);setSaved('')}}>{group.title}</button>)}
    </div>
    <section className="we-shared-panel" role="tabpanel">
      <div className="we-shared-panel-head"><div><h2>{active.title}</h2><p>{active.description}</p></div>
        <span>{keys.length} fields</span></div>
      <div className="we-shared-fields">
        {keys.map(key=>{
          const value=values[key]||''
          const usageInfo=usageMap.get(key)
          return <label key={key} className={'we-shared-field'+(isLong(key,value)?' is-wide':'')}>
            <span>{nameFor(key,active.prefix)}</span>
            {isLong(key,value)
              ?<textarea rows={3} maxLength={3000} value={value} disabled={!isAdmin} onChange={e=>{onChange(key,e.target.value);setSaved('')}}/>
              :<input maxLength={3000} value={value} disabled={!isAdmin} onChange={e=>{onChange(key,e.target.value);setSaved('')}}/>}
            {usageInfo&&usageInfo.pages>0&&<small>Linked to {usageInfo.pages} CMS page(s)</small>}
          </label>
        })}
        {!keys.length&&<p className="we-shared-empty">No fields in this group yet.</p>}
      </div>
      {active.id==='other'&&isAdmin&&<div className="we-shared-new"><label>New shared field
        <input value={newField} placeholder="e.g. contact_phone" onChange={e=>setNewField(e.target.value)}/></label>
        <button type="button" className="outline compact" onClick={()=>{const key=newField.trim();if(!key)return;onAdd(key);setNewField('')}}><Plus size={15}/> Add field</button></div>}
      <div className="we-shared-bottom">
        <small>Text updates only. Styling, form validation and page-specific content remain unchanged. All components retain the website's existing design.</small>
        <button className="primary" disabled={!isAdmin||busy||keys.length===0}
          onClick={()=>{setSaved('');onSave(keys)}}><Save size={16}/> Save {active.title}</button>
      </div>
      {saved&&<p role="status">{saved}</p>}
    </section>
  </section>
}
