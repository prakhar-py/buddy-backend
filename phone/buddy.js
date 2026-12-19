'use strict'
// Headless Expo adapter. Supply expo-sqlite/kv-store and a fetch implementation.
// Keep one instance across connectivity changes. No native plugins required.
const {decide}=require('./brain')
const id=()=>Date.now().toString(36)+'_'+Math.random().toString(36).slice(2,12)
const isoDay=()=>{const d=new Date();return [d.getFullYear(),('0'+(d.getMonth()+1)).slice(-2),('0'+d.getDate()).slice(-2)].join('-')}
const allowed=['Goa','Mumbai','Delhi','Bengaluru','Pune','Hyderabad','Chennai','Kolkata']
const copy=x=>JSON.parse(JSON.stringify(x))

// Mirror backend/speech.py for offline dictation and speech playback.
const filler=/^(?:h*m+|m+h+|u+h+|u+m+|e+r+m*|a+h+|h+u+h+|sh+|n+o+i+[sc]+e+s*|silence|static|inaudible|unintelligible|humming|buzzing|coughing|breathing|applause|laughter|ह+म+(?:्म*)+|म{2,}|उम्+|शोर|खामोशी)$/
const label=/^(?:(?:background|ambient|white|wind|traffic|mic|microphone|loud) (?:n+o+i+[sc]+e+s*|music|sounds?|static)|no speech(?: detected)?|music playing|music|blank audio|बैकग्राउंड शोर)$/
const speechLoop=/([a-z\u0904-\u0939]{1,3})\1{4,}/i
function isNoise(text){
  if(typeof text!=='string')return true
  let words=text.toLowerCase().match(/[a-z0-9\u0900-\u0963\u0966-\u097f]+/g)||[]
  if(words.length>2){
    const content=words.filter(w=>!['and','aur','और'].includes(w))
    if(content.length)words=content
  }
  return !words.length||words.every(w=>filler.test(w)||/^([a-z\u0904-\u0939]{1,3})\1{4,}$/.test(w))||
    label.test(words.join(' '))||(words.length>=5&&new Set(words).size===1)
}
function skipPlayback(text){
  return isNoise(text)||speechLoop.test(text)||/[\[(](?:background )?(?:noise|music|inaudible|silence|humming)[\])]/i.test(text)
}

