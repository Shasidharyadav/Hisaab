// Stream mono PCM16 at 16 kHz from the native device sample rate.
class HisaabPCM extends AudioWorkletProcessor {
    constructor(){
        super();
        this.phase=0;
        this.sum=0;
        this.count=0;
        this.buf=new Int16Array(1600);
        this.offset=0;
        this.rate=16000/sampleRate;
        this.flushed=false;
        this.port.onmessage=event=>{
            if(event.data!=='flush'||this.flushed)return;
            this.flushed=true;
            if(this.count)this.pushSample(this.sum/this.count);
            if(this.offset)this.sendBuffer(this.buf.slice(0,this.offset));
            this.port.postMessage({flushed:true});
        };
    }
    sendBuffer(buffer){
        this.port.postMessage({pcm:buffer.buffer},[buffer.buffer]);
    }
    pushSample(sample){
        const n=Math.max(-1,Math.min(1,sample));
        this.buf[this.offset++]=n<0?n*32768:n*32767;
        if(this.offset===this.buf.length){
            this.sendBuffer(this.buf);
            this.buf=new Int16Array(1600);
            this.offset=0;
        }
    }
    process(inputs){
        if(this.flushed)return false;
        const channel=inputs[0]?.[0];
        if(!channel?.length)return true;
        let power=0;
        for(const sample of channel){
            power+=sample*sample;
            this.sum+=sample;
            this.count++;
            this.phase+=this.rate;
            if(this.phase>=1){
                this.phase-=1;
                this.pushSample(this.sum/this.count);
                this.sum=0;
                this.count=0;
            }
        }
        this.port.postMessage({level:Math.sqrt(power/channel.length)});
        return true;
    }
}
registerProcessor('hisaab-pcm',HisaabPCM);
