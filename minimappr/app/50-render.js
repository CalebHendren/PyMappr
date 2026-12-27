/* rendering */
const svg = $("#map");
function setAttrs(e, attrs){ for(const k in attrs) e.setAttribute(k, attrs[k]); return e; }
function el(tag, attrs){ const e=document.createElementNS(svgNS,tag); return attrs ? setAttrs(e, attrs) : e; }
function clearNode(node){ while(node.firstChild) node.removeChild(node.firstChild); }
let sceneSize={w:0,h:0};
let stageNotes=[];
let pointXY=[];   // screen positions of the drawn points, for the "Best" legend spot

// Follow one pointer (mouse, pen or finger) from pointerdown until it lifts.
// Capturing it keeps the moves coming to `node` when the pointer leaves it.
// onEnd gets whether the pointer was lifted rather than cancelled.
function trackPointer(node, down, onMove, onEnd){
  const id=down.pointerId;
  try{ node.setPointerCapture(id); }catch(e){ /* pointer already gone */ }
  const move=ev=>{ if(ev.pointerId===id) onMove(ev); };
  const end=ev=>{
    if(ev.pointerId!==id) return;
    node.removeEventListener("pointermove",move);
    node.removeEventListener("pointerup",end);
    node.removeEventListener("pointercancel",end);
    onEnd(ev, ev.type==="pointerup");
  };
  node.addEventListener("pointermove",move);
  node.addEventListener("pointerup",end);
  node.addEventListener("pointercancel",end);
}

// Every change asks for a render, and a colour picker or a drag asks dozens of
// times a second. Coalescing those into one render per frame keeps the
// controls smooth; anything that reads the finished SVG (the exports) calls
// flushRender() first.
let renderQueued=0;
function render(){
  if(!renderQueued) renderQueued=requestAnimationFrame(()=>{ renderQueued=0; renderNow(); });
}
function flushRender(){
  if(!renderQueued) return;
  cancelAnimationFrame(renderQueued); renderQueued=0; renderNow();
}

// The map is a fixed stack of layers. The basemap and the points are rebuilt
// only when something they depend on changed, so restyling the legend or
// retitling the map leaves thousands of point paths alone.
const layers=(()=>{
  const bg=el("rect",{x:0,y:0});
  const defs=el("defs"), cp=el("clipPath",{id:"frameClip"}), clipRect=el("rect");
  cp.appendChild(clipRect); defs.appendChild(cp);
  const content=el("g",{"clip-path":"url(#frameClip)"});
  // insetMainBox holds a close-up inset's box, which marks its area on the map.
  const base=el("g"), points=el("g"), insetMainBox=el("g");
  content.appendChild(base); content.appendChild(points); content.appendChild(insetMainBox);
  const overlay=el("g"), inset=el("g"), legend=el("g");
  for(const n of [bg,defs,content,overlay,inset,legend]) svg.appendChild(n);
  return {bg, clipRect, base, points, insetMainBox, overlay, inset, legend};
})();
let baseKey=null, pointsKey=null;
// Projected basemap outlines, kept until the projection or the frame changes,
// so toggling a layer or recolouring the land costs no reprojection.
let pathCache={key:null, d:{}};
function cachedPath(projKey, name, make){
  if(pathCache.key!==projKey) pathCache={key:projKey, d:{}};
  if(!(name in pathCache.d)) pathCache.d[name]=make()||"";
  return pathCache.d[name];
}
// Stable ids for row arrays, so the points key can tell an edited dataset
// (a new array) from an unchanged one without hashing every coordinate.
const rowsIds=new WeakMap(); let nextRowsId=1;
function rowsId(rows){ let id=rowsIds.get(rows); if(!id) rowsIds.set(rows, id=nextRowsId++); return id; }

// What a zoomed map showed when it was last moved: the middle of the frame in
// the projection's own plane, the scale and the frame's size. A window or an
// inspector that changes the frame refits from this rather than from the last
// size, so going back and forth ends where it began.
let viewKept=null;
const viewSig=()=>[view.k, view.x, view.y].join();
function keepView(proj, [[x0,y0],[x1,y1]]){
  if(!isZoomed() || x1<=x0 || y1<=y0){ viewKept=null; return; }
  const [tx,ty]=proj.translate(), s=proj.scale();
  viewKept={sig:viewSig(), qx:((x0+x1)/2-tx)/s, qy:((y0+y1)/2-ty)/s, s, w:x1-x0, h:y1-y0};
}
function refitView(W, H, [[x0,y0],[x1,y1]]){
  const kept=viewKept;
  view={k:1,x:0,y:0};
  const whole=buildProjection(W,H), [tx,ty]=whole.translate();
  const k=clamp(kept.s*Math.min((x1-x0)/kept.w, (y1-y0)/kept.h)/whole.scale(), 1, 12), s=whole.scale()*k;
  view={k, x:(x0+x1)/2-s*kept.qx-tx*k, y:(y0+y1)/2-s*kept.qy-ty*k};
}

