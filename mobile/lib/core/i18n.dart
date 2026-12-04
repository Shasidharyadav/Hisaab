import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:path_provider/path_provider.dart';
import 'api.dart';
import 'catalog.dart' as built;

final languageNames=<String,String>{...built.languageNames};
final appLanguage=ValueNotifier<String>('en');
const _prefs=FlutterSecureStorage();
final _remote=<String,Map<String,String>>{};
final _api=Api();
final _code=RegExp(r'^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}$');
bool validCode(String code)=>code.length<=32&&_code.hasMatch(code);
bool get machineTranslated=>_remote.containsKey(appLanguage.value);
bool get isRtl=>RegExp(r'^(ar|fa|he|iw|ur|ps|sd|yi|ug|dv|ckb)(-|$)').hasMatch(appLanguage.value);
const _critical={'Confirm & record','Discard','Review sale','Review transaction','Cash received (₹)','Credit limit (₹)','Amount (₹)','Leave blank for full cash'};
Future<Directory> _cache()async{
 final root=await getApplicationSupportDirectory();
 return Directory('${root.path}/hisaab-language-packs-v1').create(recursive:true);
}
bool _install(dynamic data){
 if(data is! Map||data['code'] is! String||data['name'] is! String||data['version'] is! String||data['machine_translated']!=true)return false;
 final code=data['code'] as String,name=data['name'] as String;
 if(!validCode(code)||built.languageNames.containsKey(code)||name.isEmpty||name.length>120||!RegExp(r'^[a-f0-9]{64}$').hasMatch(data['version'] as String))return false;
 final raw=data['messages'];final source=built.catalog['en']!;
 if(raw is! Map||raw.length!=source.length||!source.keys.every((k)=>raw[k] is String&&(raw[k] as String).trim().isNotEmpty&&(raw[k] as String).length<=1000))return false;
 _remote[code]=Map<String,String>.from(raw);languageNames[code]=name;return true;
}
Future<void> restoreLanguage() async {
 try{
   final dir=await _cache();
   await for(final file in dir.list()){
    if(file is File&&file.path.endsWith('.json')){try{if(await file.length()<=256*1024)_install(jsonDecode(await file.readAsString()));}catch(_){}}
   }
 }catch(_){}
 try{final v=await _prefs.read(key:'hisaab_ui_locale');if(languageNames.containsKey(v))appLanguage.value=v!;}catch(_){}
}
Future<Map<String,String>> availableLanguages()async{
 final result=<String,String>{...languageNames};
 if(!_api.configured)return result;
 try{final response=await _api.call('localization/languages').timeout(const Duration(seconds:7)) as Map;
  for(final row in ((response['languages'] as List?)??[]).take(500)){
   if(row is Map&&row['code'] is String&&row['name'] is String&&validCode(row['code'] as String)&&!result.containsKey(row['code']))result[row['code'] as String]=row['name'] as String;
  }
 }catch(_){}
 return result;
}
Future<void> chooseLanguage(String code) async {
 if(!validCode(code))return;
 if(!languageNames.containsKey(code)){
   final data=await _api.call('localization/packs/${Uri.encodeComponent(code)}').timeout(const Duration(seconds:10));
   if(data is! Map||data['code']!=code||!_install(data))throw const ApiException('Language pack unavailable.');
   try{final dir=await _cache();final f=File('${dir.path}/$code.json');final tmp=File('${f.path}.tmp');await tmp.writeAsString(jsonEncode(data),flush:true);await tmp.rename(f.path);}catch(_){}
 }
 appLanguage.value=code;
 try{await _prefs.write(key:'hisaab_ui_locale',value:code);}catch(_){}
}
String tr(String text){
 if(appLanguage.value=='en')return text;
 final source=built.aliases[text]??text;
 final translated=(built.catalog[appLanguage.value]??_remote[appLanguage.value])?[source];
 if(translated==null)return text;
 return machineTranslated&&_critical.contains(source)?'$translated / $source':translated;
}
class LText extends StatelessWidget{
 const LText(this.text,{super.key,this.style,this.textAlign,this.maxLines,this.overflow});
 final String text;final TextStyle? style;final TextAlign? textAlign;final int? maxLines;final TextOverflow? overflow;
 @override Widget build(BuildContext context)=>ValueListenableBuilder<String>(valueListenable:appLanguage,builder:(_,__,___)=>Text(tr(text),style:style,textAlign:textAlign,maxLines:maxLines,overflow:overflow));
}
Future<void> openLanguagePicker(BuildContext context)async{
 final future=availableLanguages();
 final choice=await showModalBottomSheet<String>(context:context,isScrollControlled:true,showDragHandle:true,builder:(ctx)=>SafeArea(child:Padding(padding:const EdgeInsets.fromLTRB(20,0,20,16),child:Column(mainAxisSize:MainAxisSize.min,crossAxisAlignment:CrossAxisAlignment.start,children:[
  const LText('Choose your language',style:TextStyle(fontSize:22,fontWeight:FontWeight.w700)),const SizedBox(height:8),
  Flexible(child:FutureBuilder<Map<String,String>>(future:future,builder:(_,snapshot){final available=snapshot.data??languageNames;return ListView(shrinkWrap:true,children:available.entries.map((e)=>ListTile(title:Text(e.value),subtitle:built.languageNames.containsKey(e.key)?null:const Text('Google translation'),trailing:appLanguage.value==e.key?const Icon(Icons.check_circle):null,onTap:()=>Navigator.pop(ctx,e.key))).toList());}))
 ]))));
 if(choice!=null){try{await chooseLanguage(choice);}catch(_){if(context.mounted)ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:Text('Language pack unavailable. Your previous language is unchanged.')));}}
}
