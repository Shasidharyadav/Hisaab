import 'dart:math' as math;
import 'package:flutter/material.dart';
import 'i18n.dart';
const paper=Color(0xfff8f7f2), forest=Color(0xff193f32), ink=Color(0xff19392e), accent=Color(0xffd8f4a4), muted=Color(0xff52695d), line=Color(0xffdce3d9), soft=Color(0xffedf1e7);
ThemeData theme()=>ThemeData(useMaterial3:true,fontFamily:'Roboto',scaffoldBackgroundColor:paper,colorScheme:ColorScheme.fromSeed(seedColor:forest,surface:paper),appBarTheme:const AppBarTheme(backgroundColor:paper,foregroundColor:ink,scrolledUnderElevation:0),textTheme:const TextTheme(headlineLarge:TextStyle(fontSize:37,height:1.03,fontWeight:FontWeight.w700,letterSpacing:-1.9,color:ink),titleLarge:TextStyle(fontWeight:FontWeight.w700,color:ink),bodyMedium:TextStyle(color:ink)),bottomSheetTheme:const BottomSheetThemeData(backgroundColor:Colors.white,surfaceTintColor:Colors.transparent,shape:RoundedRectangleBorder(borderRadius:BorderRadius.vertical(top:Radius.circular(28)))),chipTheme:ChipThemeData(backgroundColor:paper,selectedColor:accent,side:const BorderSide(color:line),shape:RoundedRectangleBorder(borderRadius:BorderRadius.circular(24)),labelStyle:const TextStyle(fontFamily:'Roboto',color:forest,fontSize:12,fontWeight:FontWeight.w600)),inputDecorationTheme:InputDecorationTheme(filled:true,fillColor:Colors.white,contentPadding:const EdgeInsets.symmetric(horizontal:15,vertical:15),border:OutlineInputBorder(borderRadius:BorderRadius.circular(14),borderSide:const BorderSide(color:line)),enabledBorder:OutlineInputBorder(borderRadius:BorderRadius.circular(14),borderSide:const BorderSide(color:line)),focusedBorder:OutlineInputBorder(borderRadius:BorderRadius.circular(14),borderSide:const BorderSide(color:forest,width:1.6))),filledButtonTheme:FilledButtonThemeData(style:FilledButton.styleFrom(backgroundColor:forest,foregroundColor:Colors.white,minimumSize:const Size(48,48),shape:RoundedRectangleBorder(borderRadius:BorderRadius.circular(14)))));
class Section extends StatelessWidget{
  const Section(this.title,{super.key,this.trailing});final String title;final Widget? trailing;
  @override Widget build(BuildContext context)=>Padding(padding:const EdgeInsets.only(top:22,bottom:10),child:Row(children:[Expanded(child:LText(title,style:Theme.of(context).textTheme.titleLarge)),if(trailing!=null)Flexible(child:trailing!)]));
}
class LedgerRow extends StatelessWidget{
 const LedgerRow({super.key,required this.title,required this.detail,required this.value,this.icon=Icons.receipt_long_outlined,this.onTap});
 final String title,detail,value;final IconData icon;final VoidCallback? onTap;
 @override Widget build(BuildContext context)=>Column(children:[ListTile(contentPadding:EdgeInsets.zero,leading:CircleAvatar(backgroundColor:soft,foregroundColor:forest,child:Icon(icon,size:20)),title:Text(title,style:const TextStyle(fontWeight:FontWeight.w700)),subtitle:Text(detail,style:const TextStyle(color:muted)),trailing:ConstrainedBox(constraints:const BoxConstraints(maxWidth:120),child:Text(value,textAlign:TextAlign.end,style:const TextStyle(fontWeight:FontWeight.w700))),onTap:onTap),const Divider(height:1,color:line)]);
}

