'use strict'
// No network, device APIs, storage or logging. The caller owns this in-memory session.
// Character-trigram TF-IDF for short utterances, plus privacy, slot and routing rules.
const examples = {
  greeting: ['hi','hello buddy','hey there','good morning','how are you','namaste','kaise ho','नमस्ते','कैसे हो'],
  thanks: ['thanks','thank you','shukriya','dhanyavad','धन्यवाद','शुक्रिया'],
  time: ['what time is it','tell me the current time','time please','how late is it','kitne baje hain','abhi kya time hua hai','अभी कितने बजे हैं','समय बताओ'],
  date: ['what date is it today','which day is it','today date','aaj kaun sa din hai','aaj ki tarikh','आज कौन सा दिन है','आज की तारीख'],
  recall: ['what do you remember about me','tell me what you know about me','what are my plans','my memories','mujhe kya yaad rakhna tha','tumhe kya yaad hai','मेरे बारे में क्या याद है','मेरी योजना क्या है'],
  repeat: ['say that again','repeat that','can you repeat','phir se bolo','dobara batao','फिर से बताओ','दोहराओ'],
  shopping_start: ['shopping mode','turn on shopping mode','start shopping','i am at the mall','i just walked into a store','mall aa gaya','shopping mode chalu karo','dukan mein hoon','शॉपिंग मोड चालू करो','मैं मॉल में हूँ'],
  shopping_stop: ['stop shopping','exit shopping mode','turn off shopping mode','shopping band karo','शॉपिंग बंद करो'],
  weather: ['how is the weather','will it rain today','weather forecast','mausam kaisa hai','barish hogi kya','मौसम कैसा है','बारिश होगी'],
  help: ['help','what can you do','kya kar sakte ho','तुम क्या कर सकते हो']
}

const digits = s => s.replace(/[०-९]/g, c => String(c.charCodeAt(0) - 2406))
const norm = s => digits(s).toLowerCase().replace(/\bi[’']ll\b/g,'i will').replace(/[’']/g,'').replace(/[^a-z0-9\u0900-\u097f]+/g,' ').trim()
function counts(s) {
  const out = new Map()
  for (const word of s.split(' ')) {
    const t = '^' + word + '$'
    for (let i=0; i+2<t.length; i++) {
      const g = t.slice(i,i+3)
      out.set(g,(out.get(g)||0)+1)
    }
  }
  return out
}
function train(samples) {
  const docs = [], df = new Map()
  for (const [label, phrases] of Object.entries(samples)) {
    for (const phrase of phrases) {
      const c = counts(norm(phrase))
      docs.push([label,c])
      for (const g of c.keys()) df.set(g,(df.get(g)||0)+1)
    }
  }
  function vector(c) {
    let sum = 0
    for (const [g,n] of c) {
      const w = (1+Math.log(n)) * (1+Math.log((docs.length+1)/(1+(df.get(g)||0))))
      c.set(g,w)
      sum += w*w
    }
    for (const [g,w] of c) c.set(g,w/Math.sqrt(sum))
    return c
  }
  docs.forEach(([,c])=>vector(c))
  return text => {
    const q = vector(counts(text))
    let best = .58, label = ''
    for (const [intent,v] of docs) {
      let score = 0
      for (const [g,w] of v) score += w*(q.get(g)||0)
      if (score>best) { best=score; label=intent }
    }
    return label
  }
}
const classify = train(examples)