function renderNow(){
  const wrap=$("#mapwrap");
  const W=wrap.clientWidth, H=wrap.clientHeight;
  // Not laid out yet, or hidden: a map without a size would push a saved zoom
  // off its place. The resize observer renders once there is room; what
  // changed meanwhile is still saved.
  if(W<=2*SCREEN_PAD || H<=2*SCREEN_PAD){ updateStagebar(); scheduleSave(); return; }
  sceneSize={w:W,h:H};
  PT=printScale(W,H);
  svg.setAttribute("viewBox",`0 0 ${W} ${H}`);
  svg.setAttribute("width",W); svg.setAttribute("height",H);

  const rect = drawRect(W,H);
  const moved = !viewKept || viewKept.sig!==viewSig();
  const resized = String(rect)!==String(frameRect) && rect[1][0]>rect[0][0] && rect[1][1]>rect[0][1];
  if(!moved && resized) refitView(W, H, rect);
  frameRect = rect;
  const proj = buildProjection(W,H);
  if(moved) keepView(proj, rect); else viewKept.sig=viewSig();
  currentProjection = proj;
  const path = d3.geoPath(proj);
  const [[rx0,ry0],[rx1,ry1]] = rect;
  const rw=rx1-rx0, rh=ry1-ry0;
  // Warnings gathered while drawing, for the status line.
  stageNotes=[];
  if(shownExtent()!==opts.extent)
    stageNotes.push(`${opts.projection} cannot show ${opts.extent}, so the map shows ${shownExtent()}.`);
  const useRect = silhouetteIsRect();
  const pd = currentProjDef();
  const projKey = JSON.stringify([opts.projection, opts.extent, opts.centerLon, opts.centerLat,
    opts.orientation, W, H, view, rect, PT]);
  const sphereD = useRect ? "" : cachedPath(projKey, "sphere", ()=>path({type:"Sphere"}));

  // background (mat), and the clip for everything inside the map rectangle
  // Past the window too, for an export margin that runs off its edge.
  setAttrs(layers.bg, {x:-W, y:-H, width:3*W, height:3*H, fill:opts.matColor});
  setAttrs(layers.clipRect, {x:rx0, y:ry0, width:rw, height:rh});

  // basemap: ocean / earth silhouette, land, borders, coastline, graticule
  const lw=opts.lineWidth;
  const bKey=JSON.stringify([projKey, opts.ocean, opts.graticule, opts.showLand, opts.landColor,
    opts.showBorders, opts.showCoast, lw]);
  if(bKey!==baseKey){
    baseKey=bKey;
    const base=layers.base; clearNode(base);
    const oceanFill = OCEAN_COLORS[opts.ocean] || "#ffffff";
    base.appendChild(useRect
      ? el("rect",{x:rx0,y:ry0,width:rw,height:rh,fill:oceanFill,stroke:"none"})
      : el("path",{d:sphereD, fill:oceanFill, stroke:"none"}));
    if(opts.showLand){
      base.appendChild(el("path",{d:cachedPath(projKey, "land", ()=>path(LAND)),
        fill:opts.landColor, stroke:"none"}));
    }
    if(opts.showBorders){
      base.appendChild(el("path",{d:cachedPath(projKey, "borders", ()=>path(BORDERS)),
        fill:"none", stroke:BORDER_COLOR, "stroke-width":BORDER_WIDTH*lw*PT, "stroke-linejoin":"round"}));
    }
    if(opts.showCoast){
      base.appendChild(el("path",{d:cachedPath(projKey, "coast", ()=>path(LAND_MESH)),
        fill:"none", stroke:BORDER_COLOR, "stroke-width":BORDER_WIDTH*lw*PT, "stroke-linejoin":"round"}));
    }
    // Graticule on top of the land and lines, as PyMappr draws it (Z_GRID).
    if(opts.graticule>0){
      // Lines run to the projection's latitude limit, not d3's default 80.
      const step=opts.graticule, ml=pd.maxLat;
      base.appendChild(el("path",{d:cachedPath(projKey, "grat"+step,
          ()=>path(d3.geoGraticule().extentMinor([[-180,-ml],[180,ml]]).step([step,step])())),
        fill:"none", stroke:GRID_COLOR, "stroke-width":GRID_WIDTH*PT, "stroke-opacity":GRID_ALPHA}));
    }
  }

  // points: one <g> per style carries the colour, opacity and stroke, and the
  // marker outline is built once per group; each point is a translated path.
  const visible=datasets.filter(d=>d.visible);
  const offsets=paletteOffsets();
  const resolved=visible.map(ds=>({ds, res:resolveGroups(ds, offsets.get(ds.id))}));
  const warning=legendWarning(visible.filter(d=>d.rows.length));
  if(warning) stageNotes.push(warning);
  const edge=opts.pointEdgeWidth>0 ? opts.pointEdgeColor : null;
  const pKey=JSON.stringify([projKey, opts.labels, edge, opts.pointEdgeWidth, filterSig(), resolved.map(({ds,res})=>[
    rowsId(ds.rows), ds.rows.length, ds.groupBy, ds.colorBy, ds.symbolBy, ds.opacity ?? 1,
    res.groups.map(g=>[g.rows.length, g.style.color, g.style.marker, g.style.size])])]);
  if(pKey!==pointsKey){
    pointsKey=pKey;
    const ptsG=layers.points; clearNode(ptsG);
    pointXY=[];
    // Labels sit on a white halo (a stroked copy underneath, which every SVG
    // editor draws, unlike paint-order) so they read over borders and coasts.
    const haloG=el("g",{"font-family":MAP_FONT,"font-size":POINT_LABEL_SIZE*PT,fill:"#ffffff",stroke:"#ffffff",
      "stroke-width":HALO_WIDTH*PT,"stroke-linejoin":"round","stroke-opacity":0.85});
    const labelsG=el("g",{"font-family":MAP_FONT,"font-size":POINT_LABEL_SIZE*PT,fill:"#000000"});
    const onGlobe=!!pd.globe, centre=[opts.centerLon,opts.centerLat];
    for(const {ds,res} of resolved){
      const op=ds.opacity ?? 1;
      for(const grp of res.groups){
        const st=grp.style, m=markerPx(st.size), r_=m/2, d=markerPath(st.marker,m);
        const g=el("g", isOpen(st.marker)
          ? {fill:"none", stroke:st.color, "stroke-width":OPEN_EDGE_WIDTH*PT, "stroke-opacity":op}
          : edge ? {fill:st.color, "fill-opacity":op, stroke:edge, "stroke-width":opts.pointEdgeWidth*PT,
                    "stroke-opacity":op, "stroke-linejoin":"round"}
                 : {fill:st.color, "fill-opacity":op, stroke:"none"});
        for(const r of grp.rows){
          if(onGlobe && d3.geoDistance([r.lon,r.lat],centre)>Math.PI/2) continue;
          const xy=proj([r.lon, r.lat]);
          if(!xy || !isFinite(xy[0]) || !isFinite(xy[1])) continue;
          // Zoomed in, most points fall outside the frame; skip them rather
          // than draw them under the clip.
          if(xy[0]<rx0-r_ || xy[0]>rx1+r_ || xy[1]<ry0-r_ || xy[1]>ry1+r_) continue;
          g.appendChild(el("path",{d, transform:`translate(${xy[0].toFixed(2)},${xy[1].toFixed(2)})`}));
          pointXY.push(xy);
          if(opts.labels && r.label){
            const t=el("text",{x:(xy[0]+r_+2*PT).toFixed(2), y:(xy[1]+POINT_LABEL_SIZE*0.35*PT).toFixed(2)});
            t.textContent=r.label; labelsG.appendChild(t);
            haloG.appendChild(t.cloneNode(true));
          }
        }
        if(g.firstChild) ptsG.appendChild(g);
      }
    }
    if(labelsG.firstChild){ ptsG.appendChild(haloG); ptsG.appendChild(labelsG); }
  }

  // legend rows
  const legendEntries=[]; // {title, rows:[{label, style}]}
  const attrLegends=[];
  const manyDatasets=visible.length>1;
  for(const {ds,res} of resolved){
    if(res.mode==="attr"){
      attrLegends.push({ds,res});
      continue;
    }
    // Counts belong on the row text here too - reading opts.legCounts only
    // in the attribute branch is what used to make "Show point counts" do
    // nothing at all in plain Group-by mode. They count what is drawn, so
    // they follow the filter.
    const total=res.groups.reduce((a,g)=>a+g.rows.length,0);
    const sizes=Object.create(null), place=Object.create(null), first=Object.create(null);
    let rows=res.groups.map((grp,i)=>{
      // A group the filter emptied has nothing on the map to describe.
      if(!grp.rows.length) return null;
      const o=ds.overrides[rowKey("group",grp.label)];
      // Hidden rows keep their points on the map but leave the legend.
      if(isHidden(o)) return null;
      // A blank group's row goes by the "Blank values" text.
      const value=grp.label===BLANK_GROUP ? opts.legBlankLabel||BLANK_GROUP : grp.label;
      const label=legendLabel(overrideLabel(o)||value, grp.rows.length, total);
      sizes[label]=grp.rows.length;
      place[label]=manualOrder(o);
      if(!(label in first)) first[label]=i;
      return {label, style:grp.style};
    }).filter(Boolean);
    const labels=rows.map(r=>r.label);
    const order = opts.legOrder==="manual"
      ? [...labels].sort((a,b)=>(place[a]-place[b])||(first[a]-first[b]))
      : orderLabels(labels, opts.legOrder, l=>sizes[l]||0);
    const rank=Object.create(null); order.forEach((l,i)=>{ rank[l]=i; });
    rows=rows.sort((a,b)=>(rank[a.label]??0)-(rank[b.label]??0));
    const prefix=(manyDatasets && opts.legDatasetPrefix) ? ds.name+": " : "";
    // An ungrouped dataset's heading is its name, so a prefix would double it.
    legendEntries.push({title:ds.groupBy ? prefix+ds.groupBy : (ds.name||""), rows});
  }

  // the inset and then the legend, drawn before the decorations: the legend
  // keeps clear of the inset, and the compass and scale bar of both
  const insetBox=drawInset(resolved, proj, rect);
  clearNode(layers.legend);
  const legendBox = opts.legShow && (legendEntries.length || attrLegends.length)
    ? drawLegend(layers.legend, W, H, legendEntries, attrLegends, insetBox) : null;

  // frame outline (unclipped, crisp), title, compass and scale bar. Zoomed
  // in, a round silhouette runs past the frame, so the frame is the outline.
  const overlay=layers.overlay; clearNode(overlay);
  overlay.appendChild(useRect || isZoomed()
    ? el("rect",{x:rx0,y:ry0,width:rw,height:rh,fill:"none",stroke:FRAME_COLOR,"stroke-width":FRAME_WIDTH*PT})
    : el("path",{d:sphereD, fill:"none", stroke:FRAME_COLOR,"stroke-width":FRAME_WIDTH*PT}));
  if(gridLabelsShown()) drawGridLabels(overlay, proj, rect);
  if(opts.title){
    const t=el("text",{x:(rx0+rx1)/2, y:ry0+TITLE_SIZE*1.2*PT, "text-anchor":"middle","font-family":MAP_FONT,
      "font-size":TITLE_SIZE*PT,"font-weight":700,fill:"#000000"});
    t.textContent=opts.title; overlay.appendChild(t);
  }
  if(opts.compass) drawCompass(overlay, rect, [legendBox, insetBox]);
  scaleBarNote=null;
  if(opts.scaleBar) drawScaleBar(overlay, proj, rect, [legendBox, insetBox]);
  // A bar that silently fails to appear is worse than one that says why.
  if(scaleBarNote) stageNotes.push(scaleBarNote);
  syncControlStates(resolved);

  updateSwatches(resolved);
  $("#emptyHint").style.display = visible.some(d=>d.rows.length) ? "none":"block";
  updateStagebar();
  scheduleSave();
}

