// Stream mono PCM16 at 16kHz from the native device sample rate.
class HisaabPCM extends AudioWorkletProcessor {
 constructor(){super();this.phase=0;this.sum=0;this.count=0;this.buf=new Int16Array(1600);this.offset=0;this.rate=16000/sampleRate;this.port.onmessage=e=>{if(e.data==='flush'&&this.offset){const out=this.buf.slice(0,this.offset);this.port.postMessage({pcm:out.buffer},[out.buffer]);this.offset=0}}}
 process(inputs){const ch=inputs[0]?.[0];if(!ch)return true;let power=0;for(let i=0;i<ch.length;i++){const v=ch[i];power+=v*v;this.sum+=v;this.count++;this.phase+=this.rate;if(this.phase>=1){this.phase-=1;const n=Math.max(-1,Math.min(1,this.sum/this.count));this.buf[this.offset++]=n<0?n*32768:n*32767;this.sum=0;this.count=0;if(this.offset===this.buf.length){const b=this.buf;this.port.postMessage({pcm:b.buffer},[b.buffer]);this.buf=new Int16Array(1600);this.offset=0}}}this.port.postMessage({level:Math.sqrt(power/ch.length)});return true}
}
registerProcessor('hisaab-pcm',HisaabPCM);