import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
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
  bool _playerOpen=false,_playing=false,_disposed=false,_closing=false;
  bool recording=false,processing=false,connecting=false;
  int _epoch=0;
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
    connecting=true;status('Connecting…');
    try{
      if(!await recorder.hasPermission())throw const ApiException('Microphone access is required.');
      await stopAudio();
      if(_socket==null){
        final ready=Completer<void>();
        final socket=await api.connectLive();if(_disposed||_closing){await socket.close();return;}_socket=socket;
        _socketSub=socket.listen((data){
          if(data is List<int>){final epoch=_epoch;_audio=_audio.then((_)=>_output(data,epoch)).catchError((Object e){if(!_disposed)status('Audio playback unavailable.');});return;}
          if(data is! String)return;
          try{
            final m=jsonDecode(data) as Json;
            if(m['type']=='ready'&&!ready.isCompleted)ready.complete();
            if(m['type']=='error'){if(!ready.isCompleted)ready.completeError(ApiException('${m['text']}'));status('${m['text']}');unawaited(close());}
            if(m['type']=='turn_complete'){processing=false;status('Ready for your next request');}
            if(m['type']=='interrupted')unawaited(stopAudio());
            event(m);
          }catch(_){status('Unexpected assistant response.');}
        },onError:(Object e){if(!ready.isCompleted)ready.completeError(const ApiException('Voice connection failed.'));unawaited(close());},onDone:(){if(!ready.isCompleted)ready.completeError(const ApiException('Voice connection closed.'));unawaited(close());});
        await ready.future.timeout(const Duration(seconds:20));
      }
      if(_disposed||_closing||_socket==null)return;
      final stream=await recorder.startStream(const RecordConfig(encoder:AudioEncoder.pcm16bits,sampleRate:16000,numChannels:1,echoCancel:true,noiseSuppress:true));
      if(_disposed||_closing||_socket==null){await recorder.stop();return;}
      recording=true;status('Listening…');
      _micSub=stream.listen((chunk){
        if(recording&&_socket!=null){for(int start=0;start<chunk.length;start+=32000){final end=(start+32000<chunk.length)?start+32000:chunk.length;_socket!.add(Uint8List.sublistView(chunk,start,end));}}
      },onError:(Object e){unawaited(close());});
      _timer=Timer(const Duration(seconds:60),(){unawaited(finish());});
    }catch(e){await close();if(!_disposed)status(e.toString());}
    finally{connecting=false;}
  }
  Future<void> finish() async {
    if(!recording)return;
    _timer?.cancel();
    try{await recorder.stop();await _micSub?.cancel();_micSub=null;recording=false;processing=true;_socket?.add(jsonEncode({'type':'end_audio'}));status('Checking your business records…');}
    catch(_){await close();status('Recording ended unexpectedly.');}
  }
  Future<void> close() async {
    if(_closing)return;_closing=true;_timer?.cancel();final was=recording;recording=false;processing=false;
    try{if(_recorder!=null&&(was||await recorder.isRecording()))await recorder.stop();}catch(_){}
    await _micSub?.cancel();_micSub=null;final s=_socket;_socket=null;await _socketSub?.cancel();_socketSub=null;await s?.close();
    try{await stopAudio();}catch(_){}
    _closing=false;if(!_disposed)status('Voice session closed');
  }
  Future<void> dispose() async {_disposed=true;await close();await _recorder?.dispose();if(_playerOpen)await _player?.closePlayer();}
}
