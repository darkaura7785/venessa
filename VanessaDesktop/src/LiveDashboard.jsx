import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { Activity, ArrowDown, ArrowUp, Cloud, Globe2, Lock, Moon, Pause, Play, RefreshCw, Volume2, VolumeX, X } from 'lucide-react';
import SpotlightCard from './SpotlightCard.jsx';

const api = () => window.vanessaDesktop;
const bytes = n => { let v=Number(n)||0, i=0; const units=['B','KB','MB','GB','TB']; while(v>=1024&&i<units.length-1){v/=1024;i++;} return `${v.toFixed(i?1:0)} ${units[i]}`; };
const condition = code => ({0:'Clear sky',1:'Mainly clear',2:'Partly cloudy',3:'Overcast',45:'Fog',48:'Rime fog',51:'Light drizzle',53:'Drizzle',55:'Heavy drizzle',61:'Light rain',63:'Rain',65:'Heavy rain',71:'Light snow',73:'Snow',75:'Heavy snow',80:'Rain showers',81:'Rain showers',82:'Heavy showers',95:'Thunderstorm',96:'Thunderstorm with hail',99:'Severe thunderstorm'}[code]||'Variable conditions');

function Globe({ place, point }) {
  const host=useRef(null);
  useEffect(()=>{
    if(!host.current)return;
    const scene=new THREE.Scene(), camera=new THREE.PerspectiveCamera(42,1,.1,100); camera.position.z=3.35;
    const renderer=new THREE.WebGLRenderer({alpha:true,antialias:true}); renderer.setPixelRatio(Math.min(devicePixelRatio||1,2)); host.current.appendChild(renderer.domElement);
    const group=new THREE.Group(); scene.add(group);
    let geo=new THREE.BufferGeometry();
    const dotMaterial=new THREE.PointsMaterial({color:0xa6dff2,size:.013,transparent:true,opacity:.9});
    const dots=new THREE.Points(geo,dotMaterial); group.add(dots);
    const contains=(ring,lon,lat)=>{let inside=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const [xi,yi]=ring[i],[xj,yj]=ring[j];if((yi>lat)!==(yj>lat)&&lon<(xj-xi)*(lat-yi)/(yj-yi)+xi)inside=!inside;}return inside;};
    fetch(new URL('world-land.json',window.location.href)).then(r=>{if(!r.ok)throw Error('land map unavailable');return r.json();}).then(world=>{
      const features=world.features||[];const positions=[];
      for(let lat=-84;lat<=84;lat+=2.5)for(let lon=-180;lon<180;lon+=2.5){
        const land=features.some(f=>{const g=f.geometry;if(g.type==='Polygon')return contains(g.coordinates[0],lon,lat)&&!g.coordinates.slice(1).some(h=>contains(h,lon,lat));if(g.type==='MultiPolygon')return g.coordinates.some(p=>contains(p[0],lon,lat)&&!p.slice(1).some(h=>contains(h,lon,lat)));return false;});
        if(land){const p=new THREE.Vector3().setFromSphericalCoords(1,THREE.MathUtils.degToRad(90-lat),THREE.MathUtils.degToRad(lon));positions.push(p.x,p.y,p.z);}
      }
      if(!host.current)return;geo.dispose();geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));dots.geometry=geo;
    }).catch(()=>{});
    const wire=new THREE.Mesh(new THREE.SphereGeometry(.985,18,14),new THREE.MeshBasicMaterial({color:0x4484a0,wireframe:true,transparent:true,opacity:.14})); group.add(wire);
    let marker, targetQuaternion=null;
    if(point){const v=new THREE.Vector3().setFromSphericalCoords(1,THREE.MathUtils.degToRad(90-point.latitude),THREE.MathUtils.degToRad(point.longitude));marker=new THREE.Group();marker.position.copy(v.clone().multiplyScalar(1.006));marker.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),v.clone().normalize());const stem=new THREE.Mesh(new THREE.ConeGeometry(.032,.19,14),new THREE.MeshBasicMaterial({color:0xff1e35}));stem.rotation.z=Math.PI;stem.position.y=.095;const head=new THREE.Mesh(new THREE.SphereGeometry(.048,16,16),new THREE.MeshBasicMaterial({color:0xff1e35}));head.position.y=.23;marker.add(stem,head);group.add(marker);targetQuaternion=new THREE.Quaternion().setFromUnitVectors(v.clone().normalize(),new THREE.Vector3(0,0,1));}
    const resize=()=>{const w=host.current?.clientWidth||420,h=host.current?.clientHeight||420;renderer.setSize(w,h);camera.aspect=w/h;camera.updateProjectionMatrix();}; resize(); const ro=new ResizeObserver(resize);ro.observe(host.current);
    let frame,zoomed=false;const animate=()=>{if(targetQuaternion&&!zoomed){group.quaternion.slerp(targetQuaternion,.035);camera.position.z+=(2.65-camera.position.z)*.035;if(group.quaternion.angleTo(targetQuaternion)<.012&&Math.abs(camera.position.z-2.65)<.025)zoomed=true;}else group.rotateY(.0015);renderer.render(scene,camera);frame=requestAnimationFrame(animate);};animate();
    return()=>{cancelAnimationFrame(frame);ro.disconnect();geo.dispose();dotMaterial.dispose();wire.geometry.dispose();wire.material.dispose();if(marker)marker.traverse(object=>{if(!object.isMesh)return;object.geometry.dispose();const materials=Array.isArray(object.material)?object.material:[object.material];materials.forEach(material=>material.dispose());});renderer.dispose();renderer.domElement.remove();};
  },[point?.latitude,point?.longitude]);
  return <div className="ld-globe-wrap"><div className="ld-globe" ref={host}/><div className="ld-place-label">{point?`${place} · ${point.latitude.toFixed(3)}, ${point.longitude.toFixed(3)}`:'WORLDWIDE PLACE INDEX'}</div></div>;
}