// PyMappr's tick labels: 30°W, 10°S, 0°, 180°. Mirrors format_lon/format_lat.
function formatLon(v){
  v=((v+180)%360+360)%360-180;
  const a=Number(Math.abs(v).toFixed(6));
  return (v===0 || a===180) ? `${a}°` : `${a}°${v<0?"W":"E"}`;
}
function formatLat(v){
  const a=Number(Math.abs(v).toFixed(6));
  return v===0 ? "0°" : `${a}°${v<0?"S":"N"}`;
}
// Degree labels and ticks along the bottom and left of the frame: a tick on
// every grid line, and a label on every line when they fit, otherwise on a
// round multiple of the spacing (every 30° on a 1° grid, say).
const LABEL_STEPS=[1,2,5,10,15,20,30,45,60,90,180];
function drawGridLabels(parent, proj, rect){
  const [[x0,y0],[x1,y1]]=rect, step=opts.graticule, fs=TICK_LABEL_SIZE*PT, tick=TICK_LENGTH*PT;
  const g=el("g",{"font-family":MAP_FONT,"font-size":fs, fill:"#000000"});
  const ticks=[];
  const pxPerDeg=Math.abs(proj([1,0])[0]-proj([0,0])[0]);
  const labelStep=needPx=>LABEL_STEPS.find(s=>s%step===0 && s*pxPerDeg>=needPx) || 180;
  const lonStep=labelStep(textWidth("180°W", fs, MAP_FONT)+3*PT);
  for(let lon=-180; lon<=180+1e-9; lon+=step){
    const x=proj([lon,0])[0];
    if(x<x0-0.5 || x>x1+0.5) continue;
    ticks.push(`M${x.toFixed(2)},${y1}v${tick.toFixed(2)}`);
    if(Math.round(lon)%lonStep!==0) continue;
    const t=el("text",{x:x.toFixed(2), y:(y1+tick+2*PT+fs*0.8).toFixed(2), "text-anchor":"middle"});
    t.textContent=formatLon(lon); g.appendChild(t);
  }
  const latStep=labelStep(fs+2*PT);
  for(let lat=-90; lat<=90+1e-9; lat+=step){
    const y=proj([0,lat])[1];
    if(y<y0-0.5 || y>y1+0.5) continue;
    ticks.push(`M${x0},${y.toFixed(2)}h${(-tick).toFixed(2)}`);
    if(Math.round(lat)%latStep!==0) continue;
    const t=el("text",{x:(x0-tick-2*PT).toFixed(2), y:(y+fs*0.35).toFixed(2), "text-anchor":"end"});
    t.textContent=formatLat(lat); g.appendChild(t);
  }
  g.appendChild(el("path",{d:ticks.join(""), stroke:FRAME_COLOR, "stroke-width":FRAME_WIDTH*PT, fill:"none"}));
  parent.appendChild(g);
}

