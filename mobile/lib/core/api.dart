import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
typedef Json = Map<String, dynamic>;
class ApiException implements Exception {
  final String message; final int status;
  const ApiException(this.message, [this.status=0]);
  @override String toString()=>message;
}
class Api {
  Api({String origin=const String.fromEnvironment('HISAAB_API_URL')}) : base=Uri.tryParse(origin);
  final Uri? base;
  final storage=const FlutterSecureStorage();
  String? _token;
  int _sessionGeneration=0;
  bool get configured => base!=null && base!.scheme=='https' && base!.host.isNotEmpty && base!.userInfo.isEmpty && (base!.path.isEmpty||base!.path=='/') && !base!.hasQuery && !base!.hasFragment;
  String get _key=>'hisaab_session_${base!.host}_${base!.port}';
  Future<bool> restore() async {if(!configured)return false;_token=await storage.read(key:_key);return _token!=null;}
  Future<void> logout({bool revoke=false}) async {
    if(revoke&&_token!=null){try{await call('logout',{});}catch(_){} }
    _sessionGeneration++;_token=null;if(configured)await storage.delete(key:_key);
  }
  Future<Json> login(String email,String password) async {
    final generation=++_sessionGeneration;
    final data=await call('mobile/login',{'email':email,'password':password}) as Json;
    if(generation!=_sessionGeneration)throw const ApiException('Session changed.');
    _token=data['token'] as String;
    await storage.write(key:_key,value:_token);
    return await call('session') as Json;
  }
  Future<dynamic> call(String path,[Json? body]) async {
    if(!configured)throw const ApiException('Configure the authorized HTTPS backend first.');
    final generation=_sessionGeneration,token=_token;
    final client=HttpClient()..connectionTimeout=const Duration(seconds:15);
    try{
      final uri=base!.resolve('/api/$path');
      final req=await client.openUrl(body==null?'GET':'POST',uri).timeout(const Duration(seconds:20));
      req.followRedirects=false;
      req.headers.set(HttpHeaders.acceptHeader,'application/json');
      if(token!=null)req.headers.set(HttpHeaders.authorizationHeader,'Bearer $token');
      if(body!=null){req.headers.contentType=ContentType.json;req.write(jsonEncode(body));}
      final res=await req.close().timeout(const Duration(seconds:75));
      final bytes=await res.fold<List<int>>([], (a,b){if(a.length+b.length>8*1024*1024)throw const ApiException('Response exceeds limit.');return a..addAll(b);}).timeout(const Duration(seconds:75));
      if(generation!=_sessionGeneration)throw const ApiException('Session changed.');
      if(res.statusCode==401){await logout();throw const ApiException('Sign in required.',401);}
      if(res.statusCode<200||res.statusCode>=300){String message='Request failed.';try{final j=jsonDecode(utf8.decode(bytes));if(j is Map&&j['detail'] is String)message=j['detail'] as String;}catch(_){}throw ApiException(message,res.statusCode);}
      return jsonDecode(utf8.decode(bytes));
    } on TimeoutException {throw const ApiException('Connection timed out. Check your records before retrying.');}
    finally{client.close(force:true);}
  }
  Future<WebSocket> connectLive() async {
    if(!configured||_token==null)throw const ApiException('Sign in to use voice.');
    final uri=base!.replace(scheme:'wss',path:'/ws/live');
    final generation=_sessionGeneration;
    final pending=WebSocket.connect(uri.toString(),headers:{HttpHeaders.authorizationHeader:'Bearer $_token'});
    WebSocket socket;
    try{socket=await pending.timeout(const Duration(seconds:15));}on TimeoutException{unawaited(pending.then((s)=>s.close()).then<void>((_) {},onError:(Object _){}));rethrow;}
    if(generation!=_sessionGeneration){await socket.close();throw const ApiException('Session changed.');}
    return socket;
  }
}
