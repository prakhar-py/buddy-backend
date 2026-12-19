'use strict'
// Optional bridge, with no UI or background tasks. Import once per conversation.
const {createBuddy}=require('./buddy')

async function connectBuddy({Speech,Linking,voices={},...options}) {
  const client=await createBuddy(options)
  const used=new WeakSet()
  async function speak(result,language='en',endedAt){
    if(!Speech||result.intent==='private'||!result.reply||result.type==='observation')return false
    await Speech.stop()
    const voice=voices[language]
    const config={language:language==='hi'?'hi-IN':'en-IN',rate:0.98,pitch:1}
    if(voice)config.voice=voice
    if(result.request_id && Number.isFinite(endedAt)){
      config.onStart=()=>{
        client.markFirstAudio(result.request_id,Date.now()-endedAt).catch(()=>{})
      }
    }
    Speech.speak(result.reply,config)
    return true
  }
  // Called only after explicit confirmation, e.g. result of confirm(true) or a fresh "yes".
  async function open(result){
    const h=result?.handoff
    if(!Linking||result?.status!=='approved'||!h||used.has(result))throw Error('Missing or already opened handoff.')
    if(!['Buddy Daily','Buddy Offer'].includes(h.shortcut_name))throw Error('Unexpected shortcut.')
    const start='shortcuts://run-shortcut?name='+encodeURIComponent(h.shortcut_name)+'&input=text&text='
    if(!h.url.startsWith(start)||/[&#]/.test(h.url.slice(start.length)))throw Error('Invalid shortcut input.')
    used.add(result)
    try{await Linking.openURL(h.url)}
    catch(error){
      if(result.id)await client.report(result.id,'failed').catch(()=>{})
      throw error
    }
    if(!result.id)return {status:'handoff_requested'}
    try{return await client.report(result.id,'opened')}
    catch{return {status:'handoff_requested',reported:false}}
  }
  return {...client,speak,open}
}
module.exports={connectBuddy,createBuddy}
