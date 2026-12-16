(() => {
 const audio=document.getElementById('audio'); if(!audio) return;
 const $=id=>document.getElementById(id);
 let active={audio:'',vocal:'',instrumental:''}, audioCtx, source, convolver, wet, dry, filter, delay;
 const fmt=s=>{if(!isFinite(s))return '0:00';return Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0')};
 function setupFX(){
   if(audioCtx)return;
   const AC=window.AudioContext||window.webkitAudioContext;if(!AC)return;
   audioCtx=new AC(); source=audioCtx.createMediaElementSource(audio);
   filter=audioCtx.createBiquadFilter();filter.type='lowpass';filter.frequency.value=18000;
   dry=audioCtx.createGain();wet=audioCtx.createGain();convolver=audioCtx.createConvolver();
   const len=audioCtx.sampleRate*2, impulse=audioCtx.createBuffer(2,len,audioCtx.sampleRate);
   for(let c=0;c<2;c++){let d=impulse.getChannelData(c);for(let i=0;i<len;i++)d[i]=(Math.random()*2-1)*Math.pow(1-i/len,2.3);}
   convolver.buffer=impulse;
   source.connect(filter);filter.connect(dry);filter.connect(convolver);convolver.connect(wet);
   dry.connect(audioCtx.destination);wet.connect(audioCtx.destination);wet.gain.value=0;dry.gain.value=1;
 }
 function setMode(){
   const mode=$('mode').value; const speed=$('speed');
   if(mode==='vocal'){
     if(!active.vocal){alert('No licensed vocal-only track was provided for this song.');$('mode').value='original';return;}
     audio.src=active.vocal; audio.play().catch(()=>{});
   } else if(mode==='original'||mode==='custom'){
     if(audio.src!==active.audio){audio.src=active.audio;audio.play().catch(()=>{});}
   } else if(mode==='slow'){
     speed.value='0.75';audio.playbackRate=.75;setupFX();if(audioCtx){audioCtx.resume();wet.gain.value=Number($('reverb').value)/100*.65;dry.gain.value=.9;}
   }
   if(mode!=='slow'&&audioCtx){wet.gain.value=mode==='custom'?Number($('reverb').value)/100*.6:0;}
 }
 document.querySelectorAll('.play-track').forEach(btn=>btn.addEventListener('click',()=>{
   active={audio:btn.dataset.audio,vocal:btn.dataset.vocal||'',instrumental:btn.dataset.instrumental||''};
   $('now-title').textContent=btn.dataset.title; audio.src=active.audio; audio.play().catch(()=>{});
   $('mode').value='original'; $('player').scrollIntoView({behavior:'smooth',block:'center'});
 }));
 $('toggle-play').addEventListener('click',()=>{if(audio.paused)audio.play();else audio.pause();});
 $('speed').addEventListener('change',e=>audio.playbackRate=Number(e.target.value));
 $('mode').addEventListener('change',setMode);
 $('reverb').addEventListener('input',()=>{setupFX();if(audioCtx){audioCtx.resume();wet.gain.value=Number($('reverb').value)/100*.7;}});
 $('space').addEventListener('input',e=>{setupFX();if(audioCtx)filter.frequency.value=1800+Number(e.target.value)*170;});
 $('background').addEventListener('change',e=>document.body.dataset.theme=e.target.value);
 audio.addEventListener('play',()=>{$('toggle-play').textContent='Ⅱ';if(audioCtx)audioCtx.resume();});
 audio.addEventListener('pause',()=>$('toggle-play').textContent='▶');
 audio.addEventListener('timeupdate',()=>{$('current-time').textContent=fmt(audio.currentTime);$('duration').textContent=fmt(audio.duration);$('seek').value=audio.duration?audio.currentTime/audio.duration*100:0;});
 $('seek').addEventListener('input',e=>{if(audio.duration)audio.currentTime=audio.duration*Number(e.target.value)/100;});
 $('translate').addEventListener('click',async()=>{
   const lyrics=$('source-lyrics').value.trim();if(!lyrics){alert('Paste lyrics you own or are licensed to use first.');return;}
   $('translate').disabled=true;$('translate').textContent='Generating…';
   try{const r=await fetch('/api/lyrics/translate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lyrics,language:$('lyric-language').value})});const data=await r.json();$('translated-lyrics').textContent=data.lyrics||data.error;}
   catch(e){$('translated-lyrics').textContent='Could not reach the translation service.';}
   finally{$('translate').disabled=false;$('translate').textContent='Generate translation';}
 });
})();