// Whether two {x,y,w,h} boxes overlap; `b` may be a list of boxes.
function boxesMeet(a, b){
  if(Array.isArray(b)) return b.some(box=>boxesMeet(a, box));
  return !!(a && b) && a.x<b.x+b.w && b.x<a.x+a.w && a.y<b.y+b.h && b.y<a.y+a.h;
}

function legendItems(entries, attrLegends){
  // returns array of sections: {title, rows:[{label, style, symbolOnly, colorOnly}]}
  const sections=[];
  for(const group of entries){
    // Group-mode datasets each get their own section, so several datasets on
    // one map stay tellable apart instead of merging into a single list.
    const title = opts.legSectionTitles ? (group.title || "") : "";
    const rows = group.rows.map(e=>({label:e.label, style:e.style}));
    if(rows.length) sections.push({title, rows});
  }
  const manyDatasets=datasets.filter(d=>d.visible).length>1;
  for(const {ds,res} of attrLegends){
    const prefix=(manyDatasets && opts.legDatasetPrefix) ? ds.name+": " : "";
    // Ordering by count needs the numbers even when they are not shown.
    // Like the rows, they follow the filter.
    const counts=(opts.legCounts||ordersByCount())
      ? legendCounts(res.shown,res.colorKey,res.symbolKey) : null;
    // The values still on the map under a filter; null means no filtering,
    // which the nested key treats differently from "all happen to show".
    const shownOf=key=>(res.filtering && key) ? new Set(res.shown.map(r=>r._attr[key]??"")) : null;
    const shownColors=shownOf(res.colorKey), shownSymbols=shownOf(res.symbolKey);
    const isShown=(set,v)=>!set || set.has(v);
    const total=counts?counts["_total"]:0;
    const countOf=key=>(counts&&counts[key])||0;
    const lab=(v,key,o)=>legendLabel(overrideLabel(o)||v, counts?counts[key]:null, total);
    const ov=key=>ds.overrides[key];
    // Rows in display order; manual ordering is whatever the user dragged
    // them into, with rows they never touched falling to the end.
    const ordered=(values, keyOf, countKeyOf)=>{
      if(opts.legOrder!=="manual")
        return orderLabels(values, opts.legOrder, v=>countOf(countKeyOf(v)));
      const at=new Map(values.map((v,i)=>[v,i]));
      return [...values].sort((a,b)=>
        (manualOrder(ov(keyOf(a)))-manualOrder(ov(keyOf(b))))
        || (at.get(a)-at.get(b)));
    };
    if(res.nested){
      // The two columns form a hierarchy, so list each symbol value under the
      // colour group it belongs to, drawn in the marker and colour it has on
      // the map. Two independent keys would imply colours x symbols
      // combinations when only `symbols` of them exist, and leave the reader
      // to work out which colour each symbol goes with by hunting the map.
      const kidsOf=childrenByOwner(res);
      const rows=[];
      const parents=ordered([...res.colorMap.keys()],
        cv=>rowKey("color",cv), v=>countKey("c",v));
      for(const cv of parents){
        const color=headingColor(ds, cv, res.colorMap.get(cv));
        const parentOverride=ov(rowKey("color",cv));
        if(!isShown(shownColors,cv)) continue;
        const shownKids=(kidsOf.get(cv)||[]).filter(sv=>isShown(shownSymbols,sv));
        // A childless group means the filter hid everything inside it, so it
        // goes too - but only while a filter is running. Forcing nesting onto
        // crossed columns also leaves groups childless, because each symbol
        // is claimed by the first group it appears under; dropping those
        // would take colours off the legend that are still drawn on the map.
        if(!shownKids.length && shownSymbols && !opts.legEmptyGroups) continue;
        // Hiding a group hides the block it heads: its children are drawn in
        // its colour, so leaving them behind would orphan them.
        if(isHidden(parentOverride)) continue;
        const kids=ordered(
          shownKids,
          sv=>rowKey("pair",cv,sv), k=>countKey("p",cv,k))
          .filter(sv=>!isHidden(ov(rowKey("pair",cv,sv))));
        rows.push({label:lab(cv,countKey("c",cv),parentOverride), depth:0,
          style:applyOverride(groupSwatch(color, kids, res.symbolMap, ds.base.size),
                              parentOverride)});
        for(const sv of kids) rows.push({label:lab(sv,countKey("p",cv,sv),ov(rowKey("pair",cv,sv))), depth:1,
          style:applyOverride({color, marker:res.symbolMap.get(sv), size:ds.base.size},
                              ov(rowKey("pair",cv,sv)))});
      }
      if(rows.length) sections.push({title:sectionTitle(prefix,res.colorKey,res.symbolKey),
        rows, nested:true});
      continue;
    }
    // Genuinely crossed: a shape really does appear in every colour here, so
    // the neutral symbol swatches are honest and the two keys stay separate.
    if(res.colorMap.size){
      const values=ordered([...res.colorMap.keys()].filter(v=>isShown(shownColors,v)),
        v=>rowKey("color",v), v=>countKey("c",v))
        .filter(v=>!isHidden(ov(rowKey("color",v))));
      const rows=values.map(v=>({label:lab(v,countKey("c",v),ov(rowKey("color",v))), colorOnly:true,
        style:applyOverride({color:res.colorMap.get(v),marker:"Circle",size:ds.base.size},
                            ov(rowKey("color",v)))}));
      if(rows.length) sections.push({title:sectionTitle(prefix,res.colorKey||"Color"), rows});
    }
    if(res.symbolMap.size){
      const values=ordered([...res.symbolMap.keys()].filter(v=>isShown(shownSymbols,v)),
        v=>rowKey("symbol",v), v=>countKey("s",v))
        .filter(v=>!isHidden(ov(rowKey("symbol",v))));
      const rows=values.map(v=>({label:lab(v,countKey("s",v),ov(rowKey("symbol",v))), symbolOnly:true,
        style:applyOverride({color:opts.legSymbolColor,marker:res.symbolMap.get(v),size:ds.base.size},
                            ov(rowKey("symbol",v)))}));
      if(rows.length) sections.push({title:sectionTitle(prefix,res.symbolKey||"Symbol"), rows});
    }
  }
  // A typed legend title names the whole key, whatever built it: it replaces
  // the heading of a one-section legend, and heads a legend of several
  // sections, which keep their own headings.
  if(opts.legTitle && sections.length){
    if(sections.length===1) sections[0].title=opts.legTitle;
    else sections.unshift({title:opts.legTitle, rows:[]});
  }
  return sections;
}