const CITIES = [
  ['Goa','गोवा',/\bgoa\b|गोवा/], ['Mumbai','मुंबई',/\b(mumbai|bombay)\b|मुंबई|मुम्बई/],
  ['Delhi','दिल्ली',/\b(delhi|dilli)\b|दिल्ली/], ['Bengaluru','बेंगलुरु',/\b(bengaluru|bangalore)\b|बेंगलुरु|बैंगलोर/],
  ['Pune','पुणे',/\bpune\b|पुणे/], ['Hyderabad','हैदराबाद',/\bhyderabad\b|हैदराबाद/],
  ['Chennai','चेन्नई',/\bchennai\b|चेन्नई/], ['Kolkata','कोलकाता',/\b(kolkata|calcutta)\b|कोलकाता/]
]
const ITEMS = [
  ['sweatshirts','स्वेटशर्ट',/\b(sweat ?shirts?|hoodies?)\b|स्वेट ?शर्ट|हुडी/],
  ['shoes','जूते',/\b(shoes?|sneakers?|joot[aey]|ju[t]+e)\b|जूत[ेा]|शूज़/],
  ['sunglasses','धूप के चश्मे',/\bsunglasses\b|सनग्लास/],
  ['jackets','जैकेट',/\bjackets?\b|जैकेट/], ['shirts','शर्ट',/\bshirts?\b|शर्ट/],
  ['sandals','सैंडल',/\bsandals?\b|सैंडल/], ['sunscreen','सनस्क्रीन',/\bsunscreen\b|सनस्क्रीन/]
]
const COLORS = [
  ['red','लाल',/\b(red|laal|lal)\b|लाल/], ['blue','नीला',/\b(blue|neela|nila)\b|नील[ाेी]/],
  ['black','काला',/\b(black|kaala|kala)\b|काल[ाेी]/], ['green','हरा',/\b(green|hara)\b|हर[ाेी]/],
  ['white','सफेद',/\b(white|safed)\b|सफेद|सफ़ेद/], ['pink','गुलाबी',/\bpink\b|गुलाबी/],
  ['yellow','पीला',/\byellow\b|पील[ाेी]/], ['purple','बैंगनी',/\bpurple\b|बैंगनी/],
  ['orange','नारंगी',/\borange\b|नारंगी/], ['olive','ऑलिव',/\bolive\b|ऑलिव/]
]
const find = (rows,text) => (rows.find(row=>row[2].test(text))||[])[0]
const pad = n => String(n).padStart(2,'0')
function day(now,offset=0) {
  const d=new Date(now)
  d.setDate(d.getDate()+offset)
  return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())
}
function when(t,now) {
  const explicit=t.match(/\b(20\d\d) (0[1-9]|1[012]) ([012]\d|3[01])\b/)
  if (explicit) {
    const iso=explicit.slice(1).join('-')
    if (day(new Date(iso+'T12:00:00'))===iso) return iso
  }
  if (/next week|agle (hafte|week)|agale hafte|अगले (हफ्ते|सप्ताह)/.test(t)) return day(now,7)
  if (/tomorrow|\bkal\b|कल/.test(t)) return day(now,1)
  if (/today|\baaj\b|आज/.test(t)) return day(now)
  return ''
}
function readTime(raw) {
  const s = digits(raw).toLowerCase().replace(/([ap])\.?\s*m\.?\s*$/,'$1m').replace(/([ap])\.m\./g,'$1m')
    .replace(/\bpaan?ch\b|पाँच|पांच/g,'5').replace(/\bfive\b/,'5')
  const m=s.match(/(?:^|\s)([01]?\d|2[0-3])(?::([0-5]\d))?\s*(am|pm|baje|बजे)?(?:\s|[.!?,।]|$)/)
  if (!m) return ''
  let h=Number(m[1])
  const pm=m[3]==='pm'||/evening|shaam|sham|raat|शाम|रात|दोपहर/.test(s)
  const am=m[3]==='am'||/morning|subah|सुबह/.test(s)
  if (pm&&am || ((pm||am)&&(h>12||h===0))) return ''
  if (!am&&!pm&&!m[2]&&h<=12) return ''
  if (pm) h=h%12+12
  if (am) h=h%12
  return pad(h)+':'+(m[2]||'00')
}

