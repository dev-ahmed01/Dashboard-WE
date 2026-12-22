import {useState} from 'react'
import {Check, Save} from 'lucide-react'
import '../styles/shared-review-groups.css'

type Usage={key:string;pages:number;published_pages:number}
type Props={
  values:Record<string,string>;usage:Usage[];busy:boolean;isAdmin:boolean;
  onChange:(key:string,value:string)=>void;onSave:(keys:string[])=>void;
  onAdd:(key:string)=>void;
}
const groups=[
  {id:'experience',title:'Experience',description:'Shared value cards, credibility figures and their captions.',prefix:'module_experience_'},
  {id:'reviews',title:'Reviews',description:'Shared visitor quotes, authors and review attributions.',prefix:'module_reviews_'}
] as const

function nameFor(key:string,prefix:string){
  return key.slice(prefix.length).replace(/^item(\d+)_/,(_,n)=>'Review '+n+' · ')
    .replace(/^value(\d+)_/,(_,n)=>'Value '+n+' · ')
    .replace(/^stat_/, 'Statistic · ').replace(/_/g,' ')
    .replace(/\b\w/g,letter=>letter.toUpperCase())
}

const reviewFieldOrder=['author','quote','role']
function reviewIndex(key:string):number|null {
  const match=/^module_reviews_item(\d+)_/.exec(key)
  return match?Number(match[1]):null
}
function orderReviewField(key:string):number {
  const tail=key.replace(/^module_reviews_item\d+_/,'')
  const index=reviewFieldOrder.indexOf(tail)
  return index>=0?index:reviewFieldOrder.length
}

export default function SharedComponentsPanel({values,usage,busy,isAdmin,onChange,onSave}:Props){
  const [selected,setSelected]=useState<(typeof groups)[number]['id']>('experience')
  const active=groups.find(g=>g.id===selected)||groups[0]
  const keys=Object.keys(values).filter(key=>key.startsWith(active.prefix)).sort()
  const usageMap=new Map(usage.map(item=>[item.key,item]))
  const isLong=(key:string,value:string)=>/(intro|copy|quote|message|description)/.test(key)||value.length>110
  const reviewGroups=new Map<number,string[]>()
  const commonReviewFields:string[]=[]
  if(active.id==='reviews'){
    for(const key of keys){
      const index=reviewIndex(key)
      if(index===null)commonReviewFields.push(key)
      else reviewGroups.set(index,[...(reviewGroups.get(index)||[]),key])
    }
  }

  const experienceStats=active.id==='experience'?keys.filter(key=>key.startsWith('module_experience_stat_')):[]
  const experienceValueGroups=new Map<number,string[]>()
  const experienceOther:string[]=[]
  if(active.id==='experience'){
    for(const key of keys){
      if(experienceStats.includes(key))continue
      const matched=/^module_experience_value(\d+)_/.exec(key)
      if(matched){
        const index=Number(matched[1])
        experienceValueGroups.set(index,[...(experienceValueGroups.get(index)||[]),key])
      }else experienceOther.push(key)
    }
  }

  function field(key:string,grouped=false){
    const value=values[key]||''
    const usageInfo=usageMap.get(key)
    const label=grouped?key.replace(/^module_(?:reviews_item|experience_value)\d+_/,'').replace(/_/g,' ').replace(/\b\w/g,c=>c.toUpperCase()):nameFor(key,active.prefix)
    return <label key={key} className={'we-shared-field'+(isLong(key,value)?' is-wide':'')}>
      <span>{label}</span>
      {isLong(key,value)
        ?<textarea rows={3} maxLength={3000} value={value} disabled={!isAdmin} onChange={e=>onChange(key,e.target.value)}/>
        :<input maxLength={3000} value={value} disabled={!isAdmin} onChange={e=>onChange(key,e.target.value)}/>}
      {usageInfo&&usageInfo.pages>0&&<small>Linked to {usageInfo.pages} CMS page(s)</small>}
    </label>
  }

  return <section className="we-shared-components" aria-label="Shared Components">
    <header className="we-shared-heading">
      <div><h1>Shared Components</h1></div>
      <span className="we-shared-live-label"><Check size={14}/> Site-wide</span>
    </header>
    <div className="we-shared-switch" role="tablist" aria-label="Shared component type">
      {groups.map(group=><button type="button" role="tab" key={group.id}
        className={selected===group.id?'active':''}
        aria-selected={selected===group.id} onClick={()=>setSelected(group.id)}>{group.title}</button>)}
    </div>
    <section className="we-shared-panel" role="tabpanel">
      <div className="we-shared-panel-head"><div><h2>{active.title}</h2><p>{active.description}</p></div>
        <span>{keys.length} fields</span></div>
      {active.id==='reviews'?<div className="we-shared-review-list">
        {!!commonReviewFields.length&&<section className="we-shared-review-card" aria-label="Reviews section settings">
          <h3>Reviews section</h3>
          <div className="we-shared-fields">{commonReviewFields.map(key=>field(key))}</div>
        </section>}
        {[...reviewGroups.entries()].sort(([a],[b])=>a-b).map(([index,groupKeys])=>
          <section className="we-shared-review-card" key={index} aria-label={'Review '+index}>
            <h3>Review {index}</h3>
            <div className="we-shared-fields">{groupKeys.sort((a,b)=>orderReviewField(a)-orderReviewField(b)||a.localeCompare(b)).map(key=>field(key,true))}</div>
          </section>)}
        {!keys.length&&<p className="we-shared-empty">No reviews yet.</p>}
      </div>:<div className="we-shared-review-list we-experience-groups">
        {!!experienceStats.length&&<section className="we-shared-review-card" aria-label="Experience statistics">
          <h3>Key figures</h3>
          <div className="we-shared-fields">{experienceStats.map(key=>field(key))}</div>
        </section>}
        {[...experienceValueGroups.entries()].sort(([a],[b])=>a-b).map(([index,groupKeys])=>
          <section className="we-shared-review-card" key={index} aria-label={'Experience value '+index}>
            <h3>Value {index}</h3>
            <div className="we-shared-fields">{groupKeys.sort((a,b)=>a.includes('_title')?-1:b.includes('_title')?1:a.localeCompare(b)).map(key=>field(key,true))}</div>
          </section>)}
        {!!experienceOther.length&&<section className="we-shared-review-card" aria-label="Other experience settings">
          <h3>Experience settings</h3>
          <div className="we-shared-fields">{experienceOther.map(key=>field(key))}</div>
        </section>}
        {!keys.length&&<p className="we-shared-empty">No experience fields yet.</p>}
      </div>}
      <div className="we-shared-bottom">
        <small>Changes update shared content without altering the approved design.</small>
        <button className="primary" disabled={!isAdmin||busy||keys.length===0}
          onClick={()=>onSave(keys)}><Save size={16}/> Save {active.title}</button>
      </div>
    </section>
  </section>
}