// Symbol values under each colour value of a nested key, in symbol order.
function childrenByOwner(res){
  const kids=new Map();
  for(const sv of res.symbolMap.keys()){
    const cv=res.owner.get(sv)??""; let list=kids.get(cv);
    if(!list) kids.set(cv, list=[]);
    list.push(sv);
  }
  return kids;
}

// A nested key's group row swatch: a plain circle, the shape of its first
// child, or nothing at all.
function groupSwatch(color, kids, symbolMap, size){
  if(opts.legGroupSwatch==="none") return null;
  let marker="Circle";
  if(opts.legGroupSwatch==="child" && kids.length) marker=symbolMap.get(kids[0])||"Circle";
  return {color, marker, size};
}

// A section's heading, or "" when headings are switched off. The dataset
// prefix rides on the heading, so with headings off it has nothing to attach
// to and goes too - a section titled "beetles: " would be nonsense.
function sectionTitle(prefix, ...parts){
  if(!opts.legSectionTitles) return "";
  return prefix + (parts.filter(Boolean).join(opts.legTitleSeparator)||"Key");
}

// Point counts for legend rows: by column value ("c"/"s"), and by colour +
// symbol ("p") for the leaf rows of a nested key. The parts are joined with
// ROW_SEP, like rowKey, so a value holding spaces cannot collide with another
// pair. "_total" is what percentages divide by.
function countKey(...parts){ return parts.join(ROW_SEP); }
function legendCounts(rows, colorKey, symbolKey){
  const counts={_total:rows.length};
  const bump=k=>{ counts[k]=(counts[k]||0)+1; };
  for(const r of rows){
    const c=r._attr[colorKey]??"", s=r._attr[symbolKey]??"";
    if(colorKey) bump(countKey("c",c));
    if(symbolKey) bump(countKey("s",s));
    if(colorKey&&symbolKey) bump(countKey("p",c,s));
  }
  return counts;
}

