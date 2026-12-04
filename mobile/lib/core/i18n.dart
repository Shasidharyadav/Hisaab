import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'catalog.dart';
export 'catalog.dart' show languageNames;
final appLanguage=ValueNotifier<String>('en');
const _prefs=FlutterSecureStorage();
Future<void> restoreLanguage() async {
  try{final v=await _prefs.read(key:'hisaab_ui_locale');if(languageNames.containsKey(v))appLanguage.value=v!;}catch(_){}
}
Future<void> chooseLanguage(String code) async {
  if(!languageNames.containsKey(code))return;
  appLanguage.value=code;
  try{await _prefs.write(key:'hisaab_ui_locale',value:code);}catch(_){}
}
String tr(String text){
  if(appLanguage.value=='en')return text;
  return catalog[appLanguage.value]?[aliases[text]??text]??text;
}
/// A const-compatible text widget used only for authored interface strings.
/// Customer/product names and AI-generated prose are left intact.
class LText extends StatelessWidget{
 const LText(this.text,{super.key,this.style,this.textAlign,this.maxLines,this.overflow});
 final String text;final TextStyle? style;final TextAlign? textAlign;final int? maxLines;final TextOverflow? overflow;
 @override Widget build(BuildContext context)=>ValueListenableBuilder<String>(valueListenable:appLanguage,builder:(_,__,___)=>Text(tr(text),style:style,textAlign:textAlign,maxLines:maxLines,overflow:overflow));
}
Future<void> openLanguagePicker(BuildContext context)async{
 final choice=await showModalBottomSheet<String>(context:context,isScrollControlled:true,showDragHandle:true,builder:(ctx)=>SafeArea(child:Padding(padding:const EdgeInsets.fromLTRB(20,0,20,16),child:Column(mainAxisSize:MainAxisSize.min,crossAxisAlignment:CrossAxisAlignment.start,children:[
  const LText('Choose your language',style:TextStyle(fontSize:22,fontWeight:FontWeight.w700)),const SizedBox(height:8),
  Flexible(child:ListView(shrinkWrap:true,children:languageNames.entries.map((e)=>ListTile(title:Text(e.value),trailing:appLanguage.value==e.key?const Icon(Icons.check_circle):null,onTap:()=>Navigator.pop(ctx,e.key))).toList()))
 ]))));
 if(choice!=null)await chooseLanguage(choice);
}
