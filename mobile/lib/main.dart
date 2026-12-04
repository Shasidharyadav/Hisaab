import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'core/i18n.dart';
import 'core/api.dart';
import 'core/design.dart';
import 'features/workspace.dart';
Future<void> main() async {WidgetsFlutterBinding.ensureInitialized();await restoreLanguage();runApp(HisaabApp(api:Api()));}
class HisaabApp extends StatelessWidget{
 const HisaabApp({super.key,required this.api});final Api api;
 @override Widget build(BuildContext context)=>ValueListenableBuilder<String>(valueListenable:appLanguage,builder:(_,code,__)=>MaterialApp(title:'Hisaab',debugShowCheckedModeBanner:false,locale:Locale(code.split('-').first),supportedLocales:languageNames.keys.map((c)=>Locale(c.split('-').first)).where(GlobalMaterialLocalizations.delegate.isSupported).toSet().toList(),builder:(context,child)=>Directionality(textDirection:isRtl?TextDirection.rtl:TextDirection.ltr,child:child!),localizationsDelegates:GlobalMaterialLocalizations.delegates,theme:theme(),home:Workspace(api:api)));
}