// Split legend items into at most `cols` columns of about equal height. A
// heading stays with the row it heads, and no column starts or ends on a gap.
function splitColumns(items, cols, heightOf){
  const trim=col=>{ while(col.length && col[col.length-1].type==="gap") col.pop(); return col; };
  const total=items.reduce((a,it)=>a+heightOf(it),0);
  if(cols<=1) return [trim([...items])];
  // What must fit before a column may break: a run of headings plus the
  // first thing under them.
  const needAt=i=>{
    let h=0, j=i;
    while(j<items.length && items[j].type==="title") h+=heightOf(items[j++]);
    return h+(j<items.length ? heightOf(items[j]) : 0);
  };
  const pack=limit=>{
    const out=[[]]; let h=0;
    for(let i=0;i<items.length;i++){
      const it=items[i]; let col=out[out.length-1];
      if(it.type==="gap" && !col.length) continue;
      if(it.type!=="gap" && col.length && h+needAt(i)>limit){
        if(out.length===cols) return null;
        trim(col); out.push(col=[]); h=0;
      }
      col.push(it); h+=heightOf(it);
    }
    return out.map(trim).filter(col=>col.length);
  };
  const step=Math.max(1, Math.min(...items.map(heightOf))/4);
  for(let limit=total/cols;; limit+=step){ const cols_=pack(limit); if(cols_) return cols_; }
}

// Text width from an offscreen canvas. Measuring an SVG <text> instead forces
// a layout of the whole map, thousands of freshly drawn points included.
const measureCtx=document.createElement("canvas").getContext("2d");
function textWidth(text, size, family, bold, italic){
  measureCtx.font=`${italic?"italic ":""}${bold?700:400} ${size}px ${family}`;
  return measureCtx.measureText(text).width;
}

