(() => {
const root=document.getElementById('sme-explorer');
if (!root) return;
async function finderFetch(url,options={}) {
  const response=await fetch(url,{...options,credentials:'same-origin',headers:{...options.headers,'X-CSRFToken':root.querySelector('[name=csrfmiddlewaretoken]').value}});
  if(response.redirected || response.status===401) throw new Error('Your session expired. Sign in again.');
  if(response.status===403) throw new Error('Your company administrator has not granted access to this action.');
  if(!response.headers.get('content-type')?.includes('application/json')) throw new Error('The service could not complete this request. Please try again.');
  return response;
}
'use strict';
const $=id=>document.getElementById(id);
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function lsGet(k){try{return localStorage.getItem('find-smes:'+root.dataset.preferenceScope+':'+k)}catch(e){return null}}
function lsSet(k,v){try{localStorage.setItem('find-smes:'+root.dataset.preferenceScope+':'+k,v)}catch(e){}}

// ---------- Map ----------
const map=L.map('map').setView([-28.5,24.5],6);
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',{attribution:'Tiles © Esri · Routes & search © OpenStreetMap contributors',maxZoom:19}).addTo(map);
const layer=L.layerGroup().addTo(map);        // local SMEs
const liveLayer=L.layerGroup().addTo(map);    // AfriGIS enriched
const nearbyLayer=L.layerGroup().addTo(map);  // SMEs inside alert radius
const routeLayer=L.layerGroup().addTo(map);   // route + destination
let nearbyResults=[],enriched=[];

// ---------- Shared helpers ----------
const MODES={
  walk :{label:'Walking',zoom:17,minMoveM:60, offRouteM:40,stepWarnM:25, arriveM:25,maximumAge:3000},
  drive:{label:'Driving',zoom:15,minMoveM:400,offRouteM:80,stepWarnM:200,arriveM:60,maximumAge:1000}
};
function distM(a,b){const R=6371008.8,r=Math.PI/180,dLat=(b.lat-a.lat)*r,dLon=(b.lon-a.lon)*r;
  const h=Math.sin(dLat/2)**2+Math.cos(a.lat*r)*Math.cos(b.lat*r)*Math.sin(dLon/2)**2;return 2*R*Math.asin(Math.sqrt(h))}
function fmtDist(m){return m<1000?Math.round(m/10)*10+' m':(m/1000).toFixed(m<10000?1:0)+' km'}
function sayDist(m){return m<1000?Math.round(m/10)*10+' metres':(m/1000).toFixed(1)+' kilometres'}
function fmtMin(min){min=Math.max(1,Math.round(min));return min<60?min+' min':Math.floor(min/60)+' h '+(min%60)+' min'}
// One colour per service (marker fill + legend dot).
const SVC_COLORS={'Accommodation':'#1c7ed6','Bars & Liquor':'#862e9c','Beauty & Wellness':'#e64980','Clothing & Retail':'#f76707',
  'Education & Childcare':'#fab005','Events & Venues':'#7048e8','Fitness & Sports':'#0ca678','Fuel & Automotive':'#495057',
  'Groceries & Supermarkets':'#2f9e44','Hardware, Building & Farm Supplies':'#a0522d','Health & Pharmacy':'#e03131',
  'Pets & Veterinary':'#66a80f','Professional & Financial Services':'#1864ab','Restaurants & Takeaways':'#f03e3e',
  'Tourism & Recreation':'#099268','Other':'#adb5bd'};
function svcColor(s){return SVC_COLORS[s]||'#868e96'}
function bizKey(b){return (b.name||'').toLowerCase()+'|'+b.latitude+'|'+b.longitude}
function popupHtml(r){
  let h='<b>'+esc(r.name)+'</b>';
  if(r.distance_km!=null)h+=' <small>· '+fmtDist(r.distance_km*1000)+' away</small>';
  if(r.location)h+='<p>'+esc(r.location)+'</p>';
  if(r.service||r.province){
    h+='<div>';if(r.service)h+='<span class="tag" style="background:'+svcColor(r.service)+'33">'+esc(r.service)+'</span>';
    if(r.province)h+='<span class="tag">'+esc(r.province)+'</span>';h+='</div>';
  }else if(r.services)h+='<p>'+esc(r.services)+'</p>';
  const tel=String(r.phone||'').replace(/[^\d+]/g,'');
  if(tel)h+='<a href="tel:'+tel+'">'+esc(r.phone)+'</a> ';
  if(/^https?:\/\/[^#\s]+$/.test(r.website||''))h+='<a target="_blank" rel="noopener" href="'+esc(r.website)+'">Website</a>';
  h+='<br><button class="go-here" data-lat="'+(+r.latitude)+'" data-lon="'+(+r.longitude)+'" data-name="'+esc(r.name)+'">🏁 Go here</button>';
  return h;
}

// ---------- Toasts & voice ----------
function toast(html,{ms=7000,onclick}={}){
  const box=$('toasts');while(box.children.length>=4)box.firstChild.remove();
  const t=document.createElement('div');t.className='toast';t.innerHTML=html;
  t.onclick=()=>{t.remove();onclick&&onclick()};box.appendChild(t);setTimeout(()=>t.remove(),ms);
}
let voiceOn=lsGet('voice')==='1';
function say(text){
  if(!voiceOn||!('speechSynthesis' in window))return;
  const u=new SpeechSynthesisUtterance(text);u.lang='en-ZA';speechSynthesis.speak(u);
}
function updateVoiceBtn(){$('btnVoice').textContent=voiceOn?'🔊 Voice on':'🔇 Voice off'}
$('btnVoice').onclick=()=>{voiceOn=!voiceOn;lsSet('voice',voiceOn?'1':'0');updateVoiceBtn();if(voiceOn)say('Voice guidance on')};

// ---------- Travel mode ----------
let mode=MODES[lsGet('mode')]?lsGet('mode'):'walk';
function renderMode(){document.querySelectorAll('.seg button').forEach(b=>b.classList.toggle('on',b.dataset.mode===mode))}
document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>{
  if(mode===b.dataset.mode)return;
  mode=b.dataset.mode;lsSet('mode',mode);renderMode();
  if(me){if(following)map.setView([me.lat,me.lon],MODES[mode].zoom);lastNearbyAt=null;maybeCheckNearby()}
  if(route&&me)requestRoute('mode');
  if(mode==='drive'&&!voiceOn)toast('🚗 Driving mode. Tip: turn on <b>Voice</b> so you don\'t need to look at the screen.');
});

// ---------- Live location ----------
let watchId=null,me=null,meMarker=null,accCircle=null,alertCircle=null;
let following=true,firstFix=true,followPausedUntil=0,wakeLock=null;
function setGps(msg,warn){const el=$('gpsStatus');el.textContent=msg;el.classList.toggle('warn',!!warn)}
function updateLiveBtn(){const on=watchId!==null;$('btnLive').classList.toggle('on',on);$('btnLive').textContent=on?'📍 Live location: on (tap to stop)':'📍 Live location: off'}
function meIcon(){return L.divIcon({className:'me-icon',iconSize:[22,22],iconAnchor:[11,11],html:'<div class="me-wrap"><div class="me-pulse"></div><div class="me-head"></div><div class="me-dot"></div></div>'})}
function alertKm(){const v=parseFloat($('alertKm').value);return Number.isFinite(v)?Math.min(50,Math.max(0.5,v)):5}

function startLive(){
  if(watchId!==null)return true;
  if(!('geolocation' in navigator)){setGps('This browser cannot share your location.',true);return false}
  if(!window.isSecureContext){setGps('Location only works over HTTPS (or http://localhost). See README → "Using it on your phone".',true);return false}
  setGps('Waiting for GPS…');
  watchId=navigator.geolocation.watchPosition(onPos,onPosErr,{enableHighAccuracy:true,maximumAge:MODES[mode].maximumAge,timeout:20000});
  following=true;requestWakeLock();updateLiveBtn();return true;
}
function stopLive(){
  if(watchId!==null)navigator.geolocation.clearWatch(watchId);
  watchId=null;me=null;firstFix=true;lastNearbyAt=null;alerted.clear();
  [meMarker,accCircle,alertCircle].forEach(l=>l&&map.removeLayer(l));meMarker=accCircle=alertCircle=null;
  nearbyLayer.clearLayers();nearMarkers.clear();
  $('nearList').innerHTML='<li class="small">Turn on live location to see SMEs around you.</li>';$('nearSummary').textContent='Nearby SMEs';
  if(wakeLock){wakeLock.release().catch(()=>{});wakeLock=null}
  $('recentre').style.display='none';updateLiveBtn();setGps('Live location off.');
}
$('btnLive').onclick=()=>watchId===null?startLive():stopLive();

function onPos(p){
  const c=p.coords;me={lat:c.latitude,lon:c.longitude,acc:c.accuracy,speed:c.speed,heading:c.heading};
  const ll=[me.lat,me.lon];
  if(!meMarker){
    meMarker=L.marker(ll,{icon:meIcon(),zIndexOffset:1000,keyboard:false}).bindTooltip('You are here').addTo(map);
    accCircle=L.circle(ll,{radius:me.acc,color:'#e03131',weight:1,fillOpacity:.08,interactive:false}).addTo(map);
    alertCircle=L.circle(ll,{radius:alertKm()*1000,color:'#e03131',weight:1.5,opacity:.6,dashArray:'6 8',fill:false,interactive:false}).addTo(map);
  }else{meMarker.setLatLng(ll);accCircle.setLatLng(ll).setRadius(me.acc);alertCircle.setLatLng(ll)}
  const head=meMarker.getElement()?.querySelector('.me-head');
  if(head){const moving=me.heading!=null&&!isNaN(me.heading)&&(me.speed||0)>1;head.style.display=moving?'block':'none';if(moving)head.style.transform='rotate('+me.heading+'deg)'}
  if(firstFix){firstFix=false;if(!route)map.setView(ll,MODES[mode].zoom)}
  else if(following&&Date.now()>followPausedUntil)map.panTo(ll,{animate:true,duration:.5});
  let s='±'+Math.round(me.acc)+' m';if(me.speed!=null&&!isNaN(me.speed))s+=' · '+Math.round(me.speed*3.6)+' km/h';
  setGps(s+' · '+MODES[mode].label,me.acc>150);
  maybeCheckNearby();
  if(dest&&!route&&!routeBusy)requestRoute();else updateGuidance();
}
function onPosErr(e){
  if(e.code===1){stopLive();setGps('Location permission denied. Allow location for this site in your browser settings, then try again.',true)}
  else if(e.code===2)setGps('Position unavailable. Move somewhere with a clearer view of the sky.',true);
  else setGps('Still waiting for GPS…',true);
}
async function requestWakeLock(){try{if('wakeLock' in navigator&&document.visibilityState==='visible')wakeLock=await navigator.wakeLock.request('screen')}catch(e){}}
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible'&&watchId!==null)requestWakeLock()});

map.on('dragstart',()=>{if(watchId!==null){following=false;$('recentre').style.display='block'}});
$('recentre').onclick=()=>{following=true;followPausedUntil=0;$('recentre').style.display='none';if(me)map.setView([me.lat,me.lon],Math.max(map.getZoom(),MODES[mode].zoom-1))};

// ---------- SMEs within the alert radius ----------
let lastNearbyAt=null,nearbyBusy=false;
const alerted=new Map(),nearMarkers=new Map();
function maybeCheckNearby(){
  if(!me||nearbyBusy)return;
  if(lastNearbyAt&&distM(lastNearbyAt,me)<MODES[mode].minMoveM)return;
  checkNearby();
}
async function checkNearby(){
  nearbyBusy=true;const at={lat:me.lat,lon:me.lon},km=alertKm();
  try{
    // Ask for a slightly bigger circle so SMEs at the edge don't flicker in and out (and re-alert).
    const r=await finderFetch(`/find-smes/api/nearby?lat=${at.lat}&lon=${at.lon}&radius_km=${Math.min(50,km*1.15)}&${filterQS()}`);
    const d=await r.json();if(!r.ok)throw Error(d.error||'request failed');
    lastNearbyAt=at;
    const all=d.businesses||[],inRange=all.filter(b=>b.distance_km<=km);
    const keep=new Set(all.map(bizKey));for(const k of [...alerted.keys()])if(!keep.has(k))alerted.delete(k);
    const fresh=inRange.filter(b=>!alerted.has(bizKey(b)));fresh.forEach(b=>alerted.set(bizKey(b),true));
    drawNearby(inRange,km);announce(fresh,km);
  }catch(e){setGps('Could not check nearby SMEs: '+e.message,true)}
  finally{nearbyBusy=false}
}
function drawNearby(list,km){
  nearbyLayer.clearLayers();nearMarkers.clear();
  for(const b of list){
    const m=L.circleMarker([+b.latitude,+b.longitude],{radius:11,color:'#2b8a3e',weight:3,fillColor:'#51cf66',fillOpacity:.35}).bindPopup(popupHtml(b)).addTo(nearbyLayer);
    nearMarkers.set(bizKey(b),m);
  }
  $('nearSummary').textContent=`Nearby SMEs (${list.length} within ${km} km)`;
  const ul=$('nearList');ul.innerHTML='';
  if(!list.length){ul.innerHTML=`<li class="small">No ${filtersActive()?'SMEs matching your filters':'SMEs in your data'} within ${km} km yet.</li>`;return}
  for(const b of list){
    const li=document.createElement('li'),btn=document.createElement('button');
    btn.innerHTML='<b>'+esc(b.name)+'</b> · '+fmtDist(b.distance_km*1000)+'<br><span class="sub">'+esc((b.services||'').split('|')[0])+'</span>';
    btn.onclick=()=>focusBiz(b);li.appendChild(btn);ul.appendChild(li);
  }
}
function announce(fresh,km){
  if(!fresh.length)return;
  if(navigator.vibrate)navigator.vibrate(200);
  if(fresh.length<=3){
    for(const b of fresh)toast('📍 <b>'+esc(b.name)+'</b> · '+fmtDist(b.distance_km*1000)+'<br><small>'+esc((b.services||'').split('|')[0])+'</small>',{onclick:()=>focusBiz(b)});
    say(fresh.map(b=>b.name+', '+sayDist(b.distance_km*1000)).join('. '));
  }else{
    const n=fresh[0];
    toast(`📍 <b>${fresh.length} SMEs</b> within ${km} km<br><small>Nearest: ${esc(n.name)} · ${fmtDist(n.distance_km*1000)} — tap to see the list</small>`,{onclick:()=>{$('nearDetails').open=true;$('ctrl').classList.remove('collapsed')}});
    say(`${fresh.length} businesses within ${km} kilometres. Nearest, ${n.name}, ${sayDist(n.distance_km*1000)}.`);
  }
}
function focusBiz(b){
  following=false;if(watchId!==null)$('recentre').style.display='block';
  map.setView([+b.latitude,+b.longitude],Math.max(map.getZoom(),16));
  const m=nearMarkers.get(bizKey(b));if(m)m.openPopup();else L.popup().setLatLng([+b.latitude,+b.longitude]).setContent(popupHtml(b)).openOn(map);
}
$('alertKm').onchange=()=>{$('alertKm').value=alertKm();if(alertCircle)alertCircle.setRadius(alertKm()*1000);alerted.clear();lastNearbyAt=null;maybeCheckNearby()};

// ---------- Destination ----------
let dest=null,destMarker=null,pickingOnMap=false;
$('btnDest').onclick=()=>{const box=$('destBox');box.hidden=!box.hidden;if(!box.hidden)$('destQ').focus()};
$('destQ').addEventListener('keydown',e=>{if(e.key==='Enter')searchDest()});
$('destGo').onclick=searchDest;
async function searchDest(){
  const q=$('destQ').value.trim(),ul=$('destResults');
  if(q.length<3){ul.innerHTML='<li class="small">Type at least 3 characters.</li>';return}
  ul.innerHTML='<li class="small">Searching…</li>';$('destGo').disabled=true;
  try{
    const r=await finderFetch('/find-smes/api/geocode?q='+encodeURIComponent(q));const d=await r.json();if(!r.ok)throw Error(d.error||'Search failed');
    ul.innerHTML='';
    if(!d.results.length){ul.innerHTML='<li class="small">Nothing found. Try adding the suburb or town, or tap the map.</li>';return}
    for(const p of d.results){
      const li=document.createElement('li'),b=document.createElement('button');
      b.innerHTML='<b>'+esc(p.name)+'</b> <span class="sub">'+esc(p.source)+'</span><br><span class="sub">'+esc(p.address)+'</span>';
      b.onclick=()=>setDestination(p.lat,p.lon,p.name);li.appendChild(b);ul.appendChild(li);
    }
  }catch(e){ul.innerHTML='<li class="small warn">'+esc(e.message)+'</li>'}
  finally{$('destGo').disabled=false}
}
$('destTap').onclick=()=>{
  pickingOnMap=true;$('map').classList.add('picking');
  if(innerWidth<=700)$('ctrl').classList.add('collapsed');
  toast('📌 Tap the map where you want to go.');
};
map.on('click',e=>{
  if(!pickingOnMap)return;pickingOnMap=false;$('map').classList.remove('picking');$('ctrl').classList.remove('collapsed');
  setDestination(e.latlng.lat,e.latlng.lng,'Dropped pin');
});
document.addEventListener('click',e=>{
  const b=e.target.closest('.go-here');if(!b)return;
  map.closePopup();setDestination(+b.dataset.lat,+b.dataset.lon,b.dataset.name);
});
function setDestination(lat,lon,name){
  if(me&&distM(me,{lat,lon})<=MODES[mode].arriveM){toast('📍 You are already at <b>'+esc(name)+'</b>.');$('destBox').hidden=true;return}
  dest={lat,lon,name};
  if(destMarker)routeLayer.removeLayer(destMarker);
  routeLayer.eachLayer(l=>routeLayer.removeLayer(l));route=null;routeLine=null;
  destMarker=L.marker([lat,lon],{icon:L.divIcon({className:'dest-icon',html:'🏁',iconSize:[30,30],iconAnchor:[6,28]})}).bindTooltip(esc(name)).addTo(routeLayer);
  $('destBox').hidden=true;$('btnDest').classList.add('on');$('btnDest').textContent='🏁 To: '+name+' (change)';
  $('routeBox').hidden=false;$('routeSummary').textContent='';$('nextStep').hidden=true;$('steps').innerHTML='';
  if(watchId===null&&!startLive()){setRouteMsg('Turn on Live location to plan a route from where you are.',true);return}
  if(me)requestRoute();else setRouteMsg('Waiting for your live location to plan the route…');
}

// ---------- Route & guidance ----------
let route=null,routeLine=null,routeBusy=false,lastRouteAt=0;
function setRouteMsg(m,warn){const el=$('routeMsg');el.textContent=m||'';el.classList.toggle('warn',!!warn)}
async function requestRoute(reason){
  if(!me||!dest||routeBusy)return;
  routeBusy=true;lastRouteAt=Date.now();
  setRouteMsg(reason==='reroute'?'Off route — finding a new way…':'Planning '+MODES[mode].label.toLowerCase()+' route…');
  try{
    const qs=new URLSearchParams({from_lat:me.lat,from_lon:me.lon,to_lat:dest.lat,to_lon:dest.lon,mode});
    const r=await finderFetch('/find-smes/api/route?'+qs);const d=await r.json();if(!r.ok)throw Error(d.error||'Routing failed');
    buildRoute(d);setRouteMsg('');
    if(reason==='reroute')say('Rerouting.');
    else{
      map.fitBounds(routeLine.getBounds(),{padding:[50,50]});followPausedUntil=Date.now()+5000;
      say(`Route ready. ${sayDist(d.distance_km*1000)}, about ${fmtMin(d.duration_min).replace('min','minutes').replace(' h ',' hours ')}.`);
    }
  }catch(e){setRouteMsg('⚠️ '+e.message,true)}
  finally{routeBusy=false}
}
function buildRoute(d){
  const coords=d.coords.map(c=>({lat:c[0],lon:c[1]})),cum=[0];
  for(let i=1;i<coords.length;i++)cum.push(cum[i-1]+distM(coords[i-1],coords[i]));
  let from=0;
  const steps=d.steps.map(s=>{let best=from,bd=Infinity;for(let i=from;i<coords.length;i++){const dd=distM(coords[i],s);if(dd<bd){bd=dd;best=i}if(dd<1)break}from=best;return{...s,idx:best,announced:false}});
  route={coords,cum,total:cum[cum.length-1]||1,duration:d.duration_min,steps,searchFrom:0};
  if(routeLine)routeLayer.removeLayer(routeLine);
  routeLine=L.polyline(d.coords,{color:'#1c7ed6',weight:6,opacity:.85}).addTo(routeLayer);
  $('steps').innerHTML=steps.map(s=>'<li>'+esc(s.text)+(s.distance_km?' <span class="sub">('+fmtDist(s.distance_km*1000)+')</span>':'')+'</li>').join('');
  $('routeProvider').textContent='Route by '+d.provider+'. Always obey road signs and traffic rules.';
  updateGuidance();
}
// Snap the live position to the nearest route segment (local flat projection is fine at these distances).
function locate(){
  const c=route.coords,k=Math.cos(me.lat*Math.PI/180)*111320,K=110540;
  let best={i:0,t:0,d:Infinity};
  for(let i=Math.max(0,route.searchFrom-20);i<c.length-1;i++){
    const ax=(c[i].lon-me.lon)*k,ay=(c[i].lat-me.lat)*K,bx=(c[i+1].lon-me.lon)*k,by=(c[i+1].lat-me.lat)*K;
    const dx=bx-ax,dy=by-ay,L2=dx*dx+dy*dy;let t=L2?-(ax*dx+ay*dy)/L2:0;t=Math.max(0,Math.min(1,t));
    const px=ax+t*dx,py=ay+t*dy,d=Math.hypot(px,py);if(d<best.d)best={i,t,d};
  }
  route.searchFrom=best.i;return best;
}
function updateGuidance(){
  if(!route||!me||!dest)return;
  const M=MODES[mode];
  if(distM(me,dest)<=M.arriveM){
    toast('🏁 You have arrived at <b>'+esc(dest.name)+'</b>',{ms:10000});say('You have arrived at '+dest.name);clearRoute();return;
  }
  const pos=locate();
  if(pos.d>M.offRouteM&&Date.now()-lastRouteAt>15000){requestRoute('reroute');return}
  const c=route.coords,a=c[pos.i],b=c[pos.i+1]||a;
  const snapped=[a.lat+(b.lat-a.lat)*pos.t,a.lon+(b.lon-a.lon)*pos.t];
  routeLine.setLatLngs([snapped,...c.slice(pos.i+1).map(p=>[p.lat,p.lon])]); // only the part still ahead
  const done=route.cum[pos.i]+(route.cum[pos.i+1]-route.cum[pos.i]||0)*pos.t;
  const left=Math.max(0,route.total-done),mins=route.duration*left/route.total;
  const eta=new Date(Date.now()+mins*60000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
  $('routeSummary').textContent=`${fmtDist(left)} · ${fmtMin(mins)} · arrive ${eta}`;
  const next=route.steps.find(s=>s.idx>pos.i);
  if(next){
    const dn=distM(me,next);$('nextStep').hidden=false;$('nextStep').textContent=`In ${fmtDist(dn)}: ${next.text}`;
    if(dn<=M.stepWarnM&&!next.announced){next.announced=true;say(next.text)}
  }else $('nextStep').hidden=true;
}
function clearRoute(){
  dest=null;route=null;routeLine=null;destMarker=null;routeLayer.clearLayers();
  $('routeBox').hidden=true;$('btnDest').classList.remove('on');$('btnDest').textContent='🏁 Choose destination';$('destResults').innerHTML='';
}
$('clearRoute').onclick=clearRoute;

// ---------- Panel & header ----------
$('collapse').onclick=()=>{const c=$('ctrl').classList.toggle('collapsed');$('collapse').textContent=c?'+':'–'};
$('toolsToggle').onclick=()=>$('tools').classList.toggle('open');
renderMode();updateVoiceBtn();

// ---------- Existing features: local CSV, upload, AfriGIS ----------
// ---------- SME markers & filters ----------
// Thousands of SMEs: draw them as small coloured circles on one canvas (much faster than pin icons).
const smeRenderer=L.canvas({padding:.5});
let filterMeta=null,loadSeq=0;
const sel={prov:new Set(JSON.parse(lsGet('fProv')||'[]')),svc:new Set(JSON.parse(lsGet('fSvc')||'[]'))};
function filtersActive(){return sel.prov.size>0||sel.svc.size>0}
function filterQS(){
  const qs=new URLSearchParams();sel.prov.forEach(p=>qs.append('province',p));sel.svc.forEach(s=>qs.append('service',s));return qs.toString();
}
function saveFilters(){lsSet('fProv',JSON.stringify([...sel.prov]));lsSet('fSvc',JSON.stringify([...sel.svc]))}
function countFor(provs,svcs){ // SMEs matching a province set × service set (empty set = all)
  let n=0;for(const[p,m]of Object.entries(filterMeta.counts)){if(provs.size&&!provs.has(p))continue;
    for(const[s,c]of Object.entries(m))if(!svcs.size||svcs.has(s))n+=c}return n;
}
function renderFilters(){
  if(!filterMeta)return;
  const pl=$('provList'),sl=$('svcList');pl.innerHTML='';sl.innerHTML='';
  for(const p of filterMeta.provinces){
    const n=countFor(new Set([p]),sel.svc),l=document.createElement('label');l.className=n?'':'zero';
    l.innerHTML=`<input type="checkbox" ${sel.prov.has(p)?'checked':''}> ${esc(p)}<span class="n">${n}</span>`;
    l.querySelector('input').onchange=e=>{e.target.checked?sel.prov.add(p):sel.prov.delete(p);filtersChanged(true)};pl.appendChild(l);
  }
  for(const s of filterMeta.services){
    const n=countFor(sel.prov,new Set([s])),l=document.createElement('label');l.className=n?'':'zero';
    l.innerHTML=`<input type="checkbox" ${sel.svc.has(s)?'checked':''}><span class="dot" style="background:${svcColor(s)}"></span>${esc(s)}<span class="n">${n}</span>`;
    l.querySelector('input').onchange=e=>{e.target.checked?sel.svc.add(s):sel.svc.delete(s);filtersChanged(false)};sl.appendChild(l);
  }
  const np=sel.prov.size,ns=sel.svc.size;
  $('btnFilter').textContent='🗂️ Filter SMEs: '+(!np&&!ns?'all':[np?(np===1?[...sel.prov][0]:np+' provinces'):'all provinces',ns?(ns===1?[...sel.svc][0]:ns+' services'):'all services'].join(' · '));
  $('btnFilter').classList.toggle('on',np>0||ns>0);
}
let filterTimer=null;
function filtersChanged(provinceChanged){
  saveFilters();renderFilters();clearTimeout(filterTimer);
  filterTimer=setTimeout(()=>{load({fit:provinceChanged&&watchId===null});alerted.clear();lastNearbyAt=null;maybeCheckNearby()},250);
}
$('btnFilter').onclick=()=>{const b=$('filterBox');b.hidden=!b.hidden};
document.querySelectorAll('[data-all],[data-none]').forEach(b=>b.onclick=()=>{
  const k=b.dataset.all||b.dataset.none,list=k==='prov'?filterMeta.provinces:filterMeta.services;
  sel[k].clear();if(b.dataset.all)list.forEach(x=>sel[k].add(x));filtersChanged(k==='prov');
});
async function loadFilters(){
  try{
    const r=await finderFetch('/find-smes/api/filters');filterMeta=await r.json();
    // Forget saved choices that are no longer in the data.
    for(const k of ['prov','svc'])for(const v of [...sel[k]])if(!(k==='prov'?filterMeta.provinces:filterMeta.services).includes(v))sel[k].delete(v);
    renderFilters();
  }catch(e){$('btnFilter').textContent='🗂️ Filters unavailable'}
}
async function load({fit=false}={}){
  const seq=++loadSeq,q=$('search').value.trim();$('info').textContent='Loading SMEs…';
  const qs=filterQS()+(q?'&q='+encodeURIComponent(q):'');
  try{
    const res=await finderFetch('/find-smes/api/businesses?'+qs);const data=await res.json();if(seq!==loadSeq)return;
    layer.clearLayers();const pts=[];
    for(const r of data.businesses){
      const ll=[+r.latitude,+r.longitude];pts.push(ll);
      L.circleMarker(ll,{renderer:smeRenderer,radius:6,weight:1.5,color:'#fff',fillColor:svcColor(r.service),fillOpacity:.9})
        .bindPopup(()=>popupHtml(r)).bindTooltip(esc(r.name),{direction:'top',offset:[0,-4]}).addTo(layer);
    }
    const total=filterMeta?filterMeta.total:data.count,shown=data.businesses.length;
    let msg=`Showing ${shown.toLocaleString()} of ${total.toLocaleString()} SMEs`;
    if(filtersActive()||q)msg+=' matching '+[sel.prov.size?[...sel.prov].join(', '):'',sel.svc.size?[...sel.svc].join(', '):'',q?'"'+q+'"':''].filter(Boolean).join(' · ');
    if(data.count>shown)msg+=` (limit ${data.limit.toLocaleString()} — raise MAX_SMES to show all ${data.count.toLocaleString()})`;
    $('info').textContent=msg+'.';
    if((fit||q)&&pts.length)map.fitBounds(pts,{padding:[30,30],maxZoom:14});
  }catch(e){if(seq===loadSeq)$('info').textContent='Could not load SMEs: '+e.message}
}
async function upload(){
  const f=$('file').files[0];if(!f)return alert('Choose a CSV file');
  const fd=new FormData();fd.append('file',f);const r=await finderFetch('/find-smes/api/upload',{method:'POST',body:fd});
  const d=await r.json();alert(d.error?'Import failed: '+d.error:`Added ${d.added} SMEs (${d.rejected} rows skipped). Total now ${d.total}.`);
  await loadFilters();load();lastNearbyAt=null;maybeCheckNearby();
}
async function afrigis(){
  const c=map.getCenter();const radius=Number($('radius').value);$('info').textContent='Querying AfriGIS…';
  try{
    const r=await finderFetch(`/find-smes/api/afrigis/nearby?lat=${c.lat}&lon=${c.lng}&radius=${radius}`);const d=await r.json();
    if(!r.ok)throw Error(d.error||'Request failed');
    nearbyResults=d.businesses||[];enriched=[];liveLayer.clearLayers();
    $('info').textContent=`AfriGIS found ${nearbyResults.length} company summaries. Click Enrich to retrieve addresses and map them. No automatic bulk calls.`;
  }catch(e){$('info').textContent=e.message}
}
async function enrich(){
  if(!nearbyResults.length)return alert('Search nearby first');
  if(!confirm(`Fetch details for up to ${Math.min(nearbyResults.length,20)} companies? Each requires a separate provider request and may be billable.`))return;
  enriched=[];liveLayer.clearLayers();const batch=nearbyResults.slice(0,20);
  for(let i=0;i<batch.length;i++){
    const reg=batch[i].registration_number;if(!reg)continue;
    try{
      const r=await finderFetch('/find-smes/api/afrigis/details?registration_number='+encodeURIComponent(reg));const d=await r.json();
      if(r.ok)for(const b of d.businesses||[]){
        enriched.push(b);
        if(b.latitude!=null&&b.longitude!=null&&Number.isFinite(+b.latitude)&&Number.isFinite(+b.longitude))
          L.circleMarker([+b.latitude,+b.longitude],{radius:7,color:'#d9480f',fillOpacity:.85}).bindPopup(popupHtml({...b,location:b.address})+'<br><small>'+esc(b.confidence)+'</small>').addTo(liveLayer);
      }
    }catch(e){}
    $('info').textContent=`Enriched ${i+1}/${batch.length}; ${enriched.filter(x=>x.latitude!=null&&x.longitude!=null).length} mapped.`;
  }
}
function exportLive(){
  if(!enriched.length)return alert('Enrich results first');
  const cols=['name','registration_number','status','enterprise_type','services','address','latitude','longitude','confidence','source'];
  const quote=v=>'"'+String(v??'').replace(/"/g,'""')+'"';
  const csv=[cols.join(','),...enriched.map(r=>cols.map(k=>quote(r[k])).join(','))].join('\r\n');
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));a.download='afrigis_enriched.csv';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
$('search').addEventListener('keydown',e=>{if(e.key==='Enter')load()});
loadFilters().then(()=>load());

window.FindSMEs={load,upload,afrigis,enrich,exportLive};
if(location.hash==='#csv-import')$('tools').classList.add('open');
})();
