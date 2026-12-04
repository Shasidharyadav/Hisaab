import 'package:flutter/material.dart';
const paper=Color(0xfff8f7f2), forest=Color(0xff193f32), ink=Color(0xff19392e), accent=Color(0xffd8f4a4), muted=Color(0xff52695d), line=Color(0xffdce3d9), soft=Color(0xffedf1e7);
ThemeData theme()=>ThemeData(useMaterial3:true,scaffoldBackgroundColor:paper,colorScheme:ColorScheme.fromSeed(seedColor:forest,surface:paper),appBarTheme:const AppBarTheme(backgroundColor:paper,foregroundColor:ink,scrolledUnderElevation:0),textTheme:const TextTheme(headlineLarge:TextStyle(fontSize:37,fontWeight:FontWeight.w600,letterSpacing:-1.8,color:ink),titleLarge:TextStyle(fontWeight:FontWeight.w700,color:ink),bodyMedium:TextStyle(color:ink)),inputDecorationTheme:InputDecorationTheme(filled:true,fillColor:Colors.white,border:OutlineInputBorder(borderRadius:BorderRadius.circular(14),borderSide:const BorderSide(color:line))),filledButtonTheme:FilledButtonThemeData(style:FilledButton.styleFrom(backgroundColor:forest,foregroundColor:Colors.white,minimumSize:const Size(48,48),shape:RoundedRectangleBorder(borderRadius:BorderRadius.circular(14)))));
class Section extends StatelessWidget{
  const Section(this.title,{super.key,this.trailing});final String title;final Widget? trailing;
  @override Widget build(BuildContext context)=>Padding(padding:const EdgeInsets.only(top:22,bottom:10),child:Row(children:[Expanded(child:Text(title,style:Theme.of(context).textTheme.titleLarge)),if(trailing!=null)trailing!]));
}
class LedgerRow extends StatelessWidget{
 const LedgerRow({super.key,required this.title,required this.detail,required this.value,this.icon=Icons.receipt_long_outlined,this.onTap});
 final String title,detail,value;final IconData icon;final VoidCallback? onTap;
 @override Widget build(BuildContext context)=>Column(children:[ListTile(contentPadding:EdgeInsets.zero,leading:CircleAvatar(backgroundColor:soft,foregroundColor:forest,child:Icon(icon,size:20)),title:Text(title,style:const TextStyle(fontWeight:FontWeight.w700)),subtitle:Text(detail,style:const TextStyle(color:muted)),trailing:ConstrainedBox(constraints:const BoxConstraints(maxWidth:120),child:Text(value,textAlign:TextAlign.end,style:const TextStyle(fontWeight:FontWeight.w700))),onTap:onTap),const Divider(height:1,color:line)]);
}