// Draws the legend and returns its box, or null when there is nothing to show.
// `avoid` is the inset's box, or null.
function drawLegend(parent, W, H, entries, attrLegends, avoid){
  const sections=legendItems(entries, attrLegends);
  if(!sections.length) return null;
  // Sizes are points, and the gaps fractions of the font size, as
  // matplotlib's legend takes them (borderpad, labelspacing, handlelength,
  // handletextpad, columnspacing).
  const fs=opts.legFont*PT, scale=opts.legScale;
  const font=fontStack(opts.legFontFamily);
  const titleFs=(opts.legTitleFont||opts.legFont)*PT;
  const pad=opts.legPad*fs, gap=opts.legSwatchGap*fs;
  const rowH=fs*(1.05+opts.legRowSpacing), swW=fs*opts.legSwatchWidth;
  const g=el("g"); g.style.cursor="move";

  // A nested key's group rows head a block of children, so they take the
  // title weight on top of their swatch - indenting alone reads too weakly
  // when every swatch sits in the same column.
  const indent=fs*0.3*opts.legIndent;
  const titleH=Math.max(rowH, titleFs*(1.05+opts.legRowSpacing));
  const gapH=rowH*0.4, colGap=opts.legColSpacing*fs;
  const cols=Math.max(1,Math.round(opts.legCols));
  const titleW=text=>textWidth(text, titleFs, font, opts.legTitleBold, opts.legTitleItalic);
  // Across several columns, a title that names the whole legend (the typed
  // title, or the heading of the only section) spans them instead of
  // widening the first.
  const whole=cols>1 && sections[0].title && (sections.length===1 || !sections[0].rows.length);
  const header=whole ? {text:sections[0].title, w:titleW(sections[0].title)} : null;
  const flat=[];
  let prevRows=false;
  for(const [si,sec] of sections.entries()){
    if(flat.length && prevRows) flat.push({type:"gap"});
    if(sec.title && !(header && si===0)) flat.push({type:"title", text:sec.title, w:titleW(sec.title)});
    sec.rows.forEach((r,i)=>{
      const depth=r.depth||0;
      const head=!!sec.nested&&depth===0&&opts.legBoldGroups;
      if(sec.nested && depth===0 && i && opts.legGroupSpacer) flat.push({type:"gap"});
      // Measured in the weight and slant it is drawn in.
      const w=depth*indent + swW + gap + textWidth(r.label, fs, font,
        head?opts.legTitleBold:opts.legLabelBold, head?opts.legTitleItalic:opts.legLabelItalic);
      flat.push({type:"row",...r,depth,head,w});
    });
    prevRows=sec.rows.length>0;
  }
  const heightOf=it=>it.type==="title"?titleH:it.type==="row"?rowH:gapH;
  const colItems=flat.length ? splitColumns(flat, cols, heightOf) : [];
  const contentW=Math.max(0,...flat.filter(it=>it.w).map(it=>it.w));
  const colW=contentW+colGap;
  const colH=colItems.map(col=>col.reduce((a,it)=>a+heightOf(it),0));
  const headerH=header ? titleH : 0;
  const innerW=Math.max(colItems.length*contentW + Math.max(0,colItems.length-1)*colGap,
                        header ? header.w : 0);
  const boxW=pad*2 + innerW;
  const boxH=pad*2 + headerH + Math.max(0,...colH);

  // position
  // Second character picks the horizontal edge, first the vertical one;
  // "c" centres on that axis.
  // Spots are inside the map frame, as PyMappr's legend is inside its axes;
  // placed against the window, a portrait map's legend sat out on the side
  // bar, which the export crop then had to keep.
  const [[fx0,fy0],[fx1,fy1]]=frameRect;
  const at=p=>{
    // matplotlib's borderaxespad: half the font size in from the frame.
    const m=0.5*fs, hx=p[1], vy=p[0];
    return [hx==="r" ? fx1-boxW-m : hx==="l" ? fx0+m : (fx0+fx1-boxW)/2,
            vy==="t" ? fy0+m+titleBand() : vy==="b" ? fy1-boxH-m : (fy0+fy1-boxH)/2];
  };
  let bx,by;
  if(legendDrag){ bx=legendDrag.x*W; by=legendDrag.y*H; }
  else if(opts.legPos==="best") [bx,by]=at(bestLegendSpot(at, boxW, boxH, avoid));
  else {
    [bx,by]=at(opts.legPos);
    // A legend over the inset steps beyond it, below a top one and above a
    // bottom one, as PyMappr's legend clears the inset in its corner.
    if(boxesMeet({x:bx, y:by, w:boxW, h:boxH}, avoid)){
      const gap=INSET_GAP*(fy1-fy0);
      if(opts.legPos[0]==="t") by=avoid.y+avoid.h+gap;
      else if(opts.legPos[0]==="b") by=avoid.y-boxH-gap;
    }
  }
  bx=Math.max(2,Math.min(bx,W-boxW-2)); by=Math.max(2,Math.min(by,H-boxH-2));

  if(opts.legShadow){
    g.appendChild(el("rect",{x:bx+2*PT,y:by+2*PT,width:boxW,height:boxH,rx:opts.legRadius*PT,
      fill:"rgba(0,0,0,0.18)"}));
  }
  g.appendChild(el("rect",{x:bx,y:by,width:boxW,height:boxH,rx:opts.legRadius*PT,
    fill:opts.legFrameColor,
    "fill-opacity":opts.legFrame?opts.legFrameAlpha:0,
    stroke:opts.legFrame?opts.legFrameEdge:"none",
    "stroke-width":opts.legFrameWidth*PT}));
  // Alignment is over the width the title heads - its column, or the whole
  // legend for a spanning title - which is as much as a hand-laid-out SVG
  // legend can honestly offer.
  const drawTitle=(text, x0, width, top)=>{
    const tx = opts.legTitleAlign==="right" ? x0+width
             : opts.legTitleAlign==="center" ? x0+width/2 : x0;
    const t=el("text",{x:tx, y:top+titleH/2+titleFs*0.34,"font-family":font,"font-size":titleFs,
      "text-anchor":opts.legTitleAlign==="right"?"end":opts.legTitleAlign==="center"?"middle":"start",
      "font-weight":opts.legTitleBold?700:400,fill:opts.legTitleColor});
    if(opts.legTitleItalic) t.setAttribute("font-style","italic");
    if(opts.legTitleUnderline) t.setAttribute("text-decoration","underline");
    t.textContent=text; g.appendChild(t);
  };
  if(header) drawTitle(header.text, bx+pad, innerW, by+pad);
  colItems.forEach((items,c)=>{
    let yy=by+pad+headerH;
    const cx0=bx+pad+c*colW;
    for(const item of items){
      if(item.type==="title"){
        drawTitle(item.text, cx0, contentW, yy);
        yy+=titleH;
      } else if(item.type==="row"){
        const dx=(item.depth||0)*indent;
        const mx=cx0+dx+swW/2, my=yy+rowH/2;
        // A null style is a row that takes no swatch.
        if(item.style){
          // The marker as drawn on the map, at least 2 pt, times the marker
          // scale. Mirrors PointsMixin._legend_handle.
          const m=Math.max(markerPx(item.style.size), 2*PT)*scale;
          const p=el("path",{d:markerPath(item.style.marker,m),
            transform:`translate(${mx.toFixed(2)},${my.toFixed(2)})`});
          if(isOpen(item.style.marker)){ p.setAttribute("fill","none");
            p.setAttribute("stroke",item.style.color); p.setAttribute("stroke-width",OPEN_EDGE_WIDTH*PT); }
          else if(opts.pointEdgeWidth>0){ setAttrs(p, {fill:item.style.color, stroke:opts.pointEdgeColor,
            "stroke-width":opts.pointEdgeWidth*PT, "stroke-linejoin":"round"}); }
          else { p.setAttribute("fill",item.style.color); p.setAttribute("stroke","none"); }
          g.appendChild(p);
        }
        const bold=item.head?opts.legTitleBold:opts.legLabelBold;
        const t=el("text",{x:cx0+dx+swW+gap, y:my+fs*0.34,"font-family":font,"font-size":fs,
          fill:item.head?opts.legTitleColor:opts.legLabelColor,
          "font-weight":bold?700:400});
        if(item.head?opts.legTitleItalic:opts.legLabelItalic) t.setAttribute("font-style","italic");
        if(item.head?opts.legTitleUnderline:opts.legLabelUnderline) t.setAttribute("text-decoration","underline");
        t.textContent=item.label; g.appendChild(t);
        yy+=rowH;
      } else { yy+=gapH; }
    }
  });
  // Dragging only slides the drawn legend; the map is rendered once, on release.
  g.addEventListener("pointerdown",ev=>{
    if(ev.button!==0 || !ev.isPrimary) return;
    ev.preventDefault(); ev.stopPropagation(); // don't also start a map pan
    const startX=ev.clientX, startY=ev.clientY;
    let dx=0, dy=0;
    trackPointer(g, ev, e=>{
      dx=clamp(bx+e.clientX-startX, 2, W-boxW-2)-bx;
      dy=clamp(by+e.clientY-startY, 2, H-boxH-2)-by;
      g.setAttribute("transform",`translate(${dx},${dy})`);
    }, ()=>{ if(dx||dy){ legendDrag={x:(bx+dx)/W, y:(by+dy)/H}; render(); } });
  });
  g.addEventListener("dblclick",ev=>{ ev.stopPropagation(); legendDrag=null; render(); });
  parent.appendChild(g);
  return {x:bx, y:by, w:boxW, h:boxH};
}

