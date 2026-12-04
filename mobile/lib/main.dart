import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'core/i18n.dart';
import 'core/api.dart';
import 'core/design.dart';
import 'features/workspace.dart';
Future<void> main() async {WidgetsFlutterBinding.ensureInitialized();await restoreLanguage();runApp(HisaabApp(api:Api()));}
class HisaabApp extends StatelessWidget{
 const HisaabApp({super.key,required this.api});final Api api;
 @override Widget build(BuildContext context)=>ValueListenableBuilder<String>(valueListenable:appLanguage,builder:(_,code,__)=>MaterialApp(title:'Hisaab',debugShowCheckedModeBanner:false,locale:Locale(code),supportedLocales:languageNames.keys.map(Locale.new).toList(),localizationsDelegates:GlobalMaterialLocalizations.delegates,theme:theme(),home:Workspace(api:api)));
}