async function createBuddy({baseURL,token,session='main',store,transport=globalThis.fetch}) {
  if(!/^[a-zA-Z0-9_-]{1,80}$/.test(session)) throw Error('Invalid session ID')
  const base=(baseURL||'').replace(/\/+$/,'')
  if(base && !/^https:\/\//i.test(base) && !/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(base))throw Error('Use HTTPS for the phone')
  const key='buddy.v1.'+session
  const saved=store && await store.getItem(key)
  const state=saved?JSON.parse(saved):{brain:{facts:{}},chips:[],turns:[],uploaded:[]}
  // Earlier installs have timing records but no messages. Keep existing facts and chips.
  state.messages=Object.freeze((state.messages||[]).map(row=>Object.freeze(row)))
  const history=()=>state.messages
  const listeners=new Set()
  function subscribeHistory(notify){
    listeners.add(notify)
    return ()=>listeners.delete(notify)
  }
  function append(request_id,role,text,language){
    const row=Object.freeze({id:request_id+'-'+role,request_id,role,text,language,created_at:Date.now()})
    state.messages=Object.freeze([...state.messages,row])
    for(const notify of listeners)notify()
  }
  // Complete turns in send order, even if a local follow-up would finish first.
  let queue=Promise.resolve()
  function enqueue(task){
    const result=queue.then(task)
    queue=result.catch(()=>{})
    return result
  }
  let pending=null, online=true
  let writes=Promise.resolve()
  async function save(){
    if(store){
      const data=JSON.stringify(state) // private is deliberately non-enumerable
      writes=writes.catch(()=>{}).then(()=>store.setItem(key,data))
      await writes
    }
  }
  async function api(path,body,timeout=12000,form=false){
    if(!online||!base) throw Error('Phone offline or API not configured')
    const ctrl=new AbortController()
    const timer=setTimeout(()=>ctrl.abort(),timeout)
    try {
      const headers={'ngrok-skip-browser-warning':'1'}
      if(token)headers.Authorization='Bearer '+token
      if(body && !form)headers['Content-Type']='application/json'
      const r=await transport(base+'/api/v1/'+path,{method:body?'POST':'GET',headers,signal:ctrl.signal,
        body:body?(form?body:JSON.stringify({...body,session_id:session})):undefined})
      if(!(r.headers.get('content-type')||'').includes('application/json'))throw Error('Expected JSON from Buddy')
      const envelope=await r.json()
      if(!r.ok||!envelope.success) throw Error(envelope.error||'Request failed')
      return envelope
    } finally {clearTimeout(timer)}
  }
  function attach(chip){
    const c={...chip,id:chip.id||id(),related:chip.related||[]}
    if(c.kind==='shopping_item'){
      const trip=[...state.chips].reverse().find(x=>x.kind==='trip')
      if(trip)c.related=[trip.id]
    }
    state.chips=state.chips.filter(x=>x.id!==c.id)
    state.chips.push(c)
    return c
  }
  function view(){
    const days={}
    for(const chip of state.chips)(days[chip.date]||(days[chip.date]=[])).push(chip)
    return copy(Object.keys(days).sort().map(date=>({date,chips:days[date]})))
  }
  async function finish(res,start,request_id,lang){
    const elapsed=Date.now()-start
    if(!res.sensitive && res.reply)append(request_id,'assistant',res.reply,lang)
    state.turns.push({request_id,language:lang,route:res.route,answer_ready_ms:elapsed,first_audio_ms:null})
    await save()
    return {...res,request_id,answer_ready_ms:elapsed,messages:history()}
  }
  function ignored(){
    return {type:'ignored',ignored:true,speak:false,route:'ignored',reply:'',messages:history()}
  }
  async function speakTurn(text,lang='en',{allowReasoning=false,shareTrip=false,endedAt=Date.now()}={}){
    if(isNoise(text))return ignored()
    const rid=id()
    const start=endedAt
    const short=text.trim().toLowerCase().replace(/[.!?।]+$/,'')
    if(pending&&Date.now()-pending.created<90000 && /^(yes|yes please|ok|okay|haan|han|haan ji|हाँ|हां|no|nope|nahi|नहीं)$/.test(short)){
      const yes=!/^(no|nope|nahi|नहीं)$/.test(short)
      append(rid,'user',text,lang)
      const result=await confirmAction(yes)
      const reply=yes?{en:'Ready to review on the phone.',hi:'फ़ोन पर जाँच लें।',hinglish:'Phone par check kar lo.'}:
        {en:'Cancelled.',hi:'रद्द कर दिया।',hinglish:'Cancel kar diya.'}
      return finish({route:'phone',reply:reply[lang],...result},start,rid,lang)
    }
    pending=null
    const r=decide(text,lang,state.brain)
    if(!r.sensitive)append(rid,'user',text,lang)
    const res={...r,route:'phone'}
    if(r.chip&&!r.sensitive) res.chip=attach(r.chip)
    if(r.intent==='shopping_start')res.reasons=copy(state.chips.filter(c=>['trip','shopping_item'].includes(c.kind)).slice(-4))
    if(r.intent==='reminder'&&r.time){
      pending={kind:'daily_reminder',time:r.time,created:Date.now()}
      res.action={kind:'daily_reminder',time:r.time,requires_confirmation:true}
    }
    if(!r.sensitive && online && ((r.intent==='weather'&&allowed.includes(r.city))||
         (r.intent==='complex'&&allowReasoning&&!/[0-9०-९]{4}/.test(text)))){
      // Weather uses a city enum only. Free text requires explicit approval per turn.
      const dest=state.brain.facts.destination
      const context=shareTrip && allowed.includes(dest)?' (Trip destination: '+dest+')':''
      const ask=r.intent==='weather'?{intent:'weather',city:r.city}:{intent:'answer',text:text+context}
      try{
        const response=await api('turn',{...ask,request_id:rid,language:lang},r.intent==='weather'?6800:12000)
        if(response.data.ignored||response.data.speak===false||skipPlayback(response.data.message)){
          await save()
          return ignored()
        }
        res.route=response.meta.provider||'server'
        res.reply=response.data.message
        res.data=response.data
        res.meta=response.meta
        if(response.data.action)pending={...response.data.action,created:Date.now()}
      }catch{res.route='phone_fallback';res.networkFailed=true}
    }
    if(r.intent==='complex'&&!allowReasoning){
      res.needsApproval=true
      if(online&&base) res.reply=lang==='hi'?'क्या मैं इस सवाल के लिए क्लाउड का उपयोग करूँ?':lang==='hinglish'?'Is sawaal ke liye cloud use karun?':'Can I send this question for deeper reasoning?'
    }
    return finish(res,start,rid,lang)
  }
  async function confirmAction(yes){
    const proposal=pending
    pending=null
    if(!proposal||Date.now()-proposal.created>=90000)throw Error('No recent proposal')
    if(!proposal.id){
      if(!yes)return {status:'cancelled'}
      const chip=attach({kind:'action',title:'Daily reminder · '+proposal.time+' · for review',date:isoDay()})
      await save()
      return {status:'approved',chip,handoff:{shortcut_name:'Buddy Daily',
        url:'shortcuts://run-shortcut?name=Buddy%20Daily&input=text&text='+encodeURIComponent(proposal.time)}}
    }
    const {data}=await api('actions/'+proposal.id,{status:yes?'approved':'cancelled'})
    return data
  }
  async function report(actionId,status){
    if(!/^[a-z0-9_-]+$/i.test(actionId))throw Error('Invalid action')
    const {data}=await api('actions/'+actionId,{status})
    if(data.chip){attach(data.chip);await save()}
    return data
  }
  async function product(request,start,rid,label){
    pending=null
    const {data,meta}=await request()
    append(rid,'user',label,'en')
    if(data.action)pending={...data.action,created:Date.now()}
    // Neither a camera image nor a merchant title becomes an instruction.
    if(data.product?.title)attach({kind:'product',date:isoDay(),title:data.product.title,
      details:{price_paise:data.product.price_paise,price_display:data.product.price_display,currency:'INR',sku:data.product.sku,source:data.source}})
    return finish({...data,meta,reply:data.message,route:meta.provider||'server'},start,rid,'en')
  }
  function fileBody(uri){
    const body=new FormData()
    body.append('file',{uri,name:'capture.jpg',type:'image/jpeg'})
    return body
  }
  async function transcribe(uri,{allowCloud=false}={}){
    if(!allowCloud)throw Error('Approve sending this recording to Groq first')
    if(!uri)throw Error('Supply an M4A recording URI')
    const form=new FormData()
    form.append('file',{uri,name:'clip.m4a',type:'audio/mp4'})
    form.append('allow_cloud','true')
    form.append('session_id',session)
    const {data}=await api('audio/transcribe',form,30000,true)
    return data.ignored||isNoise(data.text)?'':data.text
  }
  function scan(uri,{publicCrop=false,lens=false}={}){
    if(!publicCrop)throw Error('Review and approve a product-only crop first')
    const rid=id(),form=fileBody(uri)
    form.append('allow_cloud','true');form.append('lens',String(lens));form.append('session_id',session);form.append('request_id',rid)
    return enqueue(()=>product(()=>api('shopping/scan',form,26000,true),Date.now(),rid,'Scan product'))
  }
  function compare(item,offers=[]){
    const rid=id()
    return enqueue(()=>product(()=>api('shopping/compare',{product:item,offers,request_id:rid}),Date.now(),rid,'Compare prices'))
  }
  async function readPoster(uri){
    pending=null
    const {data}=await api('camera/read',fileBody(uri),25000,true)
    return observation(data.text)
  }
  function observation(text){
    pending=null
    return {type:'observation',text,actions:[],trusted:false} // display, never feed into speakTurn
  }
  async function sync(ids){
    // Explicit sharing only. Offline turns and private fields are never automatically replayed.
    const chips=state.chips.filter(c=>ids.includes(c.id)&&!state.uploaded.includes(c.id)&&
      ['trip','shopping_item','preference','note'].includes(c.kind))
    for(const c of chips){
      await api('memory',{request_id:c.id,title:c.title,kind:c.kind,date:c.date,related:c.related.filter(k=>state.uploaded.includes(k))})
      state.uploaded.push(c.id);await save()
    }
    return chips.length
  }
  async function markFirstAudio(requestId,elapsedMs){
    const entry=state.turns.find(t=>t.request_id===requestId)
    if(entry&&Number.isFinite(elapsedMs)&&elapsedMs>=0&&entry.first_audio_ms==null){
      entry.first_audio_ms=Math.round(elapsedMs);await save()
    }
  }
  return {turn:(...args)=>enqueue(()=>speakTurn(...args)),history,subscribeHistory,calendar:view,confirm:confirmAction,report,transcribe,readPoster,observation,scan,compare,sync,
    markFirstAudio,localLog:()=>copy(state.turns),setOnline:value=>{online=!!value},
    usage:async()=>(await api('usage?session_id='+encodeURIComponent(session))).data}
}
module.exports={createBuddy,isNoise,skipPlayback}
