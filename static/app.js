const $=id=>document.getElementById(id);
let token=localStorage.getItem("twiggy_token")||"",profile=null,mode="signup",busy=false,awaiting=false,trackingController;
let speakEnabled=false,group=null,inviteLink="",groupPoll=null,groupSearchTimer;
const initialInvite=new URLSearchParams(location.hash.slice(1)).get("group");
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(path,method="GET",body){
 const r=await fetch(path,{method,headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{})},...(body?{body:JSON.stringify(body)}:{})});
 const data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Please check the entered details.");return data;
}
function setMode(next){
 mode=next;$("address").required=next==="signup";$("email").required=next==="signup"||next==="login";$("password").required=next==="signup"||next==="login";$("email").disabled=next==="demo"||next==="profile";$("password").disabled=next==="demo"||next==="profile";$("credentials").classList.toggle("hidden",next==="demo"||next==="profile");$("profileFields").classList.toggle("hidden",next==="login");document.querySelectorAll(".tabs button").forEach(b=>b.classList.toggle("active",b.id===next+"Tab"));
 $("authSubmit").textContent={signup:"Create account",login:"Log in",demo:"Start demo",profile:"Save preferences"}[next];$("closeProfile").classList.toggle("hidden",next!=="profile");$("authError").textContent="";
}
function showProfile(){
 if(profile){setMode("profile");for(const [k,id] of [["city","formCity"],["address","address"],["diet","diet"],["budget","budget"],["lat","lat"],["lng","lng"]])$(id).value=profile[k]??"";$("allergens").value=profile.allergens.join(", ");}
 else setMode("signup");$("authDialog").showModal();
}
function renderProfile(p){
 profile=p;$("city").textContent="📍 "+p.city;$("logout").classList.remove("hidden");$("prefs").innerHTML="<h3>Your preferences</h3>"+[p.diet,"₹"+p.budget+" budget",...p.allergens.map(a=>"Avoid "+a)].map(t=>'<span class="tag">'+esc(t)+'</span>').join("");
}
async function start(){
 try{if(!token)throw Error();renderProfile(await api("/api/profile"));renderCart(await api("/api/cart"));if(initialInvite){$("groupInvite").value=initialInvite;openGroup();}}
 catch{token="";localStorage.removeItem("twiggy_token");showProfile();}
}
$("profileBtn").onclick=showProfile;$("logout").onclick=async()=>{try{await api("/api/logout","POST")}catch{}localStorage.removeItem("twiggy_token");location.reload()};
$("closeProfile").onclick=()=>$("authDialog").close();
for(const m of ["signup","login","demo"])$(m+"Tab").onclick=()=>setMode(m);
$("authForm").onsubmit=async e=>{
 e.preventDefault();$("authError").textContent="";
 const p={city:$("formCity").value,address:$("address").value,diet:$("diet").value,budget:Number($("budget").value),allergens:$("allergens").value.split(",").map(x=>x.trim()).filter(Boolean),lat:$("lat").value?Number($("lat").value):null,lng:$("lng").value?Number($("lng").value):null};
 try{
  if(mode==="profile"){renderProfile(await api("/api/profile","PUT",p));renderCart(await api("/api/cart"));awaiting=false;}
  else{const credentials={email:$("email").value,password:$("password").value};const res=mode==="login"?await api("/api/login","POST",credentials):mode==="demo"?await api("/api/eval/token","POST",p):await api("/api/signup","POST",{...p,...credentials});token=res.token;localStorage.setItem("twiggy_token",token);renderProfile(await api("/api/profile"));renderCart(await api("/api/cart"));}
  $("authDialog").close();if(initialInvite){$("groupInvite").value=initialInvite;openGroup();}
 }catch(error){$("authError").textContent=error.message;}
};
function nearBottom(){const m=$("messages");return m.scrollHeight-m.scrollTop-m.clientHeight<90;}
function scrollChat(){const m=$("messages");m.scrollTop=m.scrollHeight;}
function append(kind,text){const follow=nearBottom()||kind==="message user";let el=document.createElement("div");el.className=kind;el.textContent=text;$("messages").append(el);if(follow)scrollChat();}
$("mobileCart").onclick=()=>$("cartPanel").scrollIntoView({behavior:"smooth",block:"start"});
$("backToChat").onclick=()=>{document.querySelector(".chat").scrollIntoView({behavior:"smooth",block:"start"});scrollChat();};
window.addEventListener("resize",()=>requestAnimationFrame(scrollChat));
function renderCart(c){
 const count=c.items.reduce((n,i)=>n+i.quantity,0);$("cartCount").textContent=count;$("mobileCart").textContent=count?"Cart · ₹"+c.total:"Cart · 0";
 $("cartItems").innerHTML=c.items.length?c.items.map(i=>'<div class="line-item"><div class="dish-icon">🍽</div><div><h3>'+esc(i.name)+'</h3><p>'+esc(i.restaurant_name)+' · '+esc(i.veg_type)+'</p><strong>₹'+i.line_total+'</strong></div><span class="quantity">× '+i.quantity+'</span></div>').join(""):'<div class="empty"><span>🛍</span><h3>Nothing in your cart yet</h3><p>Your selections will appear here.</p></div>';
 $("cartSummary").classList.toggle("hidden",!c.items.length);$("eta").textContent=c.eta_minutes+" min";$("total").textContent="₹"+c.total;$("confirm").disabled=!awaiting||busy;
}
async function readSSE(response,handler){
 if(!response.ok)throw Error("Request failed");
 const reader=response.body.getReader(),decoder=new TextDecoder();let buf="";
 while(true){const {value,done}=await reader.read();if(done)break;buf+=decoder.decode(value,{stream:true});let cut;while((cut=buf.indexOf("\n\n"))>=0){const block=buf.slice(0,cut);buf=buf.slice(cut+2);if(block.startsWith("data: "))handler(JSON.parse(block.slice(6)));}}
}
async function send(message){
 if(!message.trim()||busy)return;if(!token){showProfile();return;}
 busy=true;awaiting=false;document.querySelectorAll(".option-list button").forEach(b=>b.disabled=true);$("send").disabled=true;$("confirm").disabled=true;append("message user",message);$("message").value="";
 try{
  const r=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+token},body:JSON.stringify({message})});
  await readSSE(r,e=>{
   if(e.type==="tool")append("trace","↳ "+e.name+" · "+e.detail);
   if(e.type==="reply"){append("message bot",e.text);speak(e.text);awaiting=["preview","reconfirm"].includes(e.outcome);$("confirmationNote").textContent=e.outcome==="reconfirm"?"Extra confirmation required":"Review your cart before confirming.";}
   if(e.type==="cart")renderCart(e.cart);
   if(e.type==="options")renderOptions(e.options,e.quantity);
   if(e.type==="order"){renderTracking(e.order);track(e.order.order_id);}
  });renderCart(await api("/api/cart"));
 }catch(err){append("message bot","Unable to connect. Please try again.");}
 finally{busy=false;$("send").disabled=false;$("confirm").disabled=!awaiting;}
}
function renderTracking(o){
 let stages=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"],idx=stages.indexOf(o.status);
 $("tracking").classList.remove("hidden");$("tracking").innerHTML="<h3>Order "+esc(o.order_id)+"</h3><p>₹"+o.total+" · "+esc(o.status.replaceAll("_"," "))+"</p>"+stages.map((s,i)=>'<div class="step '+(i<=idx?"on":"")+'">'+(i<=idx?"✓ ":"○ ")+s.replaceAll("_"," ")+'</div>').join("");
}
async function track(id){
 trackingController?.abort();trackingController=new AbortController();
 try{let last="";await readSSE(await fetch("/api/orders/"+encodeURIComponent(id)+"/stream",{headers:{Authorization:"Bearer "+token},signal:trackingController.signal}),o=>{renderTracking(o);if(last&&last!==o.status)append("trace","Order update: "+o.status.replaceAll("_"," ").toLowerCase());last=o.status;});}catch{}
}
$("chatForm").onsubmit=e=>{e.preventDefault();send($("message").value)};
$("confirm").onclick=()=>send("yes");
document.querySelectorAll("[data-prompt]").forEach(b=>b.onclick=()=>send(b.dataset.prompt));
let recognition=null, utteranceRef=null;
function stopRecognition(){
 const rec=recognition;recognition=null;
 if(rec){try{rec.abort()}catch{}}
}
function recognizeVoice({onResult,onStart=()=>{},onError=()=>{},onEnd=()=>{}}){
 const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!Speech){onError("unsupported");return false;}
 if(recognition){onError("busy");return false;}
 const rec=new Speech();recognition=rec;rec.lang="en-IN";rec.continuous=false;rec.interimResults=false;rec.maxAlternatives=1;
 rec.onstart=()=>{if(recognition===rec)onStart()};
 rec.onresult=e=>{if(recognition===rec){const text=e.results[0][0].transcript.trim();if(text)onResult(text);}};
 rec.onerror=e=>{if(recognition===rec){recognition=null;onError(e.error||"unknown");onEnd();}};
 rec.onend=()=>{if(recognition===rec){recognition=null;onEnd();}};
 try{rec.start();return true}catch{recognition=null;onError("unavailable");onEnd();return false}
}
function voiceError(code){
 return ({unsupported:"Speech recognition is not supported. Try Chrome or Edge.",busy:"A microphone test is already running.", "not-allowed":"Microphone access denied. Allow access for this site in your browser settings.", "service-not-allowed":"Speech recognition service unavailable or blocked.", "audio-capture":"No microphone detected. Check your device input settings.", "no-speech":"No speech detected. Try again closer to the microphone.",network:"Speech recognition network error. Check your connection.",aborted:"Microphone check cancelled."})[code]||"Speech recognition could not start. Try again or type your request.";
}
$("mic").onclick=()=>recognizeVoice({
 onStart:()=>{$("mic").setAttribute("aria-label","Listening");$("mic").title="Listening…";},
 onResult:text=>{$("message").value=text;$("message").focus();},
 onError:code=>append("message bot",voiceError(code)),
 onEnd:()=>{$("mic").setAttribute("aria-label","Voice input");$("mic").title="Voice input";}
});
$("useLocation").onclick=()=>{
 if(!navigator.geolocation){$("authError").textContent="Location isn't supported in this browser.";return;}
 navigator.geolocation.getCurrentPosition(pos=>{$("lat").value=pos.coords.latitude.toFixed(5);$("lng").value=pos.coords.longitude.toFixed(5);$("authError").textContent="Coordinates captured. Check the selected delivery city.";},()=>{$("authError").textContent="Location unavailable. You can enter approximate delivery coordinates manually.";},{timeout:10000});
};
function stopSpeech(){
 if(window.speechSynthesis)window.speechSynthesis.cancel();
 utteranceRef=null;
}
function speakText(text,{onStart=()=>{},onEnd=()=>{},onError=()=>{}}={}){
 if(!window.speechSynthesis||!window.SpeechSynthesisUtterance){onError("unsupported");return false}
 stopSpeech();
 const u=new SpeechSynthesisUtterance(text);utteranceRef=u;u.lang="en-IN";u.rate=1;
 u.onstart=()=>{if(utteranceRef===u)onStart()};
 u.onend=()=>{if(utteranceRef===u){utteranceRef=null;onEnd()}};
 u.onerror=e=>{if(utteranceRef===u){utteranceRef=null;onError(e.error||"unknown")}};
 try{speechSynthesis.speak(u);return true}catch{utteranceRef=null;onError("unavailable");return false}
}
function speak(text){if(speakEnabled&&!$("voiceDialog").open)speakText(text);}
$("speakToggle").onclick=()=>{if(!window.speechSynthesis){append("message bot","Voice output isn't supported by this browser.");return;}speakEnabled=!speakEnabled;$("speakToggle").setAttribute("aria-pressed",String(speakEnabled));$("speakToggle").textContent=speakEnabled?"🔊 Voice on":"🔈 Voice off";if(!speakEnabled)stopSpeech();};
function renderOptions(options,quantity){
 const wrap=document.createElement("div");wrap.className="option-list";
 options.forEach((d,i)=>{const b=document.createElement("button");b.className="option-card";b.innerHTML='<strong>'+esc(d.name)+'</strong><span>'+esc(d.restaurant_name)+' · '+d.eta_minutes+' min</span><span>₹'+d.price*quantity+' · Choose '+(i+1)+'</span>';b.onclick=()=>{if(busy)return;wrap.querySelectorAll("button").forEach(x=>x.disabled=true);send("option "+(i+1));};wrap.append(b);});
 const follow=nearBottom();$("messages").append(wrap);if(follow)scrollChat();
}
$("review").onclick=()=>send("preview cart");$("clearCart").onclick=()=>send("clear cart");
function groupError(err){$("groupError").textContent=err.message||String(err);}
function renderGroup(g){
 group=g;$("groupStart").classList.add("hidden");$("groupActive").classList.remove("hidden");
 $("groupInfo").textContent=g.title+" · "+g.city+" · "+g.members+" members · ₹"+g.total+" / ₹"+g.budget+(g.closed?" · Imported":"");
 $("groupImport").classList.toggle("hidden",!g.owner||g.closed);
 $("copyInvite").classList.toggle("hidden",!inviteLink||g.closed);
 $("groupList").innerHTML=g.items.length?g.items.map(i=>'<div class="group-line"><div><strong>'+esc(i.name)+'</strong><small>'+esc(i.restaurant_name)+' · '+i.quantity+' × · ₹'+i.total+(i.mine?" · You":"")+'</small></div>'+(i.mine&&!g.closed?'<button class="secondary remove-group" data-id="'+esc(i.dish_id)+'">Remove</button>':"")+'</div>').join(""):"<p class='muted'>No dishes yet.</p>";
 $("groupList").querySelectorAll(".remove-group").forEach(b=>b.onclick=()=>editGroup(b.dataset.id,0));
}
async function loadMenu(){
 if(!group||group.closed){$("groupMenu").innerHTML="";return;}
 const rows=await api("/api/groups/"+encodeURIComponent(group.group_id)+"/menu?query="+encodeURIComponent($("groupSearch").value));
 $("groupMenu").innerHTML=rows.map(d=>'<button class="group-menu-item" data-id="'+esc(d.id)+'"><span><strong>'+esc(d.name)+'</strong><small>'+esc(d.restaurant_name)+'</small></span><span>₹'+d.price+' ＋</span></button>').join("");
 $("groupMenu").querySelectorAll("button").forEach(b=>b.onclick=()=>{const old=group.items.find(i=>i.mine&&i.dish_id===b.dataset.id);editGroup(b.dataset.id,(old?.quantity||0)+1);});
}
async function editGroup(dishId,qty){try{renderGroup(await api("/api/groups/"+encodeURIComponent(group.group_id)+"/items","PUT",{dish_id:dishId,quantity:qty}));$("groupError").textContent="";}catch(err){groupError(err);}}
function beginPoll(){clearInterval(groupPoll);groupPoll=setInterval(async()=>{if(group&&$("groupDialog").open){try{renderGroup(await api("/api/groups/"+encodeURIComponent(group.group_id)));}catch{}}},2500);}
function openGroup(){if(!token){showProfile();return;}$("groupError").textContent="";if(!$("groupDialog").open)$("groupDialog").showModal();beginPoll();}
$("groupBtn").onclick=openGroup;$("groupClose").onclick=()=>{$("groupDialog").close();clearInterval(groupPoll);};
$("groupDialog").addEventListener("close",()=>clearInterval(groupPoll));
$("groupCreate").onclick=async()=>{try{const r=await api("/api/groups","POST",{title:$("groupName").value});inviteLink=location.origin+"/#group="+encodeURIComponent(r.invite);renderGroup(r.group);await loadMenu();}catch(err){groupError(err);}};
$("groupJoin").onclick=async()=>{try{inviteLink="";renderGroup(await api("/api/groups/join","POST",{invite:$("groupInvite").value}));await loadMenu();}catch(err){groupError(err);}};
$("copyInvite").onclick=async()=>{try{await navigator.clipboard.writeText(inviteLink);$("groupError").textContent="Invite copied. Share it with your friends.";}catch{$("groupError").textContent=inviteLink;}};
$("groupSearch").oninput=()=>{clearTimeout(groupSearchTimer);groupSearchTimer=setTimeout(()=>loadMenu().catch(groupError),300);};
$("groupImport").onclick=async()=>{try{renderCart(await api("/api/groups/"+encodeURIComponent(group.group_id)+"/import","POST"));$("groupDialog").close();clearInterval(groupPoll);send("preview cart");}catch(err){groupError(err);}};
start();
