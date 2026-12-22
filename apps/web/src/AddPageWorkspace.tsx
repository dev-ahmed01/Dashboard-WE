import {ArrowUpRight, Check, ChevronRight, FileText, LayoutTemplate, Plus} from 'lucide-react'

type ApprovedTemplate={
  id:number
  name:string
  category:string
  sections:{id:string;name:string}[]
}
type Props={
  name:string
  slug:string
  group:string
  selectedId:number|null
  templates:ApprovedTemplate[]
  selected:ApprovedTemplate|null
  previewHtml:string
  busy:boolean
  isAdmin:boolean
  onNameChange:(value:string)=>void
  onSlugChange:(value:string)=>void
  onGroupChange:(value:string)=>void
  onSelect:(id:number|null)=>void
  onSubmit:()=>void
  onCancel:()=>void
  onUpload:()=>void
}

function displayTemplateName(template: ApprovedTemplate) {
  if (template.category==='Solution' && template.name==='Solution Page')
    return 'One Person Office — Approved 2026'
  if (template.category==='Solution Category' && template.name==='Category Page')
    return 'Managed Offices — Approved 2026'
  return template.name
}

function isWorkspaceTemplate(template: ApprovedTemplate | null) {
  return template?.category==='Solution' || template?.category==='Solution Category' || template?.category==='Property'
}

export default function AddPageWorkspace({
  name,slug,group,selectedId,templates,selected,previewHtml,busy,isAdmin,
  onNameChange,onSlugChange,onGroupChange,onSelect,onSubmit,onCancel,onUpload
}:Props){
  return <div className="category-create-screen we-add-workspace" role="tabpanel" aria-label="Create a new page">
    <section className="category-form-card we-add-form">
      <header className="we-add-heading">
        <span className="small-label">01 / NEW PAGE</span>
        <h2>Add Page</h2>
        <p>Create a draft from the approved master design, then publish it to its own website URL.</p>
      </header>

      <div className="we-add-field">
        <label htmlFor="category-new-page-name">Page name</label>
        <input id="category-new-page-name" value={name} maxLength={200}
          onChange={e=>onNameChange(e.target.value)}
          placeholder="Enter page name"/>
        <small>This name identifies the page in your dashboard.</small>
      </div>

      {isWorkspaceTemplate(selected)&&<>
        <div className="we-add-field">
          <label htmlFor="we-new-page-workspace-category">Workspace category</label>
          <select id="we-new-page-workspace-category" value={group} onChange={e=>onGroupChange(e.target.value)}>
            {selected?.category==='Property'
              ?<option value="locations">Other Locations</option>
              :<>
                <option value="managed-office">Managed Office Solutions</option>
                <option value="coworking">Coworking Solutions</option>
                <option value="meeting-events">Meeting &amp; Event Spaces</option>
                <option value="virtual-office">Virtual Office Solutions</option>
                <option value="on-demand">On Demand Workspace Access</option>
                <option value="enterprise">Enterprises &amp; GCC Solutions</option>
              </>}
          </select>
          <small>
            {selected?.category==='Property'
              ?"This creates a separate location-style page, served from the dashboard rather than the website's own location family (WE 1001 Jayanagar, JP Nagar, Bannerghatta Road, Arekere, Birmingham, which are managed on the WE side)."
              :"This determines where new pages appear in the website's solutions menu."}
          </small>
        </div>
        <div className="we-add-field">
          <label htmlFor="we-new-page-route">Public website URL</label>
          <input id="we-new-page-route" value={slug} onChange={e=>onSlugChange(e.target.value)}
            placeholder={selected?.category==='Solution'?'managed-office/your-solution':selected?.category==='Property'?'spaces/your-location':'your-category'}
            spellCheck={false} maxLength={180}/>
          <small>Lowercase path, separated by hyphens. You can change it before publishing.</small>
        </div>
      </>}
      <div className="we-add-template-heading">
        <div><h3>Choose template</h3><p>Select an approved layout for this page.</p></div>
        <span className="we-add-count">{templates.length} available</span>
      </div>
      <div className="we-add-field we-add-template-select">
        <label htmlFor="category-template-select">Template</label>
        <select id="category-template-select" value={selectedId??''}
          onChange={e=>onSelect(e.target.value?Number(e.target.value):null)}>
          <option value="">Select approved template</option>
          {templates.map(t=><option key={t.id} value={t.id}>{displayTemplateName(t)}</option>)}
        </select>
      </div>

      <div className="we-template-options" role="group" aria-label="Approved templates">
        {templates.map(template=><button type="button" key={template.id}
          className={'we-template-choice'+(selectedId===template.id?' is-selected':'')}
          aria-pressed={selectedId===template.id}
          onClick={()=>onSelect(template.id)}>
          <span className="we-choice-icon"><LayoutTemplate size={18}/></span>
          <span className="we-choice-label">
            <strong>{displayTemplateName(template)}</strong>
            <small>{template.category} · {template.sections.length} sections</small>
          </span>
          <span className="we-choice-select">{selectedId===template.id?<Check size={15}/>:<ChevronRight size={16}/>}</span>
        </button>)}
        {templates.length===0&&<div className="we-no-templates">
          <LayoutTemplate size={24}/>
          <strong>No approved templates yet</strong>
          <p>Approve a template first to create a page.</p>
          {isAdmin&&<button type="button" className="outline compact" onClick={onUpload}>Edit template <ArrowUpRight size={14}/></button>}
        </div>}
      </div>

      <div className="category-form-actions we-add-actions">
        <button type="button" className="outline" onClick={onCancel}>Cancel</button>
        <button type="button" className="primary" onClick={onSubmit}
          disabled={busy||!selectedId||!name.trim()}>
          <Plus size={16}/> Add Page <ArrowUpRight size={15}/>
        </button>
      </div>
    </section>

    <aside className="category-template-summary we-add-preview" aria-label="Selected template preview">
      <div className="we-add-preview-top">
        <div><span className="small-label">02 / PREVIEW</span><h2>Template preview</h2></div>
        <span className="we-preview-tag">Original design</span>
      </div>
      {selected
        ?<>
          <div className="we-add-preview-frame">
            {previewHtml
              ?<iframe title="Selected template preview" sandbox="" srcDoc={previewHtml}/>
              :<div className="we-add-preview-loading">Loading template preview…</div>}
          </div>
          <div className="we-add-template-info">
            <div className="we-add-template-name"><div><strong>{displayTemplateName(selected)}</strong><small>{selected.category}</small></div>
              <span className="category-status category-approved">Approved</span></div>
            <div className="we-add-section-list">
              <div><FileText size={15}/><strong>Page sections</strong><span>{selected.sections.length}</span></div>
              <div className="we-add-section-chips">
                {selected.sections.map((section,index)=><span key={section.id}>{String(index+1).padStart(2,'0')} · {section.name}</span>)}
              </div>
            </div>
          </div>
        </>
        :<div className="we-add-preview-empty"><LayoutTemplate size={29}/>
          <strong>Select a template</strong>
          <p>The approved page design will appear here before you create the draft.</p></div>}
    </aside>
  </div>
}
