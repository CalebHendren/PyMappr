/* dataset ingest */
function makeDataset(name, columns, rows, base){
  // rows: array of {lon,lat,label,_attr}
  return {
    id:nextId++, name, visible:true, columns, rows,
    base: base || {color:"#d62728", marker:"Circle", size:30},
    groupBy: columns[0]||null, colorBy:null, symbolBy:null, varySymbols:false,
    overrides:{}, opacity:1, source:"csv", combined:[],
  };
}

// Combine columns: join attribute columns (Genus + Species) into one more
// column, so a legend row reads "Eleusis chapadensis" without editing the
// file. Blank parts are skipped rather than leaving a stray separator.
// Mirrors data_loader.combine_name_columns.
function combinedValue(attr, parts, sep){
  return parts.map(p=>String(attr[p]??"").trim()).filter(Boolean).join(sep);
}
function combinedName(existing, parts, sep){
  const base=parts.join(sep).trim()||"Combined";
  let name=base, k=2;
  while(existing.includes(name)) name=`${base} (${k++})`;
  return name;
}
// The columns a dataset has before any combining: its table's attribute
// columns, or, with no table, whatever is not a combined column.
function baseColumns(ds){
  const imp=ds._import;
  if(imp && Array.isArray(imp.columns) && imp.mapping)
    return imp.columns.filter(c=>imp.mapping[c]==="attr");
  const made=new Set((ds.combined||[]).map(c=>c && c.name));
  return ds.columns.filter(c=>!made.has(c));
}
// Combined columns are kept as recipes and worked out again whenever the
// rows are rebuilt - an imported dataset's rows come back from its table on
// load and on edit, which would otherwise lose them. A recipe whose parts
// are gone, or whose name a real column has since taken, is dropped.
function applyCombined(ds){
  ds.columns=baseColumns(ds);
  const kept=[];
  for(const c of Array.isArray(ds.combined) ? ds.combined : []){
    if(!c || typeof c.name!=="string" || !Array.isArray(c.parts) || c.parts.length<2) continue;
    if(ds.columns.includes(c.name) || !c.parts.every(p=>ds.columns.includes(p))) continue;
    const sep=typeof c.sep==="string" ? c.sep : " ";
    for(const r of ds.rows) r._attr[c.name]=combinedValue(r._attr, c.parts, sep);
    ds.columns.push(c.name);
    kept.push({name:c.name, parts:[...c.parts], sep});
  }
  ds.combined=kept;
}

// Rows that could not be read, listed the way PyMappr lists them: the first
// dozen, then how many more.
const MAX_SKIPPED_SHOWN=12;
function showNotice(title, lead, lines){
  $("#noticeTitle").textContent=title;
  $("#noticeLead").textContent=lead;
  const list=$("#noticeList"); list.innerHTML="";
  for(const line of lines.slice(0,MAX_SKIPPED_SHOWN)){
    const li=document.createElement("li"); li.textContent=line; list.appendChild(li);
  }
  const more=lines.length-MAX_SKIPPED_SHOWN;
  if(more>0){ const li=document.createElement("li"); li.className="muted";
    li.textContent=`… and ${more} more`; list.appendChild(li); }
  openModal("noticeModal");
}
function reportSkipped(imported, skipped){
  if(!imported){
    showNotice("No usable rows", "No rows had valid coordinates."
      + (skipped.length ? " First problems:" : ""), skipped);
    return false;
  }
  if(skipped.length)
    showNotice("Some rows skipped",
      `Imported ${imported} row${imported!==1?"s":""}; skipped ${skipped.length}:`, skipped);
  return true;
}
// The manual dataset that placed points are appended to: the selected one
// if it is manual, otherwise a fresh "Placed points" set.
function placementDataset(){
  let ds = placeDsId!=null ? datasets.find(d=>d.id===placeDsId) : null;
  if(!ds){
    const sel=selectedDataset();
    if(sel && sel.source==="manual"){ ds=sel; }
    else {
      ds=makeDataset("Placed points", [], [], {color:"#d62728",marker:"Circle",size:30});
      ds.groupBy=null; ds.source="manual";
      ds._manual={legend:"Placed points", text:"", order:"latlon", base:ds.base};
      datasets.push(ds); selId=ds.id;
    }
    placeDsId=ds.id;
  }
  return ds;
}
// Convert a screen click to lon/lat and append it as a point, exactly like
// a typed coordinate line (kept in _manual.text so Edit shows it too).
function placeAt(clientX, clientY){
  if(!currentProjection || !currentProjection.invert) return;
  const r=svg.getBoundingClientRect();
  const px=clientX-r.left, py=clientY-r.top;
  const [[x0,y0],[x1,y1]]=frameRect;
  if(px<x0 || px>x1 || py<y0 || py>y1) return;   // outside the map frame
  // Off the map - beside a round world, off the globe's disk - there is no
  // place to put a point, though invert may still answer with one.
  const ll=screenLonLat(currentProjection, px, py);
  if(!ll) return;
  let [lon,lat]=ll;
  if(lon< -180||lon>180||lat< -90||lat>90) return;
  if(currentProjDef().globe &&
     d3.geoDistance([lon,lat],[opts.centerLon,opts.centerLat])>Math.PI/2) return;
  const ds=placementDataset();
  const order=(ds._manual&&ds._manual.order)||"latlon";
  ds.rows.push({lon,lat,label:null,_attr:{Set:ds.name}});
  const line = order==="latlon" ? `${lat.toFixed(5)}, ${lon.toFixed(5)}`
                                : `${lon.toFixed(5)}, ${lat.toFixed(5)}`;
  ds._manual.text = ds._manual.text ? ds._manual.text+"\n"+line : line;
  renderDatasetList(); syncStylePanel(); render(); scheduleSave();
}

