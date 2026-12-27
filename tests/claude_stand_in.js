// A stand-in for the artifact host's window.claude, put before the trip site page's script
// in the browser tests' copies only. Without a mode in the address (?mode=...) there is no
// window.claude. The modes:
//   write        every call answers; the other modes are this one with a change
//   cannull      can() answers null
//   nowrite      can() answers false
//   refused      a write is refused at once; slowrefused: after 0.8 s
//   optrefused   a write shows in the snapshots at once, as the host's own writes do, and is
//                refused and taken back 0.8 s later
//   slow         a write takes 0.8 s
//   signedout    no user id
//   nulluse      use() resolves null
//   voted        this reader voted already, and the first votes snapshot comes 1.5 s late;
//                votedheld: no votes snapshot ever comes
//   cached       every read is one the database has not confirmed (fromCache), with stored
//                documents in it; cachedempty: with none. The page's 10 s timers take 0.3 s.
// window.__onget, when set, runs before each get() answers, and may throw. window.__leases holds
// the leases, path to {holder,until}; window.__nolease makes acquire() fail, and
// window.__leasemakes makes a granted one create the document, empty (the docs do not say).
// window.__emit() sends every listener a fresh snapshot, as a change on another device would;
// window.__cached turns fromCache on or off; window.__fail('votes') ends that collection's
// listeners with an error.
(()=>{
const mode=new URLSearchParams(location.search).get('mode');if(!mode)return;
// One note and one set of votes by someone else; one of those votes is for an option that is
// not on the page, one for a vote that is not on the page.
const store=window.__store={'notes/otra':{items:[{id:'o1',stop:'viaje',kind:'Nota',text:'Nota guardada por otra persona',at:'2027-01-01T00:00:00Z'}]},
 'votes/otra':{items:{'alojamiento-lisboa':{choice:'miradouro'},'ir-a-sintra':{choice:'no-existe'},'otra-votacion':{choice:'x'}}}};
if(mode.startsWith('voted'))store['votes/yo']={items:{'alojamiento-lisboa':{choice:'graca',comment:''}}};
window.__cached=mode.startsWith('cached');
if(window.__cached){const timer=window.setTimeout;window.setTimeout=(f,ms,...a)=>timer(f,ms===10000?300:ms,...a)}
let listeners=[];window.__writes=0;
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const error=code=>Object.assign(new Error(code),{code});
const snap=name=>{const docs=mode==='cachedempty'&&window.__cached?[]:Object.entries(store).filter(([p])=>p.split('/')[0]===name);
 return{metadata:{fromCache:window.__cached},empty:!docs.length,docs:docs.map(([p,d])=>({id:p.split('/')[1],exists:true,data:()=>structuredClone(d)}))}};
const emit=window.__emit=()=>listeners.forEach(l=>l.next(snap(l.name)));
window.__fail=name=>{const dead=listeners.filter(l=>l.name===name);listeners=listeners.filter(l=>l.name!==name);dead.forEach(l=>l.error(error('revoked')))};
// As the host's update: objects merge at any depth, anything else replaces the field.
const plain=x=>!!x&&typeof x==='object'&&!Array.isArray(x);
const merge=(a,b)=>{const out={...a};for(const[k,v]of Object.entries(b))out[k]=plain(v)&&plain(out[k])?merge(out[k],v):v;return out};
const write=async(p,make)=>{
 if(mode==='optrefused'){const was=store[p];store[p]=make();emit();await wait(800);if(was)store[p]=was;else delete store[p];setTimeout(emit,50);throw error('unavailable')}
 if(mode.startsWith('slow'))await wait(800);if(mode.endsWith('refused'))throw error('invalid_argument');
 store[p]=make();window.__writes++;window.__lastPath=p;setTimeout(emit,0)};
window.__leases={};
const acquire=async(p,{holder,ttlMs=30000})=>{if(window.__nolease)throw error('capability_removed');
 const held=window.__leases[p];if(held&&held.holder!==holder&&held.until>Date.now())return{acquired:false,expiresAt:new Date(held.until).toISOString()};
 window.__leases[p]={holder,until:Date.now()+ttlMs};if(window.__leasemakes&&!(p in store)){store[p]={};setTimeout(emit,0)}return{acquired:true,holder}};
const db={doc:p=>({acquire:o=>acquire(p,o),get:async()=>(window.__onget&&await window.__onget(p),{metadata:{fromCache:window.__cached},exists:p in store,data:()=>store[p]?structuredClone(store[p]):undefined}),
 set:v=>write(p,()=>structuredClone(v)),
 update:v=>write(p,()=>{if(!(p in store))throw error('invalid_argument');return merge(store[p],structuredClone(v))})}),
 collection:name=>({onSnapshot:(next,error=()=>{})=>{if(mode==='votedheld'&&name==='votes')return()=>{};listeners.push({name,next,error});setTimeout(()=>next(snap(name)),mode==='voted'&&name==='votes'?1500:0);return()=>{}}})};
const user={id:async()=>mode==='signedout'?null:'yo',can:async()=>mode==='cannull'?null:mode!=='nowrite',
 profiles:async ids=>Object.fromEntries(ids.map(i=>[i,{name:i==='otra'?'Otra persona':'Yo'}]))};
window.claude={use:async what=>mode==='nulluse'?null:what==='db'?db:user};
})();
