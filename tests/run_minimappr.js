// Runs MiniMappr's own scripts in Node, on a page that only pretends to be
// one: elements hold what they are given, and nothing is laid out or drawn.
// Reads {source, size, saved} as JSON on stdin, evaluates `source` inside the
// app's scope after it has started, and prints its value as JSON.
//   node tests/run_minimappr.js < request.json
"use strict";
const fs=require("fs"), path=require("path"), vm=require("vm");
const HERE=path.join(__dirname, "..", "minimappr");
const read=(...p)=>fs.readFileSync(path.join(HERE, ...p), "utf8");
const request=JSON.parse(fs.readFileSync(0, "utf8"));
const size=request.size || [1000, 700];

class El {
  constructor(tag){ Object.assign(this, {tagName:String(tag).toUpperCase(), children:[], attrs:{}, listeners:{},
    style:{}, dataset:{}, value:"", text:"", checked:false, hidden:false});
    this.classList={add(){}, remove(){}, toggle(){}, contains:()=>false}; }
  get firstChild(){ return this.children[0]||null; }
  get lastChild(){ return this.children[this.children.length-1]||null; }
  get clientWidth(){ return size[0]; }
  get clientHeight(){ return size[1]; }
  get textContent(){ return this.text + this.children.map(c=>c.textContent).join(""); }
  set textContent(v){ this.children=[]; this.text=String(v); }
  set innerHTML(v){ this.children=[]; this.text=""; }
  appendChild(n){ this.children.push(n); return n; }
  append(...nodes){ this.children.push(...nodes); }
  replaceChildren(...nodes){ this.text=""; this.children=nodes; }
  removeChild(n){ this.children.splice(this.children.indexOf(n),1); return n; }
  setAttribute(k,v){ this.attrs[k]=String(v); }
  getAttribute(k){ return k in this.attrs ? this.attrs[k] : null; }
  hasAttribute(k){ return k in this.attrs; }
  removeAttribute(k){ delete this.attrs[k]; }
  cloneNode(){ const c=new El(this.tagName); Object.assign(c.attrs,this.attrs); c.text=this.text; return c; }
  addEventListener(type,f){ (this.listeners[type]=this.listeners[type]||[]).push(f); }
  fire(type, more){ for(const f of this.listeners[type]||[])
    f({target:this, currentTarget:this, preventDefault(){}, stopPropagation(){}, ...more}); }
  click(){ this.fire("click"); }
  focus(){}
  blur(){}
  closest(){ return null; }
  contains(){ return false; }
  querySelector(){ return new El("x"); }
  querySelectorAll(){ return []; }
  getBBox(){ return {x:0, y:0, width:0, height:0}; }
  getBoundingClientRect(){ return {left:0, top:0, width:size[0], height:size[1]}; }
  getContext(){ return {measureText:t=>({width:6*String(t).length})}; }
}
// The app wires a <select> differently, so elements have the page's own tags.
const TAGS=Object.fromEntries([...read("body.html").matchAll(/<(\w+)[^>]*\sid="(\w+)"/g)].map(m=>[m[2],m[1]]));
const byId={}, element=id=>byId[id]||(byId[id]=new El(TAGS[id]||"div"));
const DATA={"countries-topo":"countries-110m.json", samples:"samples.json"};
for(const id in DATA) element(id).text=read("data", DATA[id]);
element("themeSelect").value="system";
const store={};
if(request.saved!==undefined) store["minimappr.state.v1"]=JSON.stringify(request.saved);

const context=vm.createContext({console, TextDecoder, URL, Blob, Uint8Array,
  document:{getElementById:element, querySelector:s=>element(s.replace(/^#/,"")), querySelectorAll:()=>[],
    createElement:t=>new El(t), createElementNS:(ns,t)=>new El(t), createTextNode:t=>({textContent:t}),
    addEventListener(){}, documentElement:new El("html"), body:new El("body")},
  localStorage:{getItem:k=>k in store ? store[k] : null, setItem:(k,v)=>{ store[k]=v; }, removeItem:k=>{ delete store[k]; }},
  matchMedia:()=>({matches:false, addEventListener(){}}), ResizeObserver:class { observe(){} },
  // Nothing runs later by itself: a test renders with renderNow().
  requestAnimationFrame:()=>1, cancelAnimationFrame(){}, setTimeout:()=>1, clearTimeout(){},
  alert(){}, confirm:()=>true, testSource:request.source, element,
  resize:(w,h)=>{ size[0]=w; size[1]=h; }});
context.window=context.self=context.globalThis=context;
for(const f of fs.readdirSync(path.join(HERE,"vendor")).sort((a,b)=>
  ["d3-array","d3-geo.","d3-geo-p","topojson"].findIndex(p=>a.startsWith(p))
  -["d3-array","d3-geo.","d3-geo-p","topojson"].findIndex(p=>b.startsWith(p))))
  vm.runInContext(read("vendor", f), context, {filename:f});
const app=fs.readdirSync(path.join(HERE,"app")).sort().map(f=>read("app", f)).join("");
const value=vm.runInContext('(()=>{"use strict";\n'+app+"\nreturn eval(testSource);\n})()", context, {filename:"app.js"});
process.stdout.write(JSON.stringify(value===undefined ? null : value));
