import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:flutter/scheduler.dart';
import 'package:record/record.dart';
import 'package:flutter_sound/flutter_sound.dart';
import 'api.dart';

/// Foreground push-to-talk PCM; provider output is 24 kHz, microphone 16 kHz.
/// No audio is written to disk. Close on background/logout.
class LiveVoice {
  LiveVoice(this.api,this.event,this.status);
  final Api api;
  final void Function(Json) event;
  final void Function(String) status;
  AudioRecorder? _recorder;
  FlutterSoundPlayer? _player;
  AudioRecorder get recorder=>_recorder??=AudioRecorder();
  FlutterSoundPlayer get player=>_player??=FlutterSoundPlayer();
  WebSocket? _socket;
  StreamSubscription<dynamic>? _socketSub;
  StreamSubscription<Uint8List>? _micSub;
  Timer? _timer;
  Stopwatch? _voiceStopwatch;
  bool _playerOpen=false,_playing=false,_disposed=false,_closing=false,_finishing=false;
  int _lifecycle=0;
  bool recording=false,processing=false,connecting=false;
  int _epoch=0;
  BytesBuilder? _fallback;
  int _fallbackGeneration=0;
  bool get fallbackRecording=>_fallback!=null&&recording;
  Future<void> _audio=Future.value();
  Future<void> _output(List<int> bytes,int epoch) async {
    if(_disposed||recording||_closing||epoch!=_epoch)return;
    if(!_playerOpen){await player.openPlayer();_playerOpen=true;}
    if(!_playing){await player.startPlayerFromStream(codec:Codec.pcm16,interleaved:true,numChannels:1,sampleRate:24000,bufferSize:4096);_playing=true;}
    await player.feedUint8FromStream(Uint8List.fromList(bytes));
  }
  Future<void> stopAudio() async {_epoch++;await _audio.catchError((Object _){});if(_playing){_playing=false;await player.stopPlayer();}}
  Future<void> start() async {
    if(_disposed||recording||connecting||processing||_closing)return;
    _voiceStopwatch = null;
    final life=_lifecycle;
    connecting=true;status('Connecting…');
    try{
      if(!await recorder.hasPermission())throw const ApiException('Microphone access is required.');
      await stopAudio();
      if(_disposed||_closing||life!=_lifecycle)return;
      if(_socket==null){
        final ready=Completer<void>();
        final socket=await api.connectLive();if(_disposed||_closing||life!=_lifecycle){await socket.close();return;}_socket=socket;
        _socketSub=socket.listen((data){
          if(_socket!=socket||life!=_lifecycle)return;
          if(data is List<int>){final epoch=_epoch;_audio=_audio.then((_)=>_output(data,epoch)).catchError((Object e){if(!_disposed)status('Audio playback unavailable.');});return;}
          if(data is! String)return;
          try{
            final m=jsonDecode(data) as Json;
            if(m['type']=='ready'&&!ready.isCompleted)ready.complete();
            if(m['type']=='error'){if(!ready.isCompleted)ready.completeError(ApiException('${m['text']}'));unawaited(close(message:'${m['text']}'));}
            if(m['type']=='turn_complete'){processing=false;status('Ready for your next request');}
            if(m['type']=='interrupted')unawaited(stopAudio());
            event(m);
          }catch(_){status('Unexpected assistant response.');}
        },onError:(Object e){if(!ready.isCompleted)ready.completeError(const ApiException('Voice connection failed.'));if(_socket==socket)unawaited(close());},onDone:(){if(!ready.isCompleted)ready.completeError(const ApiException('Voice connection closed.'));if(_socket==socket)unawaited(close());});
        await ready.future.timeout(const Duration(seconds:20));
      }
      if(_disposed||_closing||life!=_lifecycle||_socket==null)return;
      final stream=await recorder.startStream(const RecordConfig(encoder:AudioEncoder.pcm16bits,sampleRate:16000,numChannels:1,echoCancel:true,noiseSuppress:true));
      if(_disposed||_closing||life!=_lifecycle||_socket==null){await recorder.stop();return;}
      recording=true;status('Listening…');
      _micSub=stream.listen((chunk){
        if(recording&&_socket!=null){for(int start=0;start<chunk.length;start+=32000){final end=(start+32000<chunk.length)?start+32000:chunk.length;_socket!.add(Uint8List.sublistView(chunk,start,end));}}
      },onError:(Object e){unawaited(close());});
      _timer=Timer(const Duration(seconds:60),(){unawaited(finish());});
    }catch(e){if(life==_lifecycle){await close();if(!_disposed)status(e.toString());}}
    finally{if(life==_lifecycle)connecting=false;}
  }
  Future<void> startFallback() async {
    if(_disposed||recording||processing||connecting||_closing)return;
    await close();
    connecting=true;
    final generation=++_fallbackGeneration;
    status('Connecting…');
    try{
      if(!await recorder.hasPermission())throw const ApiException('Microphone access is required.');
      final stream=await recorder.startStream(const RecordConfig(encoder:AudioEncoder.pcm16bits,sampleRate:16000,numChannels:1,echoCancel:true,noiseSuppress:true));
      if(_disposed||generation!=_fallbackGeneration){await recorder.stop();return;}
      _fallback=BytesBuilder(copy:true);recording=true;status('Recording for transcript review…');
      _micSub=stream.listen((chunk){
        final b=_fallback;if(b==null||!recording)return;
        final remaining=960000-b.length;
        if(remaining>0)b.add(chunk.length<=remaining?chunk:Uint8List.sublistView(chunk,0,remaining));
      },onError:(Object e){unawaited(close());});
      _timer=Timer(const Duration(seconds:29),(){unawaited(finish());});
    }catch(e){await close();if(!_disposed)status(e.toString());}
    finally{connecting=false;}
  }
  Future<void> finishFallback()async{
    final generation=_fallbackGeneration;
    _timer?.cancel();
    try{
      await recorder.stop();if(generation!=_fallbackGeneration)return;await _micSub?.cancel();if(generation!=_fallbackGeneration)return;_micSub=null;
      final data=_fallback?.takeBytes();_fallback=null;recording=false;
      if(data==null||generation!=_fallbackGeneration||_disposed)return;
      processing=true;status('Transcribing…');
      final result=await api.call('agent/transcribe',{'data':base64Encode(data),'language':'auto'}) as Json;
      if(generation!=_fallbackGeneration||_disposed)return;
      event({'type':'fallback_transcript','text':result['transcript']});
      status('Review the transcript before sending.');
    }catch(e){if(generation==_fallbackGeneration&&!_disposed)status(e.toString());}
    finally{if(generation==_fallbackGeneration){recording=false;processing=false;if(!_disposed)event({'type':'fallback_ready'});}}
  }
  Future<void> speakReply(String text,String language) async{
    if(recording||processing||connecting||_closing||_disposed)return;
    final generation=_fallbackGeneration;processing=true;status('Preparing spoken reply…');
    await stopAudio();if(_disposed||generation!=_fallbackGeneration)return;
    try{
      final result=await api.call('agent/speak',{'text':text,'language':language}) as Json;
      if(_disposed||generation!=_fallbackGeneration)return;
      if(!_playerOpen){await player.openPlayer();_playerOpen=true;}
      if(_disposed||generation!=_fallbackGeneration)return;
      _playing=true;
      await player.startPlayer(fromDataBuffer:base64Decode(result['data'] as String),codec:Codec.mp3,whenFinished:(){_playing=false;});
      status('Playing reply');
    }catch(e){if(!_disposed)status(e.toString());}
    finally{if(generation==_fallbackGeneration){processing=false;if(!_disposed)event({'type':'fallback_ready'});}}
  }
  Future<void> finish() async {
    if(_finishing||!recording)return;
    _finishing=true;final life=_lifecycle;
    try{
      if(_fallback!=null){await finishFallback();return;}
      _voiceStopwatch = Stopwatch()..start();
      _timer?.cancel();
      await recorder.stop();if(life!=_lifecycle)return;
      await _micSub?.cancel();if(life!=_lifecycle)return;
      _micSub=null;recording=false;processing=true;_socket?.add(jsonEncode({'type':'end_audio'}));status('Checking your business records…');
    }catch(_){if(life==_lifecycle){await close();status('Recording ended unexpectedly.');}}
    finally{if(life==_lifecycle)_finishing=false;}
  }
  void reportRendered(int turn, String stage, bool Function() isVisible) {
    final stopwatch = _voiceStopwatch;
    final socket = _socket;
    if (stopwatch == null || socket == null) return;
    SchedulerBinding.instance.addPostFrameCallback((_) {
      if (_socket != socket || socket.readyState != WebSocket.open || !isVisible()) return;
      socket.add(jsonEncode({
        'type': 'client_timing',
        'turn_index': turn,
        'stage': stage,
        'elapsed_ms': stopwatch.elapsedMicroseconds / 1000,
      }));
    });
  }
  Future<void> close({String message='Voice session closed'}) async {
    if(_closing)return;_closing=true;_lifecycle++;_finishing=false;connecting=false;_fallbackGeneration++;_fallback=null;_timer?.cancel();final was=recording;recording=false;processing=false;
    _voiceStopwatch = null;
    if (!_disposed) event({'type': 'voice_closed'});
    try{if(_recorder!=null&&(was||await recorder.isRecording()))await recorder.stop();}catch(_){}
    await _micSub?.cancel();_micSub=null;final s=_socket;_socket=null;await _socketSub?.cancel();_socketSub=null;await s?.close();
    try{await stopAudio();}catch(_){}
    _closing=false;if(!_disposed)status(message);
  }
  Future<void> dispose() async {_disposed=true;await close();await _recorder?.dispose();if(_playerOpen)await _player?.closePlayer();}
}
