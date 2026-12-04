import 'dart:async';
import 'dart:io';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'api.dart';

/// Explicit opt-in only; no analytics or token sharing by default.
class ShopNotifications {
 ShopNotifications(this.api);final Api api;
 final _storage=const FlutterSecureStorage();
 StreamSubscription<String>? _refresh;
 String? _token;
 String? _owner;
 static const project=String.fromEnvironment('HISAAB_FIREBASE_PROJECT');
 static const sender=String.fromEnvironment('HISAAB_FIREBASE_SENDER_ID');
 static const apiKey=String.fromEnvironment('HISAAB_FIREBASE_API_KEY');
 static const android=String.fromEnvironment('HISAAB_FIREBASE_ANDROID_APP_ID');
 static const ios=String.fromEnvironment('HISAAB_FIREBASE_IOS_APP_ID');
 bool get configured=>project.isNotEmpty&&sender.isNotEmpty&&apiKey.isNotEmpty&&(Platform.isAndroid?android.isNotEmpty:Platform.isIOS&&ios.isNotEmpty);
 String get _key=>'hisaab_fcm_owner';
 Future<FirebaseMessaging> _client()async{
  if(!configured)throw const ApiException('Firebase push is not configured for this build.');
  if(Firebase.apps.isEmpty)await Firebase.initializeApp(options:FirebaseOptions(apiKey:apiKey,appId:Platform.isAndroid?android:ios,messagingSenderId:sender,projectId:project,iosBundleId:Platform.isIOS?'com.teamkeystone.hisaab':null));
  final m=FirebaseMessaging.instance;
  await m.setAutoInitEnabled(false);
  return m;
 }
 Future<void> enable(String owner)async{
  final m=await _client();
  final permission=await m.requestPermission(alert:true,badge:true,sound:true);
  if(permission.authorizationStatus!=AuthorizationStatus.authorized&&permission.authorizationStatus!=AuthorizationStatus.provisional)throw const ApiException('Notification permission was not granted.');
  if(Platform.isIOS&&await m.getAPNSToken()==null)throw const ApiException('Apple push token is not ready. Check signed push configuration.');
  final token=await m.getToken();
  if(token==null)throw const ApiException('Device registration is unavailable.');
  try{await api.call('notifications/register',{'token':token});}catch(_){await m.deleteToken();rethrow;}
  _token=token;_owner=owner;await _storage.write(key:_key,value:owner);
  await _refresh?.cancel();
  _refresh=m.onTokenRefresh.listen((next)async{
   final previous=_token;
   if(_owner!=owner)return;
   try{
    await api.call('notifications/register',{'token':next});
    if(_owner!=owner)return;
    _token=next;
    if(previous!=null&&previous!=next)await api.call('notifications/unregister',{'token':previous});
   }catch(_){/* registration expires on the server; never print tokens */}
  });
 }
 Future<void> renew(String owner)async{
  if(!configured||await _storage.read(key:_key)!=owner)return;
  final m=await _client();
  if((await m.getNotificationSettings()).authorizationStatus!=AuthorizationStatus.authorized)return;
  // Permission was previously granted; refresh an existing opt-in.
  await enable(owner);
 }
 Future<void> disable()async{
  final previousOwner=await _storage.read(key:_key);
  _owner=null;await _refresh?.cancel();_refresh=null;
  await _storage.delete(key:_key);
  if(!configured||(_token==null&&previousOwner==null))return;
  final m=await _client();
  final token=_token??await m.getToken();_token=null;
  try{if(token!=null)await api.call('notifications/unregister',{'token':token});}finally{await m.deleteToken();}
 }
 Future<void> dispose()async{_owner=null;await _refresh?.cancel();}
}
