// A stand-in for the artifact host's window.claude, put before the trip site page's script
// in the browser tests' copies only. Its mode comes from the address (?mode=...): write,
// cannull (can() answers null), refused (writes refused), signedout (no user id), nulluse
// (use() resolves null). Without a mode there is no window.claude.
(()=>{
const mode=new URLSearchParams(location.search).get('mode');if(!mode)return;
// One note and one set of votes by someone else; one of those votes is for an option that is
// not on the page, one for a vote that is not on the page.
const store=window.__store={'notes/otra':{items:[{id:'o1',stop:'viaje',kind:'Nota',text:'Nota guardada por otra persona',at:'2027-01-01T00:00:00Z'}]},
 'votes/otra':{items:{'alojamiento-lisboa':{choice:'miradouro'},'ir-a-sintra':{choice:'no-existe'},'otra-votacion':{choice:'x'}}}};
const listeners=[];window.__writes=0;
const snap=name=>{const docs=Object.entries(store).filter(([p])=>p.split('/')[0]===name);
 return{metadata:{fromCache:false},empty:!docs.length,docs:docs.map(([p,d])=>({id:p.split('/')[1],data:()=>structuredClone(d)}))}};
const emit=()=>listeners.forEach(([name,f])=>f(snap(name)));
const db={doc:p=>({get:async()=>({metadata:{fromCache:false},data:()=>store[p]?structuredClone(store[p]):undefined}),
 set:async v=>{if(mode==='refused'){const e=new Error('refused');e.code='invalid_argument';throw e}
  window.__writes++;window.__lastPath=p;store[p]=structuredClone(v);setTimeout(emit,0)}}),
 collection:name=>({onSnapshot:(f)=>{listeners.push([name,f]);setTimeout(()=>f(snap(name)),0);return()=>{}}})};
const user={id:async()=>mode==='signedout'?null:'yo',can:async()=>mode==='cannull'?null:true,
 profiles:async ids=>Object.fromEntries(ids.map(i=>[i,{name:i==='otra'?'Otra persona':'Yo'}]))};
window.claude={use:async what=>mode==='nulluse'?null:what==='db'?db:user};
})();
