import 'package:flutter/material.dart';
import 'core/api.dart';
import 'core/design.dart';
import 'features/workspace.dart';
void main()=>runApp(HisaabApp(api:Api()));
class HisaabApp extends StatelessWidget{
 const HisaabApp({super.key,required this.api});final Api api;
 @override Widget build(BuildContext context)=>MaterialApp(title:'Hisaab',debugShowCheckedModeBanner:false,theme:theme(),home:Workspace(api:api));
}