// matplotlib's loc="best", which PyMappr offers: of the nine spots, the one
// that covers the fewest points, trying them in matplotlib's order so a tie
// goes the same way. A spot over the inset counts as covering everything.
const BEST_ORDER=["tr","tl","bl","br","cr","cl","bc","tc","cc"];
function bestLegendSpot(at, w, h, avoid){
  let best=BEST_ORDER[0], fewest=Infinity;
  for(const spot of BEST_ORDER){
    const [x,y]=at(spot);
    let n=boxesMeet({x, y, w, h}, avoid) ? pointXY.length+1 : 0;
    for(const [px,py] of pointXY) if(px>=x && px<=x+w && py>=y && py<=y+h) n++;
    if(n<fewest){ fewest=n; best=spot; }
    if(!n) break;
  }
  return best;
}

function updateStagebar(){
  if(flash && Date.now()<flash.until){ setStagebar(flash.text); return; }
  // While the filter hides anything, say how much, as PyMappr's status does.
  const fds=datasets.find(d=>d.id===filter.dsId);
  if(fds && filterSig()){
    const shown=shownRows(fds).length;
    if(shown!==fds.rows.length){
      setStagebar(`Filter: showing ${shown} of ${fds.rows.length} points of ${fds.name}.`);
      return;
    }
  }
  const n=datasets.reduce((a,d)=>a+(d.visible?d.rows.length:0),0);
  const shown=datasets.filter(d=>d.visible).length;
  setStagebar(n ? `${n} point${n!==1?"s":""} · ${shown} dataset${shown!==1?"s":""} · ${opts.projection}` : opts.projection);
}
// The status line, and over the map any warnings from the render. Those can be
// long; in the status bar they would be cut off, or change the map's height.
function setStagebar(text){
  $("#stagebar").textContent=text;
  const box=$("#stagenotes"); box.hidden=!stageNotes.length;
  box.replaceChildren(...stageNotes.map(note=>{
    const d=document.createElement("div"); d.textContent=note; return d; }));
}