const SECRET = {
  pin: /\b(?:p\s*i\s*n|pass ?code|bank code|secret code)\b|पिन|पासकोड|पी आई एन/,
  otp: /\b(?:o\s*t\s*p|one time (?:password|code)|verification code)\b|ओटीपी|ओ टी पी/,
  password: /\b(?:password|passwd|passphrase|pass word)\b|पासवर्ड/
}
function privateGate(raw,t,state,say) {
  const secret=state.private
  const type=Object.keys(SECRET).find(k=>SECRET[k].test(t))
  const lock=reply=>({intent:'private',reply,sensitive:true})
  const blocked=()=>lock(say('That information stays private.','यह जानकारी निजी रहेगी।','Yeh jaankari private rahegi.'))
  if (type) {
    if (/\b(forget|erase|remove|delete|bhool)\b|भूल|हटा/.test(t)) {
      delete secret[type]
      return lock(say('Cleared from this session.','इस सत्र से हटा दिया।','Is session se hata diya.'))
    }
    const question=/\b(what|tell|recall|repeat|kya|batao|show)\b|क्या|बताओ/.test(t)
    const value=type==='password'
      ? (raw.match(/(?:\bpass\s*(?:word|phrase)|\bpasswd|पासवर्ड)\s*(?:is\s+|hai\s+|है\s+|[=:]\s*)(\S{1,64})(?:\s+(?:hai|है))?\s*$/i)||[])[1]
      : (digits(raw).match(/(?:^|\D)(\d(?:[ -]?\d){2,7})(?!\d)/)||[])[1]?.replace(/[ -]/g,'')
    if (!question && value) {
      secret[type]=value
      return lock(say('Kept in this phone session only.','केवल इस फ़ोन सत्र में रखा।','Sirf is phone session mein rakha.'))
    }
    if (question&&!value) return lock(secret[type]
      ? say('On this phone, ','इस फ़ोन पर ','Is phone par ')+secret[type]
      : say('I don’t have that in this session.','इस सत्र में वह जानकारी नहीं है।','Is session mein yeh yaad nahi hai.'))
    return blocked()
  }
  if (Object.values(secret).some(v=>typeof v==='string'&&v.length&&
      (raw.toLowerCase().includes(v.toLowerCase()) || (norm(v)&&t.includes(norm(v)))))) return blocked()
  if (/@|gsk_|(?:\d[ .-]*){4,}/i.test(digits(raw).replace(/\b20\d\d-\d\d-\d\d\b/g,''))||
      /\b(ssn|upi|cvv|aadhaar|aadhar|debit|credit|bank|account number|phone number|mobile number|address|secret|api key|token|passport|private|security code|pan card|social security)\b|आधार|बैंक|खाता|पता है मेरा|मेरा पता|गुप्त|फोन नंबर|फ़ोन नंबर/.test(t)) return blocked()
  return null
}