function pointsFromMapping(parsed, mapping){
  const {columns, rows}=parsed;
  const attrCols = columns.filter(c=>mapping[c]==="attr");
  const labelCol = columns.find(c=>mapping[c]==="label");
  const lonCol = columns.find(c=>mapping[c]==="lon");
  const latCol = columns.find(c=>mapping[c]==="lat");
  // Problems name the row by its line in the file, or by position when the
  // table did not come from text, header row included.
  const first = parsed.headers===false ? 1 : 2;
  const rowNumber = i=>parsed.lines ? parsed.lines[i] : i+first;
  const out=[], skipped=[];
  rows.forEach((row,i)=>{
    try{
      const lon=parseCoordinate(row[lonCol], "longitude");
      const lat=parseCoordinate(row[latCol], "latitude");
      const attr={}; attrCols.forEach(c=>attr[c]=row[c]);
      out.push({lon,lat,label:labelCol?row[labelCol]:null,_attr:attr});
    }catch(e){ skipped.push(`row ${rowNumber(i)}: ${e.message}`); }
  });
  return {points:out, attrCols, skipped};
}

/* UI: datasets panel */
function selectedDataset(){ return datasets.find(d=>d.id===selId)||null; }
// Selecting a dataset is what enables the Style tab and the Edit/Remove buttons,
// so the rows have to be reachable without a mouse. Re-rendering replaces the
// row that had focus, hence the opt-in restore.
function selectDataset(id, restoreFocus){
  selId=id; syncStylePanel(); renderDatasetList();
  if(restoreFocus){ const r=$("#dslist .ds.sel"); if(r) r.focus(); }
}
function renderDatasetList(){
  const box=$("#dslist");
  if(!datasets.length){ box.innerHTML='<div id="dsempty">No data yet. Add a CSV, paste a table, or load a sample.</div>';
    box.removeAttribute("role"); box.removeAttribute("aria-label"); }
  else{
    box.innerHTML="";
    box.setAttribute("role","listbox"); box.setAttribute("aria-label","Datasets");
    for(const ds of datasets){
      const sw = swatchColor(resolveGroups(ds));
      const row=document.createElement("div");
      row.className="ds"+(ds.id===selId?" sel":"");
      row.dataset.id=ds.id;
      row.tabIndex=0;
      row.setAttribute("role","option");
      row.setAttribute("aria-selected", ds.id===selId ? "true" : "false");
      row.innerHTML=`<input type="checkbox" class="vis" ${ds.visible?"checked":""}
          aria-label="Show ${escapeHtml(ds.name)}">
        <span class="sw" style="background:${sw}"></span>
        <span class="nm">${escapeHtml(ds.name)}</span>
        <span class="ct">${ds.rows.length}</span>`;
      row.querySelector(".vis").addEventListener("click",e=>{ e.stopPropagation();
        ds.visible=e.target.checked; refreshRows(); render(); });   // later datasets' colours move up
      row.addEventListener("click",()=>selectDataset(ds.id, false));
      row.addEventListener("keydown",e=>{
        if(e.target!==row) return;            // the visibility checkbox keeps its own keys
        if(e.key!=="Enter" && e.key!==" ") return;
        e.preventDefault(); selectDataset(ds.id, true);
      });
      box.appendChild(row);
    }
  }
  // Every dataset can be edited: manual sets reopen the coordinate editor,
  // imported ones reopen their table (as CSV text) and column mapping.
  $("#btnEdit").disabled = !selectedDataset();
  $("#btnRemove").disabled = !selectedDataset();
  $("#btnCombine").disabled = !(selectedDataset() && selectedDataset().columns.length>=2);
}
// The list's colour chip: the first group's colour.
function swatchColor(res){ return res.groups[0] ? res.groups[0].style.color : "#888"; }
// Recolour the chips after a render, so colour and palette changes need not
// rebuild the whole list. Hidden datasets are not resolved by the render.
function updateSwatches(resolved){
  const byId=new Map(resolved.map(({ds,res})=>[ds.id,res]));
  for(const row of $$("#dslist .ds")){
    const ds=datasets.find(d=>d.id===Number(row.dataset.id));
    if(!ds) continue;
    row.querySelector(".sw").style.background=swatchColor(byId.get(ds.id)||resolveGroups(ds));
  }
}
function escapeHtml(s){ return String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }

