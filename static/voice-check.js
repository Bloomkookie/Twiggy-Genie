/* The same real browser recognition/synthesis functions used by chat.
 * This diagnostic never calls /api/chat and stores no audio or report server-side.
 * A recognized transcript and synthesis end event are not enough: the user
 * must independently confirm accuracy and audibility on their own device.
 */
(()=>{
 const dialog=$("voiceDialog");
 let mic="not tested",speaker="not tested",transcript="",speechReturned=false,played=false,micRunning=false,speakerRunning=false;
 let micTimer,speakerTimer;
 const phrase="Hello, this is Twiggy Genie. Your speaker is working if you can hear this message.";
 function status(id,text,state="pending"){const el=$(id);el.textContent=text;el.dataset.state=state}
 function summary(){
  $("voiceSummary").textContent=mic==="confirmed"&&speaker==="confirmed"?"Microphone and speaker verified by you on this device.":`Microphone: ${mic}. Speaker: ${speaker}.`;
 }
 function micDone(){clearTimeout(micTimer);micRunning=false;$("voiceMicTest").disabled=false;summary()}
 function speakerDone(){clearTimeout(speakerTimer);speakerRunning=false;$("voiceSpeakerTest").disabled=false;summary()}
 $("voiceCheck").onclick=()=>dialog.showModal();
 $("voiceMicTest").onclick=()=>{
  if(micRunning||speakerRunning)return;
  transcript="";speechReturned=false;mic="awaiting speech";$("voiceMicTest").disabled=true;
  $("voiceTranscript").classList.add("hidden");$("voiceMicConfirm").classList.add("hidden");
  status("voiceMicStatus","Waiting for microphone permission…");micRunning=true;summary();
  micTimer=setTimeout(()=>{
   if(!micRunning)return;stopRecognition();mic="timed out";status("voiceMicStatus","No result. Check permissions or try again.","fail");micDone();
  },25000);
  const started=recognizeVoice({
   onStart:()=>status("voiceMicStatus","Listening… say the sample phrase."),
   onResult:text=>{transcript=text;speechReturned=true;mic="recognized, awaiting confirmation";$("voiceTranscript").textContent="Recognized: "+text;
    $("voiceTranscript").classList.remove("hidden");$("voiceMicConfirm").classList.remove("hidden");status("voiceMicStatus","Speech recognized. Does it match your words?");summary();},
   onError:code=>{mic="failed";status("voiceMicStatus",voiceError(code),"fail");micDone()},
   onEnd:()=>{if(!speechReturned&&mic==="awaiting speech"){mic="no speech";status("voiceMicStatus","No words recognized. Try again.","fail")}micDone()}
  });
  if(!started)micDone();
 };
 $("voiceMicConfirm").onclick=()=>{if(!speechReturned)return;mic="confirmed";status("voiceMicStatus","Microphone verified: transcript confirmed.","pass");$("voiceMicConfirm").classList.add("hidden");summary()};
 $("voiceSpeakerTest").onclick=()=>{
  if(micRunning||speakerRunning)return;
  played=false;speaker="awaiting playback";speakerRunning=true;$("voiceSpeakerTest").disabled=true;
  $("voiceSpeakerConfirm").classList.add("hidden");$("voiceSpeakerFail").classList.add("hidden");
  status("voiceSpeakerStatus","Starting audio playback…");summary();
  speakerTimer=setTimeout(()=>{
   if(!speakerRunning)return;stopSpeech();speaker="timed out";status("voiceSpeakerStatus","Playback did not complete. Check system audio and browser voices.","fail");speakerDone()
  },25000);
  const started=speakText(phrase,{
   onStart:()=>status("voiceSpeakerStatus","Playing the test phrase…"),
   onEnd:()=>{played=true;speaker="playback ended, awaiting confirmation";status("voiceSpeakerStatus","Playback finished. Did you hear the phrase?");
    $("voiceSpeakerConfirm").classList.remove("hidden");$("voiceSpeakerFail").classList.remove("hidden");speakerDone()},
   onError:code=>{speaker="failed";status("voiceSpeakerStatus",code==="unsupported"?"Speech synthesis is not supported in this browser.":"Could not play the test phrase ("+code+"). Check your audio output.","fail");speakerDone()}
  });
  if(!started)speakerDone();
 };
 $("voiceSpeakerConfirm").onclick=()=>{if(!played)return;speaker="confirmed";status("voiceSpeakerStatus","Speaker verified: you heard the phrase.","pass");$("voiceSpeakerConfirm").classList.add("hidden");$("voiceSpeakerFail").classList.add("hidden");summary()};
 $("voiceSpeakerFail").onclick=()=>{speaker="not audible";status("voiceSpeakerStatus","Playback was not audible. Check volume, mute and output device.","fail");$("voiceSpeakerConfirm").classList.add("hidden");$("voiceSpeakerFail").classList.add("hidden");summary()};
 $("voiceCopy").onclick=async()=>{
  const report=["Twiggy Genie voice device check",new Date().toISOString(),"Microphone: "+mic,"Transcript: "+(transcript||"(none)"),"Speaker: "+speaker,"Browser: "+navigator.userAgent,"Note: microphone accuracy and audibility are self-confirmed by the user."].join("\n");
  try{await navigator.clipboard.writeText(report);$("voiceReport").textContent="Report copied. Paste it into chat."}catch{$("voiceReport").textContent=report}
 };
 $("voiceClose").onclick=()=>dialog.close();
 dialog.addEventListener("close",()=>{
  if(micRunning){stopRecognition();mic="cancelled";status("voiceMicStatus","Test cancelled.");micDone()}
  if(speakerRunning){stopSpeech();speaker="cancelled";status("voiceSpeakerStatus","Test cancelled.");speakerDone()}
 });
})();