function decide(text,language,state={}) {
  const say=(en,hi,mixed)=>language==='hi'?hi:language==='hinglish'?mixed:en
  const f=state.facts||(state.facts={})
  if (!state.topic) state.topic=''
  // Ephemeral by design. Keep secrets out of JSON.stringify and object spread.
  if (!state.private || Object.prototype.propertyIsEnumerable.call(state,'private')) {
    Object.defineProperty(state,'private',{value:state.private||Object.create(null),enumerable:false,configurable:true})
  }
  const raw=String(text||'').trim(), t=norm(raw)
  const safe=privateGate(raw,t,state,say)
  if (safe) return safe
  const now=new Date(state.now||Date.now())
  const unknown=say('You haven’t told me that yet.','आपने अभी तक यह नहीं बताया।','Aapne abhi tak yeh nahi bataya.')
  const local=reply=>({intent:'local',reply})
  if (!t || t.length>1000) return local(say('Try a short question.','एक छोटा सवाल पूछिए।','Ek chhota sawaal poochhiye.'))
  const label=classify(t)
  const word=(rows,v)=>say(v,(rows.find(r=>r[0]===v)||[])[1]||v,v)
  const remember=(topic,kind,title,date=day(now))=>{
    state.topic=topic
    return {intent:'local',reply:say('Saved. ','याद रखा। ','Yaad rakha. ')+title,chip:{kind,title,date}}
  }
  const health=/\b(meds?|medicines?|medications?|pills?|prescri\w*|diagnosis|tablets?|sick|ill|disease|insulin|allerg\w*|diabet\w*|blood pressure|health|medical|fever|hospital|doctor|dawai|dava|dawa|davaai|bimar|beemar)\b|दवा|दवाई|बीमार|डॉक्टर|गोली|बुखार/.test(t)
  const daily=/\b(remind(?! me (?:what|which|when|where))|reminders?|daily|every day|everyday|roz|roj|yaad dila\w*)\b|याद दिला|हर दिन|रोज/.test(t)
  const at=readTime(raw)
  if (/\b(dont|do not|never|nahi|nahin|mat)\b|नहीं|मत करो/.test(t)) {
    const reply=say('I haven’t changed anything.','कुछ नहीं बदला।','Kuch nahi badla.')
    return health?{intent:'private',sensitive:true,reply}:local(reply)
  }
  if (health && !(daily||at)) {
    state.topic='await_time';state.private.wait=true
    return {intent:'private',sensitive:true,reply:say('Keeping this private. For a reminder, tell me the time.','यह निजी रहेगा। रिमाइंडर के लिए समय बताएं।','Yeh private rahega. Reminder ke liye time bataiye.')}
  }
  if (/\b(what time|when|kab)\b.*\b(reminder|remind)\b|रिमाइंडर कब/.test(t)&&!health) return local(f.reminderTime?say('Proposed time ','सुझाया समय ','Proposed time ')+f.reminderTime:unknown)
  if (health||daily||(state.topic==='await_time'&&at)) {
    const sensitive=health || state.topic==='await_time'&&!!state.private.wait
    state.private.wait=sensitive&&!at
    state.topic=at?'reminder':'await_time'
    if (at&&!sensitive) f.reminderTime=at
    return {intent:'reminder',sensitive,...(at?{time:at}:{}),reply:at
      ?say('Review a daily reminder for '+at+' in Shortcuts?','शॉर्टकट में रोज़ '+at+' का रिमाइंडर देखें?','Roz '+at+' ka reminder Shortcuts mein dekhein?')
      :say('What time? Include AM or PM.','किस समय? सुबह या शाम भी बताएं।','Kitne baje? Subah ya shaam bhi bataiye.')}
  }
  const city=find(CITIES,t), item=find(ITEMS,t), color=find(COLORS,t)
  const dest=word(CITIES,f.destination), need=word(ITEMS,f.shoppingNeed)
  const summary=[f.name,f.color&&word(COLORS,f.color),f.preference,dest,f.tripDate,need].filter(Boolean).join(' · ')
  const question=/^(what|when|where|which|who|do you|can you tell|tell me|did i|how|is my|am i|have i|remind me what)\b|\b(kya|kaun|kahan|kab|kidhar|batao|bataiye)\b|क्या|कब|कौन|बताओ|कहाँ|कहां/.test(t)||raw.endsWith('?')
  const isTrip=/\b(trip|visit|visiting|travel\w*|going to|vacation|holiday|destination|flight|ja raha|jaa raha|ja rahi|jaunga|jaana|jana|ghumne)\b|ट्रिप|घूमने|यात्रा|जा रह|जाना/.test(t)
  const wants=/\b(buy|purchase|get|need|want|pick up|shopping list|khareed\w*|kharid\w*|lena|chahiye)\b|खरीद|लेना|चाहिए/.test(t)
  const shop=/\b(shopping mode|start shopping|mall mein)\b|^(?:i am |im |just arrived )?(?:at|in) (the |a )?(mall|store)\b|शॉपिंग मोड|मॉल में/.test(t)
  if (label==='shopping_stop'||(/shopping|शॉपिंग/.test(t)&&/\b(stop|off|band|exit|end)\b|बंद/.test(t))) {
    state.shopping=false
    return {intent:'shopping_stop',reply:say('Shopping mode off.','शॉपिंग मोड बंद।','Shopping mode band.')}
  }
  if (shop||label==='shopping_start') {
    state.shopping=true; state.topic='shopping'
    const trip=dest?say(' Your trip to ',' आपकी यात्रा ',' Aapka trip ')+dest+(f.tripDate?' · '+f.tripDate:'')+'.':''
    const todo=need?say(' Remember to buy ',' खरीदना याद रखें · ',' Lena mat bhoolna · ')+need+'.':''
    return {intent:'shopping_start',reply:say('Shopping mode on.','शॉपिंग मोड चालू।','Shopping mode chalu.')+trip+todo}
  }
  const complex=/\b(plan (?:a|my|an|me|our|out|for)|make (?:me )?(?:a )?plan|design (?:a|an)|create (?:a|an)|itinerary for|compare .+ (?:with|and|vs)|explain (?:why|how)|reason through|analyse|analyze|plan banao|itinerary banao)\b|योजना बनाओ|प्लान बनाओ|तुलना करो|विस्तार से समझा/.test(t)
  if (complex&&!/\b(remember|where am i|what did i|did i|my plan|my name|my memories|my colou?r)\b|याद है|मेरा नाम/.test(t)) {
    return {intent:'complex',reply:say('Detailed planning needs a connection.','विस्तृत योजना के लिए इंटरनेट चाहिए।','Detailed planning ke liye internet chahiye.')+(dest?' '+[dest,need].filter(Boolean).join(' · '):'')}
  }
  const weather=/\b(weather|temperature|rain\w*|forecast|mausam|barish|baarish|garmi)\b|मौसम|तापमान|बारिश/.test(t)
  const followWeather=state.topic==='weather'&&(/^(and |what about |how about )?(tomorrow|today|kal|आज|कल)$/.test(t)||(city&&t.split(' ').length<=3&&!isTrip))
  if (weather || followWeather) {
    if (/\b(tomorrow|kal|next week|yesterday)\b|कल|अगले सप्ताह/.test(t)) return local(say('I can check only the current weather.','मैं केवल अभी का मौसम देख सकता हूँ।','Sirf abhi ka mausam dekh sakta hoon.'))
    const there=/\b(there|wahan|wahaan|vahan)\b|वहाँ|वहां/.test(t)
    const prior=state.topic==='weather'?state.weatherCity:f.destination
    const usePrior=there||followWeather||/^(how is the weather|weather|weather forecast|mausam|मौसम)$/.test(t)
    const place=city||((usePrior&&CITIES.some(r=>r[0]===prior))?prior:'')
    state.topic='weather';state.weatherCity=place
    return {intent:'weather',city:place,reply:place
      ?say('I need a connection to check ','मौसम देखने के लिए इंटरनेट चाहिए · ','Mausam ke liye internet chahiye · ')+word(CITIES,place)+'.'
      :say('Which city should I check?','किस शहर का मौसम?','Kis shehar ka mausam?')}
  }
  const name=raw.match(/(?:^|[\s,])(?:my name is|call me|mera na+m(?: hai)?|मेरा नाम(?: है)?)\s+([a-z\u0900-\u0963]{2,24})(?:\s+(?:hai|है))?[.!।,]*$/i)
  if (!question&&name&&!/^(is|hai|है|tomorrow|later|today)$/i.test(name[1])) {
    f.name=name[1]
    return remember('name','note',say('Name · ','नाम · ','Naam · ')+f.name)
  }
  const likes=/\b(i like|i love|i prefer|my fav\w*|my colou?r|pasand|pasandida|favo\w*|mera rang)\b|पसंद|मेरा रंग/.test(t)
  const pref=/\b(tea|chai)\b|चाय/.test(t)?say('tea','चाय','chai'):/\bcoffee\b|कॉफ़ी|कॉफी/.test(t)?say('coffee','कॉफी','coffee'):/\bbiryani\b|बिरयानी/.test(t)?say('biryani','बिरयानी','biryani'):''
  if (!question&&likes&&color&&!pref) {
    f.color=color
    return remember('color','preference',say('Colour · ','रंग · ','Rang · ')+word(COLORS,color))
  }
  if (!question&&likes&&pref) {
    f.preference=pref
    return remember('preference','preference',say('I like ','पसंद · ','Pasand · ')+pref)
  }
  const place=city||((isTrip||state.topic==='trip')&&when(t,now)&&f.destination)
  if (!question && place && (isTrip || /\bnext week\b|अगले हफ्ते/.test(t))) {
    if (place!==f.destination) delete f.shoppingNeed
    f.destination=place; f.tripDate=when(t,now)
    if (item&&wants) f.shoppingNeed=item
    return remember('trip','trip',say('Trip to ','यात्रा · ','Trip · ')+word(CITIES,place)+(item&&wants?' · '+word(ITEMS,item):''),f.tripDate||day(now))
  }
  if (!question && item && wants) {
    f.shoppingNeed=item
    return remember('shopping','shopping_item',word(ITEMS,item)+(dest?' · '+dest:''))
  }
  if (question&&/\b(my|his|her|their) (?:moms?|dads?|brothers?|sisters?|wifes?|husbands?|friends?|dogs?|cats?)\b/.test(t)) return local(unknown)
  if (/\b(my name|mera na+m|who am i)\b|मेरा नाम/.test(t)) return local(f.name?say('Your name is ','आपका नाम ','Aapka naam ')+f.name:unknown)
  if (/\b(colou?r|rang)\b|रंग/.test(t)) return local(f.color?word(COLORS,f.color):unknown)
  if (/\b(what do i like|preference|what do i prefer|pasand)\b|पसंद/.test(t)) return local(f.preference||(f.color&&word(COLORS,f.color))||unknown)
  if (wants||/shopping list|what (?:was|is) it|kya loon|क्या लूँ/.test(t)&&state.topic==='shopping') return local(need?need+(dest?' · '+dest:''):unknown)
  if (question&&(isTrip||/\b(where am i going|going where|kahan|when is it|when do i leave|my plan for)\b|कहाँ|कहां|कब है/.test(t))) {
    state.topic='trip'
    return local(dest?[dest,f.tripDate].filter(Boolean).join(' · '):unknown)
  }
  if (label==='time'||/^(time|समय)$|what(s)? (the )?time (in india|now)|कितने बजे/.test(t)) return local(say('It’s ','समय ','Abhi ')+pad(now.getHours())+':'+pad(now.getMinutes()))
  if (label==='date') return local(day(now))
  if (label==='recall'||/what (?:do you )?(?:know|remember) about me|what did i ask you to remember|मेरे बारे में/.test(t)) return local(summary||unknown)
  if (label==='repeat') return local(summary||unknown)
  if (label==='greeting') return local(say('Hello','नमस्ते','Namaste')+(f.name?' '+f.name:'')+'!')
  if (label==='thanks') return local(say('You’re welcome.','खुशी हुई।','Khushi hui.'))
  if (question && /\b(my|mine|i|me|mera|meri|mere)\b|मेरा|मेरी|मेरे/.test(t)) return local(unknown)
  return local(say('I can remember your trip, preferences and shopping list.','मैं यात्रा, पसंद और खरीदारी की सूची याद रख सकता हूँ।','Main trip, pasand aur shopping list yaad rakh sakta hoon.'))
}

module.exports={decide}