// Reconstruct an editable CSV table for an imported dataset. Prefer the raw
// table it was created from (kept in ._import so every original column and
// value survives a round-trip); fall back to rebuilding one from the parsed
// points if that is missing (e.g. an older saved project).
// Quoted for the other delimiters too, so none of them can be taken for the
// table's when it is read back.
function csvCell(v){ v = v==null ? "" : String(v);
  return /[",;\t\n\r]/.test(v) ? '"'+v.replace(/"/g,'""')+'"' : v; }
function parsedToCsv(parsed){
  const cols=parsed.columns;
  const lines=[cols.map(csvCell).join(",")];
  for(const r of parsed.rows) lines.push(cols.map(c=>csvCell(r[c])).join(","));
  return lines.join("\n");
}
function datasetToParsed(ds){
  if(ds._import && ds._import.columns && ds._import.columns.length)
    return {columns:ds._import.columns, rows:ds._import.rows,
            mapping:ds._import.mapping||null};
  const attr=[...ds.columns];
  const hasLabel=ds.rows.some(r=>r.label!=null && r.label!=="");
  const columns=["Latitude","Longitude"].concat(attr).concat(hasLabel?["Label"]:[]);
  const rows=ds.rows.map(r=>{ const o={Latitude:r.lat, Longitude:r.lon};
    attr.forEach(c=>o[c]=r._attr?(r._attr[c]??""):""); if(hasLabel) o.Label=r.label??"";
    return o; });
  const mapping={}; columns.forEach(c=>mapping[c]="attr");
  mapping.Latitude="lat"; mapping.Longitude="lon"; if(hasLabel) mapping.Label="label";
  return {columns, rows, mapping};
}

/* UI: style panel */
function fillSelect(sel, values, current){
  sel.innerHTML=""; for(const v of values){ const o=document.createElement("option");
    o.value=v.value!==undefined?v.value:v; o.textContent=v.label!==undefined?v.label:v; sel.appendChild(o); }
  if(current!==undefined) sel.value=current;
}
function syncStylePanel(){
  const ds=selectedDataset();
  syncFilterBar(ds);
  if(!ds){ $("#styleControls").style.display="none"; $("#styleFor").textContent="Select a dataset to style it."; return; }
  $("#styleControls").style.display="block";
  $("#styleFor").innerHTML="Styling <b>"+escapeHtml(ds.name)+"</b>";
  const colOpts=[{value:"",label:"None"}].concat(ds.columns.map(c=>({value:c,label:c})));
  fillSelect($("#groupBy"), colOpts, ds.groupBy||"");
  fillSelect($("#colorBy"), colOpts, ds.colorBy||"");
  fillSelect($("#symbolBy"), colOpts, ds.symbolBy||"");
  $("#varySymbols").checked=ds.varySymbols;
  fillSelect($("#baseMarker"), MARKERS, ds.base.marker);
  $("#baseColor").value=ds.base.color;
  $("#sizeRange").value=ds.base.size; $("#sizeVal").textContent=ds.base.size;
  $("#opacityRange").value=ds.opacity; $("#opacityVal").textContent=Number(ds.opacity).toFixed(2);
  renderGroupOverrides(ds);
}
// The filter bar follows the selected dataset. Moving to another dataset, or
// losing the filtered column to an edit, starts it over with nothing hidden.
function syncFilterBar(ds){
  const bar=$("#filterbar");
  if(!ds || filter.dsId!==ds.id || (filter.column && !ds.columns.includes(filter.column)))
    filter={dsId:ds?ds.id:null, column:null, hidden:new Set()};
  const show=!!ds && ds.columns.length>0;
  if(bar.hidden===show){ bar.hidden=!show; render(); }   // the map's height changes
  if(!show) return;
  fillSelect($("#filterCol"), [{value:"",label:"None"}].concat(ds.columns), filter.column||"");
  renderFilterValues(ds);
}
// One checkbox per value of the filtered column, in order of appearance.
function renderFilterValues(ds){
  const box=$("#filterVals"); box.innerHTML="";
  const on=!!(ds && filter.column);
  $("#filterAll").disabled=!on; $("#filterNone").disabled=!on;
  if(!on) return;
  for(const v of uniqueInOrder(ds.rows.map(r=>r._attr[filter.column]??""))){
    const lab=document.createElement("label");
    const cb=document.createElement("input"); cb.type="checkbox"; cb.checked=!filter.hidden.has(v);
    cb.addEventListener("change",()=>{
      if(cb.checked) filter.hidden.delete(v); else filter.hidden.add(v);
      render();
    });
    lab.appendChild(cb); lab.appendChild(document.createTextNode(v||"(blank)"));
    box.appendChild(lab);
  }
}

// Every legend row of a dataset, as {key, value, style, depth} - groups in
// group-by mode, or colour values, symbol values and nested pairs in the
// two-attribute modes - in the order the legend draws them under manual
// order. Mirrors layout.editor_rows.
function legendRowsFor(ds){
  const res=resolveGroups(ds);
  if(res.mode!=="attr"){
    return inManualOrder(ds, res.groups.map(g=>({key:rowKey("group",g.label), value:g.label,
                                                 style:g.style, depth:0})));
  }
  if(res.nested){
    const kidsOf=childrenByOwner(res), rows=[];
    for(const [cv,color] of res.colorMap){
      rows.push({key:rowKey("color",cv), value:cv, depth:0,
                 style:{color,marker:"Circle",size:ds.base.size}});
      rows.push(...inManualOrder(ds, (kidsOf.get(cv)||[]).map(sv=>
        ({key:rowKey("pair",cv,sv), value:sv, depth:1,
          style:{color:headingColor(ds,cv,color),marker:res.symbolMap.get(sv),size:ds.base.size}}))));
    }
    return inManualOrder(ds, rows, true);
  }
  return inManualOrder(ds, [...res.colorMap].map(([cv,color])=>
      ({key:rowKey("color",cv), value:cv, depth:0, style:{color,marker:"Circle",size:ds.base.size}})))
    .concat(inManualOrder(ds, [...res.symbolMap].map(([sv,marker])=>
      ({key:rowKey("symbol",sv), value:sv, depth:0,
        style:{color:opts.legSymbolColor,marker,size:ds.base.size}}))));
}
// Rows sorted by their manual position, rows never placed keeping the order
// the data gave them. With `blocks`, each depth-0 row carries the children
// under it, so moving a genus moves its species too. Mirrors layout._ordered.
function inManualOrder(ds, rows, blocks){
  const items=blocks ? rowBlocks(rows) : rows;
  const position=blocks ? b=>manualOrder(ds.overrides[b[0].key]) : r=>manualOrder(ds.overrides[r.key]);
  const sorted=items.map((item,i)=>[item,i])
    .sort((a,b)=>(position(a[0])-position(b[0])) || (a[1]-b[1]))
    .map(([item])=>item);
  return blocks ? sorted.flat() : sorted;
}
// A list of rows cut into blocks: each depth-0 row with the depth-1 rows under it.
function rowBlocks(rows){
  const blocks=[];
  for(const r of rows){ if(r.depth===0 || !blocks.length) blocks.push([r]); else blocks[blocks.length-1].push(r); }
  return blocks;
}

// Redraw the selected dataset's rows after a change to what they are made of
// or start from; left stale, they would restyle rows the legend no longer has.
function refreshRows(){ const ds=selectedDataset(); if(ds) renderGroupOverrides(ds); }
function renderGroupOverrides(ds){
  const box=$("#groupList");
  const rows=legendRowsFor(ds);
  if(!rows.length || (rows.length<=1 && !ds.groupBy && !ds.symbolBy)){
    box.innerHTML='<span class="muted">Group the data to fine-tune each entry.</span>'; return;
  }
  box.innerHTML="";
  const pickers=[];
  rows.forEach((r,index)=>{
    const o=ds.overrides[r.key]||{};
    const row=document.createElement("div"); row.className="row wrap";
    row.style.margin="6px 0";
    if(r.depth) row.style.paddingLeft="14px";

    // Untick to leave the row out of the legend; its points stay on the map.
    const show=document.createElement("input"); show.type="checkbox";
    show.checked=!o.hidden; show.title="Show this row in the legend";
    show.style.cssText="flex:0 0 auto";
    show.addEventListener("change",()=>{ setOverride(ds,r.key,{hidden:!show.checked}); render(); });

    const c=document.createElement("input"); c.type="color"; c.value=o.color||r.style.color;
    pickers.push(c);
    c.addEventListener("input",()=>{
      setOverride(ds,r.key,{color:c.value});
      // A heading's colour is its rows' too, but for those with their own.
      if(!r.depth) for(let i=index+1; i<rows.length && rows[i].depth; i++)
        if(!(ds.overrides[rows[i].key]||{}).color) pickers[i].value=c.value;
      render();
    });

    const m=document.createElement("select"); m.style.flex="1 1 auto";
    fillSelect(m, MARKERS, o.marker||r.style.marker);
    m.addEventListener("change",()=>{ setOverride(ds,r.key,{marker:m.value}); render(); });

    const sz=document.createElement("input"); sz.type="number"; sz.min="6"; sz.max="200"; sz.step="2";
    sz.value=o.size||r.style.size; sz.title="Point size"; sz.style.cssText="width:62px;flex:0 0 auto";
    sz.addEventListener("input",()=>{ setOverride(ds,r.key,{size:Math.max(6,Math.min(200,+sz.value||30))}); render(); });

    // Blank label = use the value from the data.
    const name=document.createElement("input"); name.type="text";
    name.placeholder=r.value||"(blank)"; name.value=o.label||"";
    name.title="Legend label (blank = the value from the data)";
    name.style.cssText="flex:1 1 100%;font-size:12px";
    name.addEventListener("input",()=>{ setOverride(ds,r.key,{label:name.value.trim()}); render(); });

    const up=document.createElement("button"); up.textContent="↑"; up.title="Move up";
    up.style.cssText="flex:0 0 auto;padding:2px 6px";
    up.addEventListener("click",()=>moveRow(ds,rows,index,-1));
    const down=document.createElement("button"); down.textContent="↓"; down.title="Move down";
    down.style.cssText="flex:0 0 auto;padding:2px 6px";
    down.addEventListener("click",()=>moveRow(ds,rows,index,1));

    row.appendChild(show); row.appendChild(c); row.appendChild(m);
    row.appendChild(sz); row.appendChild(up); row.appendChild(down);
    row.appendChild(name);
    box.appendChild(row);
  });
}

// Moving writes a position for every row, not just the two that swapped: a
// partial ordering would let untouched rows fall to the end. A nested child
// may only move inside its own parent's block, and a parent moves with its
// children. Colour rows and symbol rows are separate keys and never swap.
function moveRow(ds, rows, index, step){
  const kind=r=>r.key.split(ROW_SEP)[0], row=rows[index];
  let reordered;
  if(row.depth===0){
    const blocks=rowBlocks(rows);
    const at=blocks.findIndex(b=>b[0]===row), to=at+step;
    if(to<0 || to>=blocks.length || kind(blocks[to][0])!==kind(row)) return;
    [blocks[at],blocks[to]]=[blocks[to],blocks[at]];
    reordered=blocks.flat();
  } else {
    const target=index+step;
    if(target<0 || target>=rows.length || rows[target].depth!==row.depth) return;
    reordered=[...rows];
    [reordered[index],reordered[target]]=[reordered[target],reordered[index]];
  }
  reordered.forEach((r,position)=>setOverride(ds,r.key,{order:position}));
  // Moving is meaningless while the legend sorts itself, so switch it over.
  opts.legOrder="manual";
  const sel=$("#legOrder"); if(sel) sel.value="manual";
  render(); renderGroupOverrides(ds);
}

function setOverride(ds,key,patch){
  const merged={...(ds.overrides[key]||{}),...patch};
  // Drop fields that are back at their default so saved state stays clean.
  for(const k of Object.keys(merged)) if(merged[k]===""||merged[k]===false||merged[k]==null) delete merged[k];
  if(Object.keys(merged).length) ds.overrides[key]=merged; else delete ds.overrides[key];
}