export default function LiveDashboard({ request, onClose }) {
  const [place,setPlace]=useState(request?.place||''); const [draft,setDraft]=useState(request?.place||''); const [geo,setGeo]=useState(null); const [weather,setWeather]=useState(null); const [stories,setStories]=useState([]); const [telemetry,setTelemetry]=useState(null); const [error,setError]=useState(''); const [busy,setBusy]=useState(false); const [radio,setRadio]=useState({});
  const mode=request?.mode||'weather';
  useEffect(()=>{setPlace(request?.place||'');setDraft(request?.place||'');setGeo(null);setWeather(null);setStories([]);setError('');},[request?.timestamp,request?.mode]);
  useEffect(()=>{if(mode!=='system')return;let live=true,timer;const tick=async()=>{try{const d=await api()?.dashboard('status');if(live&&d?.error)setError(d.error);else if(live){setTelemetry(d);setError('');}}catch(e){if(live)setError(String(e));}finally{if(live)timer=setTimeout(tick,1600);}};tick();return()=>{live=false;clearTimeout(timer);};},[mode]);
  const loadPlace=async value=>{const name=value.trim();if(!name)return;setBusy(true);setError('');setPlace(name);try{const g=await api()?.dashboard('geocode',{place:name});if(!g||g.error)throw new Error(g?.error||'Place lookup failed');setGeo(g);if(mode==='weather'){const w=await api()?.dashboard('weather',{place:name});if(w?.error)throw new Error(w.error);setWeather(w.forecast);}else{const n=await api()?.dashboard('news',{place:name});if(n?.error)throw new Error(n.error);setStories(n.stories||[]);}}catch(e){setError(e.message||'Could not load this place.');}finally{setBusy(false);}};
  useEffect(()=>{if(request?.place)loadPlace(request.place);},[request?.timestamp]);
  useEffect(()=>{
    let text='';
    if(mode==='weather'&&weather&&geo) text=`Weather for ${geo.name}: ${Math.round(current.temperature_2m??0)} degrees. Feels like ${current.apparent_temperature} degrees, humidity ${current.relative_humidity_2m} percent, wind ${current.wind_speed_10m} kilometers per hour.`;
    if(mode==='news'&&stories.length&&geo) text=`Top news for ${geo.name}. `+stories.slice(0,3).map((s,i)=>`Story ${i+1}: ${s.title}, from ${s.source}.`).join(' ');
    if(text&&window.speechSynthesis){window.speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text);u.rate=.96;u.onstart=()=>api()?.set_speech_output_active(true);u.onend=()=>api()?.set_speech_output_active(false);u.onerror=()=>api()?.set_speech_output_active(false);window.speechSynthesis.speak(u);}
  },[mode,weather,stories,geo]);
  useEffect(()=>()=>{window.speechSynthesis?.cancel();api()?.set_speech_output_active(false);},[]);
  const act=async(action,payload={})=>{if(['lock','sleep','kill_process','wifi','bluetooth'].includes(action)&&!window.confirm(`Confirm ${action==='kill_process'?'stop this process':action==='lock'?'lock this PC':action==='sleep'?'put this PC to sleep':`change ${action} state`}?`))return;const r=await api()?.dashboard('action',{action,...payload,confirmed:true});if(r?.error)setError(r.error);else{setError(action==='lock'||action==='sleep'?'Windows accepted the action.':'');if(action==='wifi'||action==='bluetooth')setRadio(prev=>({...prev,[action]:Boolean(r.enabled)}));if(action==='wifi'||action==='kill_process')api()?.dashboard('status').then(setTelemetry).catch(()=>{});}};
  const current=weather?.current||{}; const daily=weather?.daily||{};
  const title=mode==='system'?'SYSTEM STATUS':mode==='news'?'LOCATION INTELLIGENCE':'LIVE WEATHER';
  return <section className="ld-overlay" role="dialog" aria-label={title}>
    <header className="ld-header"><span><Activity size={17}/>{title}</span><span className="ld-location">{geo?[geo.name,geo.admin1,geo.country].filter(Boolean).join(', '):'VANESSA EMBEDDED MODULE'}</span><button onClick={onClose} aria-label="Close dashboard"><X/></button></header>
    {mode==='system'? <div className="ld-system">
      <div className="ld-metrics">{[['CPU',telemetry?.cpu,'%'],['RAM',telemetry?.ram?.percent,'%'],['CPU CLOCK',telemetry?.frequency_mhz,' MHz'],['CPU TEMP',telemetry?.temperature_c,' °C'],['GPU',telemetry?.gpu?.utilization,'%']].map(([k,v,u])=><article className="ld-card" key={k}><small>{k}{k==='GPU'&&telemetry?.gpu?.name?` · ${telemetry.gpu.name}`:''}</small><strong>{v==null?'—':`${Number(v).toFixed(0)}${u}`}</strong></article>)}</div>
      <article className="ld-card"><h3>Core loads</h3><div className="ld-cores">{(telemetry?.cores||[]).map((n,i)=><span key={i} title={`Core ${i+1}: ${n}%`}><i style={{height:`${Math.max(3,n)}%`}}/>{i+1}</span>)}</div></article>
      <div className="ld-toolbar"><button onClick={()=>act('volume_up')}><Volume2/> Volume +</button><button onClick={()=>act('volume_down')}><VolumeX/> Volume −</button><button onClick={()=>act(telemetry?.volume?.muted?'unmute':'mute')}><VolumeX/> {telemetry?.volume?.muted?'Unmute':'Mute'} · {telemetry?.volume?.percent??'—'}%</button><button onClick={()=>act('media_play_pause')}><Play/> Play / Pause</button><button onClick={()=>act('media_next')}><ArrowUp/> Next</button><button onClick={()=>act('wifi')}><Globe2/> Wi-Fi {radio.wifi===true?'On':radio.wifi===false?'Off':''}</button><button onClick={()=>act('bluetooth')}><Activity/> Bluetooth {radio.bluetooth===true?'On':radio.bluetooth===false?'Off':''}</button><button onClick={()=>act('lock')}><Lock/> Lock</button><button onClick={()=>act('sleep')}><Moon/> Sleep</button><button onClick={()=>api()?.dashboard('status').then(setTelemetry)}><RefreshCw/> Refresh</button></div>
      <div className="ld-columns"><article className="ld-card"><h3>Storage</h3>{telemetry?.disks?.map(d=><p key={d.mount}>{d.mount} · {d.percent}% · {bytes(d.used)} / {bytes(d.total)}</p>)}<p>Disk read {bytes(telemetry?.disk_io?.read_bytes_per_sec)}/s · write {bytes(telemetry?.disk_io?.write_bytes_per_sec)}/s</p></article><article className="ld-card"><h3>Network I/O</h3><p>↓ {bytes(telemetry?.network?.download_bytes_per_sec)}/s　↑ {bytes(telemetry?.network?.upload_bytes_per_sec)}/s</p><p>{telemetry?.network?.connected?'Network interface active':'Network disconnected'} · Battery: {telemetry?.battery?`${telemetry.battery.percent}% ${telemetry.battery.plugged?'· charging':''}`:'not detected'}{telemetry?.gpu?` · GPU ${telemetry.gpu.temperature_c}°C, ${telemetry.gpu.memory_used_mb}/${telemetry.gpu.memory_total_mb} MB`:' · GPU stats unavailable'}</p></article></div>
      <article className="ld-card"><h3>Top CPU processes</h3><div className="ld-processes">{telemetry?.processes?.map(p=><div key={p.pid}><span>{p.name} · PID {p.pid} · {p.cpu}% · {bytes(p.memory)}</span>{!p.protected&&<button onClick={()=>act('kill_process',{pid:p.pid})}>Stop</button>}</div>)}</div></article>
    </div>:<div className="ld-location-view"><Globe place={place} point={geo}/>{mode==='weather'&&weather?<div className="ld-weather"><div className="ld-temp">{Math.round(current.temperature_2m??0)}°</div><div className="ld-summary">{condition(current.weather_code)} · Feels like {current.apparent_temperature}° · Humidity {current.relative_humidity_2m}% · Wind {current.wind_speed_10m} km/h</div><div className="ld-columns"><article className="ld-card"><h3>Next hours</h3>{(weather.hourly?.time||[]).slice(0,12).map((t,i)=><p key={t}>{new Date(t).toLocaleTimeString([], {hour:'numeric'})} · {weather.hourly.temperature_2m[i]}° · {condition(weather.hourly.weather_code[i])} · rain {weather.hourly.precipitation_probability[i]}%</p>)}</article><article className="ld-card"><h3>7 day forecast</h3>{(daily.time||[]).map((t,i)=><p key={t}>{new Date(t).toLocaleDateString([], {weekday:'short'})} · {condition(daily.weather_code[i])} · {daily.temperature_2m_min[i]}° — {daily.temperature_2m_max[i]}° · rain {daily.precipitation_probability_max[i]}%</p>)}</article></div></div>:mode==='news'&&stories.length?<div className="ld-news">{stories.map((s,i)=><SpotlightCard key={`${s.url}-${i}`} className="ld-spotlight-card"><a className="ld-news-card" href={s.url} target="_blank" rel="noreferrer"><small>{s.source} · {s.published?new Date(s.published).toLocaleString():''}</small><strong>{s.title}</strong><span>{s.summary}</span></a></SpotlightCard>)}</div>:null}</div>}
    {mode!=='system'&&(!place||!geo)&&<form className="ld-place-form" onSubmit={e=>{e.preventDefault();loadPlace(draft);}}><label>Which city, town, or country would you like me to check?</label><div><input value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Search any place worldwide"/><button disabled={busy}>{busy?'Loading…':'Search'}</button></div></form>}
    {error&&<div className="ld-error">{error}</div>}
  </section>;
}