class SignatureOrb extends StatelessWidget {
 const SignatureOrb({super.key,required this.active,required this.onTap,this.large=false,this.processing=false});
 final bool active,large,processing; final VoidCallback? onTap;
 @override Widget build(BuildContext context) {
   final dimension=large?148.0:106.0;
   return Semantics(button:true,enabled:onTap!=null,label:tr(active?'Finish recording':'Start recording'),child:Material(color:Colors.transparent,child:InkWell(onTap:onTap,customBorder:const CircleBorder(),child:SizedBox(width:dimension,height:dimension,child:Stack(alignment:Alignment.center,children:[
    Positioned.fill(child:CustomPaint(painter:_OrbRings(active:active||processing))),
    AnimatedContainer(duration:const Duration(milliseconds:220),width:large?88:65,height:large?88:65,decoration:BoxDecoration(shape:BoxShape.circle,gradient:const RadialGradient(center:Alignment(-.4,-.5),radius:1.1,colors:[Color(0xfff3ffce),accent,Color(0xffa0c67e)]),boxShadow:[BoxShadow(color:accent.withValues(alpha:active ? 0.35 : 0.18),blurRadius:22,spreadRadius:3)]),child:Center(child:processing?const SizedBox(width:25,height:25,child:CircularProgressIndicator(strokeWidth:2.5,color:forest)):Icon(active?Icons.stop_rounded:Icons.mic_none_rounded,color:forest,size:large?39:30)))
   ])))));
 }
}
class _OrbRings extends CustomPainter{
 const _OrbRings({required this.active});final bool active;
 @override void paint(Canvas c,Size size){final center=size.center(Offset.zero);final radius=size.shortestSide/2;final p=Paint()..style=PaintingStyle.stroke..strokeWidth=1..color=accent.withValues(alpha:active ? 0.46 : 0.21);
  c.drawCircle(center,radius*.73,p);c.drawCircle(center,radius*.92,p);
  for(int i=0;i<40;i++){final a=i*math.pi/20;final r1=radius*.82,r2=radius*(i%5==0 ? 0.97 : 0.87);c.drawLine(center+Offset(math.cos(a)*r1,math.sin(a)*r1),center+Offset(math.cos(a)*r2,math.sin(a)*r2),p);}
 }
 @override bool shouldRepaint(_OrbRings old)=>old.active!=active;
}
class SignatureNav extends StatelessWidget{
 const SignatureNav({super.key,required this.index,required this.onSelect});
 final int index;final ValueChanged<int> onSelect;
 static const labels=['Home','Stock','Speak','Credit','Activity'];
 static const icons=[Icons.home_outlined,Icons.inventory_2_outlined,Icons.mic_none_rounded,Icons.account_balance_wallet_outlined,Icons.insights_outlined];
 @override Widget build(BuildContext context)=>DecoratedBox(decoration:const BoxDecoration(color:Colors.white,border:Border(top:BorderSide(color:line))),child:SafeArea(top:false,child:Padding(padding:const EdgeInsets.fromLTRB(6,6,6,5),child:Row(children:List.generate(5,(i)=>Expanded(child:Semantics(button:true,selected:index==i,label:tr(labels[i]),child:InkWell(onTap:()=>onSelect(i),borderRadius:BorderRadius.circular(16),child:SizedBox(height:64,child:Column(mainAxisAlignment:MainAxisAlignment.center,children:[
   Container(width:43,height:i==2?43:30,decoration:BoxDecoration(color:i==2?forest:index==i?soft:Colors.transparent,borderRadius:BorderRadius.circular(i==2?24:12)),child:Icon(icons[i],size:i==2?26:23,color:i==2?accent:index==i?forest:muted)),
   const SizedBox(height:3),FittedBox(fit:BoxFit.scaleDown,child:LText(labels[i],maxLines:1,style:TextStyle(fontSize:10,fontWeight:index==i?FontWeight.w800:FontWeight.w500,color:index==i?forest:muted)))
 ]))))))))));
}
class BrandMark extends StatelessWidget{
 const BrandMark({super.key});
 @override Widget build(BuildContext context)=>Container(width:34,height:34,decoration:BoxDecoration(color:forest,borderRadius:BorderRadius.circular(11)),child:const Icon(Icons.auto_awesome,color:accent,size:19));
}
