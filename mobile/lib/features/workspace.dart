import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import '../core/api.dart';
import '../core/models.dart';
import '../core/live.dart';
import '../core/design.dart';
import '../core/notifications.dart';
import '../core/i18n.dart';

class Workspace extends StatefulWidget{
 const Workspace({super.key,required this.api});final Api api;
 @override State<Workspace> createState()=>_WorkspaceState();
}
class _WorkspaceState extends State<Workspace> with WidgetsBindingObserver{
 Api get api=>widget.api;
 late final LiveVoice live;
 late final ShopNotifications notifications;
 bool notificationsOn=false;
 final email=TextEditingController(),password=TextEditingController(),query=TextEditingController(),instruction=TextEditingController();
 Json? session,summary,draft,voicePreview;
 Json state={},alerts={},capabilities={};
 String speechLanguage='en-IN';
 List<Json> workflows=[],conversation=[];
 String voiceStatus='Ready when you are',reply='',error='',briefing='';
 bool initial=true,busy=false,lowOnly=false,dueOnly=false,cloud=false;
 int stockPage=0,creditPage=0;
 int page=0,generation=0;
 List<Json> get products=>rows(state['products']);
 List<Json> get customers=>rows(state['customers']);
 @override void initState(){super.initState();WidgetsBinding.instance.addObserver(this);notifications=ShopNotifications(api);live=LiveVoice(api,onVoice, (s){if(mounted)setState(()=>voiceStatus=s);});unawaited(restore());}
 @override void dispose(){WidgetsBinding.instance.removeObserver(this);unawaited(live.dispose());unawaited(notifications.dispose());api.dispose();for(final c in [email,password,query,instruction]){c.dispose();}super.dispose();}
 @override void didChangeAppLifecycleState(AppLifecycleState s){if(s==AppLifecycleState.paused||s==AppLifecycleState.detached){unawaited(live.close());}}
 Future<void> restore() async {
  try{if(await api.restore()){session=await api.call('session') as Json;await refresh();await renewNotifications();}}
  catch(e){session=null;error=e.toString();}
  finally{if(mounted)setState(()=>initial=false);}
 }
 Future<Json> readLedger() async{
  try{return await api.call('dashboard') as Json;}
  on ApiException catch(e){
   if(e.status!=404)rethrow;
   final records=await Future.wait([api.call('state'),api.call('summary')]);
   return {'state':records[0],'summary':records[1]};
  }
 }
 Future<void> refresh() async{
  final g=generation;final list=await Future.wait([readLedger(),api.call('agent/alerts'),api.call('agent/workflows'),api.call('agent/briefing'),api.call('config')]);
  if(!mounted||g!=generation)return;
  setState((){state=(list[0] as Json)['state'] as Json;summary=(list[0] as Json)['summary'] as Json;alerts=list[1] as Json;workflows=rows(list[2]);briefing=(list[3] as Map?)?['reply']?.toString()??'';cloud=(list[4] as Map)['cloud_configured']==true;capabilities=Map<String,dynamic>.from((list[4] as Map)['capabilities'] as Map? ?? {});stockPage=creditPage=0;});
 }
 Future<void> refreshLedger() async{
  final g=generation;
  final list=await Future.wait([readLedger(),api.call('agent/alerts')]);
  if(!mounted||g!=generation)return;
  setState((){state=(list[0] as Json)['state'] as Json;summary=(list[0] as Json)['summary'] as Json;alerts=list[1] as Json;stockPage=creditPage=0;});
 }
 void rememberWorkflow(dynamic value){
  if(!mounted||value is! Map<String,dynamic>)return;
  setState(()=>workflows=[value,...workflows.where((item)=>item['workflow_id']!=value['workflow_id'])].take(30).toList());
 }
 Future<void> run(Future<void> Function() operation) async{
  if(busy)return;setState((){busy=true;error='';});
  try{await operation();}
  catch(e){if(mounted){setState(()=>error=e.toString());if(e is ApiException&&e.status==401){await signOut();}else{ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:LText(e.toString())));}}}
  finally{if(mounted)setState(()=>busy=false);}
 }
 Future<void> signOut() async{
  generation++;await live.close();try{await notifications.disable();}catch(_){}await api.logout(revoke:true);
  if(!mounted)return;setState((){session=null;summary=null;state={};alerts={};capabilities={};notificationsOn=false;workflows=[];conversation=[];draft=null;voicePreview=null;reply='';briefing='';page=0;password.clear();instruction.clear();query.clear();});
 }
 Future<void> renewNotifications()async{if(capabilities['notifications']!=true||session?['role']!='owner'||!notifications.configured)return;try{await notifications.renew('${session!['shop_id']}:${session!['uid']}');}catch(_){} }
 Future<void> setNotifications(bool enable)async{await run(()async{if(enable){await notifications.enable('${session!['shop_id']}:${session!['uid']}');}else{await notifications.disable();}if(mounted)setState(()=>notificationsOn=enable);});}
 void go(int index){setState((){page=index;query.clear();stockPage=creditPage=0;});}
 void onVoice(Json message){
  if(!mounted||session==null)return;
  final type=message['type'];
  if(type=='fallback_ready'){setState((){});}
  else if(type=='fallback_transcript'){setState(()=>instruction.text=message['text']?.toString()??'');}
  else if(type=='draft_preview' && draft==null && !busy){
   setState(()=>voicePreview=message);
   final turn=message['turn_index'];
   if(turn is int)live.reportRendered(turn,'preview',()=>mounted&&voicePreview==message&&draft==null);
  }
  else if(type=='draft_preview_cleared'||type=='interrupted'||type=='voice_closed'){
   if(voicePreview!=null&&(type!='draft_preview_cleared'||voicePreview!['turn_index']==message['turn_index'])){
    setState(()=>voicePreview=null);
   }
  }
  else if(type=='draft'){
   if(voicePreview!=null)setState(()=>voicePreview=null);
   final d=message['data'] as Json;
   final turn=message['turn_index'];
   unawaited(acceptDraft(d).then((_){
    if(mounted&&draft==d&&turn is int)live.reportRendered(turn,'draft',()=>mounted&&draft==d);
   }));
  }
  else if(type=='input_transcription'||type=='output_transcription'){
   final role=type=='input_transcription'?'You':'Hisaab';
   setState((){if(conversation.isNotEmpty&&conversation.last['role']==role){conversation.last['text']='${conversation.last['text']}${message['text']}';}else{conversation.add({'role':role,'text':message['text']});}if(conversation.length>80)conversation.removeAt(0);});
  }else if(type=='workflow_progress'){setState(()=>voiceStatus=stepLabel(message['data'] as Map));}
  else if(type=='workflow'){rememberWorkflow(message['data']);}
 }
 String stepLabel(Map s)=>(s['tool']??s['agent']??'Checking request').toString().replaceAll('_',' ');
 Future<void> acceptDraft(Json d) async{
  if(!mounted||session==null)return;
  final g=generation;
  if(busy&&draft!=null){try{await api.call('${draftPath(d)}/cancel',{'confirmation_token':d['confirmation_token']});}catch(_){}return;}
  if(draft!=null&&draft!['draft_id']!=d['draft_id']){
   try{await api.call('${draftPath(draft!)}/cancel',{'confirmation_token':draft!['confirmation_token']});}
   catch(_){try{await api.call('${draftPath(d)}/cancel',{'confirmation_token':d['confirmation_token']});}catch(_){}if(mounted)setState(()=>error='Previous draft could not be discarded. Review it first.');return;}
  }
  if(mounted&&g==generation)setState(()=>draft=d);
 }
 Future<void> approve() async{
  final d=draft;if(d==null||d['preview']['can_confirm']!=true)return;
  await run(()async{
   final g=generation;
   final result=await api.call('${draftPath(d)}/commit',{'approved':true,'confirmation_token':d['confirmation_token']}) as Json;
   if(!mounted||g!=generation)return;
   setState((){draft=null;});
   await showModalBottomSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,builder:(ctx)=>SafeArea(child:SingleChildScrollView(padding:const EdgeInsets.fromLTRB(24,0,24,24),child:Column(mainAxisSize:MainAxisSize.min,children:[
     const CircleAvatar(radius:30,backgroundColor:accent,child:Icon(Icons.check,color:forest,size:32)),
     const SizedBox(height:14),LText('Transaction recorded',style:Theme.of(ctx).textTheme.titleLarge),
     const SizedBox(height:12),Text(d['kind']=='movement'?(d['preview']['kind']=='repayment'?money(d['preview']['amount']):'${d['preview']['amount']} ${d['preview']['unit']}'):money(result['sale']['total']),style:Theme.of(ctx).textTheme.headlineLarge),
     const SizedBox(height:16),if(result['sale'] is Map)...rows(result['sale']['items']).map((i)=>LedgerRow(title:'${i['name']}',detail:'${i['quantity']} ${i['unit']}',value:money(i['amount']))),
     if(result['sale'] is Map)LedgerRow(title:tr('Cash'),detail:tr('Received'),value:money(result['sale']['cash'])),
     if(result['sale'] is Map)LedgerRow(title:tr('Credit'),detail:tr('Added to ledger'),value:money(result['sale']['credit'])),
     const SizedBox(height:12),Text('${tr('Reference')}: ${result['transaction_id']??result['id']}',style:const TextStyle(color:muted,fontSize:12),textAlign:TextAlign.center),
     TextButton.icon(onPressed:()async{await Clipboard.setData(ClipboardData(text:'${result['transaction_id']??result['id']}'));},icon:const Icon(Icons.copy),label:const LText('Copy reference')),
     SizedBox(width:double.infinity,child:FilledButton(onPressed:()=>Navigator.pop(ctx),child:const LText('Done')))
   ]))));
   if(!mounted||g!=generation)return;
   try{await refreshLedger();}
   catch(e){
    if(e is ApiException&&e.status==401)rethrow;
    if(mounted&&g==generation){
     ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:LText('Transaction recorded. Refresh to see updated totals.')));
    }
   }
  });
 }
 Future<void> discard() async{final d=draft;if(d==null)return;await run(()async{await api.call('${draftPath(d)}/cancel',{'confirmation_token':d['confirmation_token']});if(mounted)setState(()=>draft=null);});}
 Future<void> send() async{
  final text=instruction.text.trim();if(text.isEmpty||live.recording||live.processing||live.connecting||draft!=null)return;
  await run(()async{
   setState((){conversation.add({'role':'You','text':text});reply='Checking your records…';instruction.clear();});
   final g=generation;
   final result=await api.call('agent/command',{'text':text}) as Json;
   if(!mounted||g!=generation)return;
   setState((){reply='';conversation.add({'role':'Hisaab','text':result['reply']});if(result['observations'] is List&&(result['observations'] as List).isNotEmpty){conversation.add({'role':'Supporting records','text':const JsonEncoder.withIndent('  ').convert(result['observations'])});}});
   rememberWorkflow(result['workflow']);
   if(result['draft'] is Map)await acceptDraft(result['draft'] as Json);
  });
 }
 Future<void> pickInvoice(ImageSource source) async{
  if(draft!=null)return;
  await run(()async{
   final x=await ImagePicker().pickImage(source:source,imageQuality:85,maxWidth:1800,maxHeight:1800);
   if(x==null)return;final length=await x.length();if(length>2*1024*1024)throw const ApiException('Choose an image smaller than 2 MiB.');
   final raw=await x.readAsBytes();String mime='';
   if(raw.length>=3&&raw[0]==255&&raw[1]==216&&raw[2]==255){mime='image/jpeg';}
   else if(raw.length>=8&&raw[0]==137&&raw[1]==80&&raw[2]==78&&raw[3]==71){mime='image/png';}
   else if(raw.length>=12&&ascii.decode(raw.sublist(0,4),allowInvalid:true)=='RIFF'&&ascii.decode(raw.sublist(8,12),allowInvalid:true)=='WEBP'){mime='image/webp';}
   if(mime.isEmpty)throw const ApiException('Use JPEG, PNG or WebP.');
   if(!mounted)return;
   final yes=await showDialog<bool>(context:context,builder:(ctx)=>AlertDialog(title:const LText('Review invoice?'),content:const LText('Send this image to Gemini for extraction. Only share documents you are authorized to use. No business record will change.'),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const LText('Cancel')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const LText('Review'))]));
   if(yes!=true)return;
   final result=await api.call('agent/document',{'mime':mime,'data':base64Encode(raw)}) as Json;
   if(!mounted)return;final invoice=result['invoice'] as Map;
   await showModalBottomSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,builder:(ctx)=>SafeArea(child:SingleChildScrollView(padding:const EdgeInsets.all(22),child:Column(crossAxisAlignment:CrossAxisAlignment.start,mainAxisSize:MainAxisSize.min,children:[
    LText('Invoice review',style:Theme.of(ctx).textTheme.headlineSmall),const LText('Check extraction against the original. No stock changes.'),
    Text([invoice['supplier'],invoice['invoice_number'],invoice['date'],invoice['total']].where((v)=>v!=null).join(' · ')),
    ...rows(invoice['lines']).map((i)=>LedgerRow(title:'${i['name']}',detail:'${i['quantity']??''} ${i['unit']??''}',value:'${i['amount']??'—'}')),
    ...rows((result['catalogue_review'] as Map?)?['lines']).map((i)=>Text('${i['name']}: ${(i['catalogue'] as Map)['ambiguous']==true?'Needs manual matching':'Catalogue match found'}')),
    ...((invoice['uncertainties'] as List?)??[]).map((v)=>Text('Check: $v')),const SizedBox(height:12),FilledButton(onPressed:()=>Navigator.pop(ctx),child:const LText('Done'))
   ]))));
   rememberWorkflow(result['workflow']);
  });
 }
 Future<void> invoiceMenu() async{final source=await showModalBottomSheet<ImageSource>(context:context,showDragHandle:true,builder:(ctx)=>SafeArea(child:Column(mainAxisSize:MainAxisSize.min,children:[ListTile(leading:const Icon(Icons.camera_alt_outlined),title:const LText('Take photo'),onTap:()=>Navigator.pop(ctx,ImageSource.camera)),ListTile(leading:const Icon(Icons.photo_library_outlined),title:const LText('Choose image'),onTap:()=>Navigator.pop(ctx,ImageSource.gallery))])));if(source!=null)await pickInvoice(source);}
 Future<void> form(String kind,{Json? selected}) async{
  if(kind!='sale'&&session?['role']=='operator'){if(mounted)ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:Text('Owner access required.')));return;}
  if(busy||draft!=null||live.recording||live.processing||live.connecting)return;
  final result=await showModalBottomSheet<Json>(context:context,isScrollControlled:true,showDragHandle:true,builder:(ctx)=>EntryForm(kind:kind,products:products,customers:customers,selected:selected));
  if(result==null)return;
  await run(()async{
   if(kind=='product'||kind=='customer'){await api.call(kind=='product'?'products':'customers',result);await refreshLedger();}
   else{final d=await api.call(kind=='sale'?'drafts':'actions',result) as Json;await acceptDraft(d);}
  });
 }
 Widget title(String eyebrow,String title,String sub)=>Column(crossAxisAlignment:CrossAxisAlignment.start,children:[LText(eyebrow,style:const TextStyle(color:muted,fontSize:11,letterSpacing:1.6,fontWeight:FontWeight.w700)),const SizedBox(height:7),LText(title,style:Theme.of(context).textTheme.headlineLarge),const SizedBox(height:7),LText(sub,style:const TextStyle(color:muted)),const SizedBox(height:18)]);
 Widget metric(String label,String value)=>Expanded(child:Padding(padding:const EdgeInsets.all(12),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[LText(label,style:const TextStyle(fontSize:11,color:muted)),const SizedBox(height:5),FittedBox(fit:BoxFit.scaleDown,alignment:Alignment.centerLeft,child:Text(value,style:const TextStyle(fontSize:23,fontWeight:FontWeight.w700,letterSpacing:-1)))])));
 Widget voiceHero({bool full=false}){
  final disabled=busy||draft!=null||live.processing||live.connecting;
  Future<void> toggle()async{if(!full)go(2);if(live.recording){await live.finish();}else{await live.start();}if(mounted)setState((){});}
  final orb=SignatureOrb(active:live.recording,processing:live.processing||live.connecting,large:full,onTap:disabled?null:toggle);
  return Container(width:double.infinity,padding:const EdgeInsets.all(18),decoration:BoxDecoration(gradient:const LinearGradient(begin:Alignment.topLeft,end:Alignment.bottomRight,colors:[Color(0xff102f25),Color(0xff244c39)]),borderRadius:BorderRadius.circular(24)),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
   Row(children:[const Icon(Icons.auto_awesome,color:accent,size:16),const SizedBox(width:7),const Expanded(child:LText('HISAAB ASSISTANT',style:TextStyle(color:accent,fontSize:10,letterSpacing:1.3,fontWeight:FontWeight.w700))),Container(padding:const EdgeInsets.symmetric(horizontal:8,vertical:4),decoration:BoxDecoration(border:Border.all(color:Colors.white24),borderRadius:BorderRadius.circular(20)),child:ConstrainedBox(constraints:const BoxConstraints(maxWidth:100),child:Text(languageNames[appLanguage.value]!,overflow:TextOverflow.ellipsis,style:const TextStyle(color:Colors.white70,fontSize:10))))]),
   if(full)...[
    const SizedBox(height:4),Center(child:orb),
    Center(child:LText(voiceStatus,textAlign:TextAlign.center,style:const TextStyle(color:Colors.white,fontSize:23,fontWeight:FontWeight.w600,letterSpacing:-.6))),
    const SizedBox(height:5),Center(child:LText(live.recording?'Tap the orb to finish':live.processing?'Working on your request':'Tap the microphone to speak',style:const TextStyle(color:Colors.white70,fontSize:12))),
    const SizedBox(height:12),Wrap(alignment:WrapAlignment.center,spacing:4,children:[TextButton.icon(onPressed:()=>unawaited(live.close(message:live.processing&&draft==null?'Request cancelled. Start again when ready.':'Voice session closed')),style:TextButton.styleFrom(foregroundColor:Colors.white),icon:const Icon(Icons.close,size:17),label:LText(live.processing&&draft==null?'Cancel request':'End session')),TextButton.icon(onPressed:()=>unawaited(live.stopAudio()),style:TextButton.styleFrom(foregroundColor:Colors.white),icon:const Icon(Icons.volume_off_outlined,size:17),label:const LText('Stop audio'))])
   ]else...[
    const SizedBox(height:9),Row(children:[Expanded(child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[const LText('Just ask Hisaab.',style:TextStyle(color:Colors.white,fontSize:26,height:1.06,fontWeight:FontWeight.w600,letterSpacing:-1)),const SizedBox(height:7),const LText('Sales, stock, credit.\nIn your own words.',style:TextStyle(color:Colors.white70,fontSize:12)),TextButton.icon(onPressed:()=>go(2),style:TextButton.styleFrom(foregroundColor:accent,padding:EdgeInsets.zero,minimumSize:const Size(44,40)),icon:const Icon(Icons.keyboard_outlined,size:17),label:const LText('Type instead'))])),orb])
   ]
  ]));
 }
 Widget quick(IconData icon,String label,VoidCallback action)=>Expanded(child:InkWell(onTap:busy?null:action,borderRadius:BorderRadius.circular(14),child:Padding(padding:const EdgeInsets.symmetric(vertical:10),child:Column(children:[Container(width:48,height:48,decoration:BoxDecoration(color:soft,borderRadius:BorderRadius.circular(15)),child:Icon(icon,color:forest)),const SizedBox(height:6),LText(label,textAlign:TextAlign.center,style:const TextStyle(fontSize:11,fontWeight:FontWeight.w600))]))));
 Widget home()=>Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
  title('YOUR SHOP','Your shop,\nin your hands.','Your business, one conversation at a time.'),voiceHero(),
  const SizedBox(height:10),SingleChildScrollView(scrollDirection:Axis.horizontal,child:Row(children:['What is running low?','Who owes me?','Summarize my sales'].map((s)=>Padding(padding:const EdgeInsets.only(right:7),child:ActionChip(label:LText(s),onPressed:(){go(2);instruction.text=tr(s);}))).toList())),
  Row(children:[quick(Icons.receipt_long_outlined,'New sale',()=>form('sale')),quick(Icons.document_scanner_outlined,'Scan bill',invoiceMenu),quick(Icons.account_balance_wallet_outlined,'Collect credit',()=>form('repayment')),quick(Icons.inventory_2_outlined,'Receive stock',()=>form('restock'))]),
  if(products.isEmpty)ListTile(contentPadding:EdgeInsets.zero,leading:const Icon(Icons.add_box_outlined),title:const LText('Add your first product'),subtitle:const LText('Set up your catalogue.'),trailing:const Icon(Icons.chevron_right),onTap:()=>form('product')),
  const Section('At a glance',trailing:LText('All-time',style:TextStyle(color:muted,fontSize:11))),
  Container(width:double.infinity,padding:const EdgeInsets.fromLTRB(17,16,17,10),decoration:BoxDecoration(color:soft,borderRadius:BorderRadius.circular(19),border:Border.all(color:line)),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
   const LText('TOTAL SALES',style:TextStyle(fontSize:10,letterSpacing:1.2,color:muted,fontWeight:FontWeight.w700)),
   const SizedBox(height:5),Text(summary==null?'—':money(summary!['total_sales']),style:const TextStyle(fontSize:34,fontWeight:FontWeight.w700,letterSpacing:-1.8)),
   const SizedBox(height:8),const Divider(height:1,color:line),Row(children:[metric('Cash collected',summary==null?'—':money((summary!['cash_sales'] as num)+(summary!['repayments'] as num))),metric('Outstanding',summary==null?'—':money(summary!['outstanding']))])
  ])),
  if(rows(summary?['low_stock']).isNotEmpty)ListTile(contentPadding:EdgeInsets.zero,leading:const CircleAvatar(backgroundColor:Color(0xfff4e8d2),foregroundColor:Color(0xff875b24),child:Icon(Icons.inventory_2_outlined)),title:Text('${rows(summary?['low_stock']).length} · ${tr('Low stock')}'),trailing:const Icon(Icons.chevron_right),onTap:(){go(1);setState((){lowOnly=true;stockPage=0;});}),
  const Section('Needs attention'),...rows(alerts['low_stock']?['products']).take(5).map((p)=>LedgerRow(title:'${p['name']}',detail:tr('Low stock'),value:'${p['stock']} ${p['unit']}',icon:Icons.inventory_2_outlined,onTap:()=>form('restock',selected:p))),
  if(rows(alerts['low_stock']?['products']).isEmpty&&rows(alerts['near_credit_limit']).isEmpty)const LText('No stock or credit risk signals.',style:TextStyle(color:muted)),
  ...rows(alerts['near_credit_limit']).take(5).map((c)=>LedgerRow(title:'${c['name']}',detail:tr('Near credit limit'),value:money(c['balance']),icon:Icons.account_balance_wallet_outlined)),
  const SizedBox(height:15),OutlinedButton.icon(onPressed:()=>go(4),icon:const Icon(Icons.auto_awesome),label:const LText('Business briefing'))
 ]);
 Widget search(String hint)=>TextField(controller:query,decoration:InputDecoration(prefixIcon:const Icon(Icons.search),hintText:tr(hint)),onChanged:(_)=>setState((){stockPage=creditPage=0;}));
 List<Json> get filteredStock=>products.where((p)=>p['name'].toString().toLowerCase().contains(query.text.toLowerCase())&&(!lowOnly||(p['stock'] as num)<=(p['threshold'] as num))).toList();
 List<Json> get filteredCredit=>customers.where((c)=>c['name'].toString().toLowerCase().contains(query.text.toLowerCase())&&(!dueOnly||(c['balance'] as num)>0)).toList();
 Widget pageControls(int index,int count,ValueChanged<int> goPage)=>Row(children:[if(index>0)TextButton(onPressed:()=>goPage(index-1),child:LText('Previous')),const Spacer(),Semantics(liveRegion:true,child:Text('${index*100+1}–${(index+1)*100<count?(index+1)*100:count} / $count')),const Spacer(),if((index+1)*100<count)TextButton(onPressed:()=>goPage(index+1),child:LText('Show more'))]);
 Widget stock()=>Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
  title('INVENTORY','Stockroom.','Know what is on your shelves.'),
  Container(decoration:BoxDecoration(color:soft,borderRadius:BorderRadius.circular(17)),child:Row(children:[metric('Products','${products.length}'),metric('Low stock','${products.where((p)=>(p['stock'] as num)<=(p['threshold'] as num)).length}')])),const SizedBox(height:14),
  Wrap(spacing:9,runSpacing:6,children:[FilledButton.icon(onPressed:busy?null:()=>form('product'),icon:const Icon(Icons.add),label:const LText('Product')),OutlinedButton(onPressed:()=>form('restock'),child:const LText('Receive stock'))]),const SizedBox(height:14),search('Find a product'),
  Wrap(spacing:8,children:[ChoiceChip(label:const LText('All products'),selected:!lowOnly,onSelected:(_)=>setState((){lowOnly=false;stockPage=0;})),ChoiceChip(label:const LText('Low stock'),selected:lowOnly,onSelected:(_)=>setState((){lowOnly=true;stockPage=0;}))]),
  ...filteredStock.skip(stockPage*100).take(100).map((p)=>LedgerRow(title:'${p['name']}',detail:'${money(p['price'])} / ${p['unit']=='g'?'kg':p['unit']=='ml'?'L':'unit'}',value:'${p['stock']} ${p['unit']}',icon:Icons.inventory_2_outlined,onTap:()=>form('restock',selected:p))),
  if(filteredStock.length>100)pageControls(stockPage,filteredStock.length,(value)=>setState(()=>stockPage=value)),
  if(products.isEmpty)const Padding(padding:EdgeInsets.all(18),child:LText('No products yet. Add your catalogue.'))
 ]);
 Widget credit()=>Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
  title('CUSTOMER LEDGER','Credit book.','Track what customers owe you.'),
  Container(width:double.infinity,padding:const EdgeInsets.all(20),decoration:BoxDecoration(color:forest,borderRadius:BorderRadius.circular(22)),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[const LText('OUTSTANDING CREDIT',style:TextStyle(color:Colors.white70,fontSize:11,letterSpacing:1)),const SizedBox(height:8),Text(summary==null?'—':money(summary!['outstanding']),style:const TextStyle(color:Colors.white,fontSize:35,fontWeight:FontWeight.w700,letterSpacing:-1.5)),const SizedBox(height:8),Text('${customers.length} ${tr('Customers')} · ${money(summary?['repayments'])} ${tr('Repayment')}',style:const TextStyle(color:Colors.white70)),const SizedBox(height:12),FilledButton(onPressed:()=>form('repayment'),style:FilledButton.styleFrom(backgroundColor:accent,foregroundColor:forest),child:const LText('Record repayment'))])),
  Section('Customers',trailing:TextButton.icon(onPressed:()=>form('customer'),icon:const Icon(Icons.add),label:const LText('Add'))),search('Find a customer'),
  Wrap(spacing:8,children:[ChoiceChip(label:const LText('All customers'),selected:!dueOnly,onSelected:(_)=>setState((){dueOnly=false;creditPage=0;})),ChoiceChip(label:const LText('Outstanding'),selected:dueOnly,onSelected:(_)=>setState((){dueOnly=true;creditPage=0;}))]),
  ...filteredCredit.skip(creditPage*100).take(100).map((c)=>LedgerRow(title:'${c['name']}',detail:'${tr('Limit')} ${money(c['credit_limit'])} · ${tr((c['balance'] as num)>0?'Outstanding':'Settled')}',value:money(c['balance']),icon:Icons.person_outline,onTap:()=>form('repayment',selected:c))),
  if(filteredCredit.length>100)pageControls(creditPage,filteredCredit.length,(value)=>setState(()=>creditPage=value)),
  if(customers.isEmpty)const LText('No customers yet.')
 ]);
 Widget voice()=>Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
  title('YOUR ASSISTANT','Speak freely.','Speak naturally in your language.'),voiceHero(full:true),
  if(capabilities['speech']==true)Padding(padding:const EdgeInsets.only(top:8),child:OutlinedButton.icon(onPressed:busy||draft!=null||live.connecting||live.processing||(live.recording&&!live.fallbackRecording)?null:()async{if(live.fallbackRecording){await live.finish();}else{final ok=await showDialog<bool>(context:context,builder:(ctx)=>AlertDialog(title:const Text('Review a voice recording'),content:const Text('Send a short recording to Google Speech-to-Text for transcription. Review the text before sending any business instruction.'),actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Cancel')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:const Text('Record'))]));if(ok!=true||!mounted)return;await live.startFallback();}if(mounted)setState((){});},icon:Icon(live.fallbackRecording?Icons.stop:Icons.record_voice_over_outlined),label:Text(live.fallbackRecording?'Finish transcript recording':'Record & review transcript'))),
  if(!cloud)const Padding(padding:EdgeInsets.only(top:10),child:LText('Cloud AI is not configured. Manual records remain available.',style:TextStyle(color:muted))),
  const Section('Or type your request'),Row(children:[Expanded(child:TextField(controller:instruction,maxLength:4000,decoration:InputDecoration(hintText:tr('Ask about stock, sales or credit'),counterText:''),onSubmitted:(_)=>send())),const SizedBox(width:8),IconButton.filled(onPressed:busy||draft!=null?null:send,icon:const Icon(Icons.arrow_forward))]),
  Wrap(spacing:6,children:['What is running low?','Who owes me?','Summarize my sales'].map((s)=>ActionChip(label:LText(s),onPressed:()=>instruction.text=tr(s))).toList()),
  const Section('Conversation'),if(conversation.isEmpty)const LText('Ready when you are.',style:TextStyle(color:muted)),
  ...conversation.reversed.take(24).toList().reversed.map((m)=>Align(alignment:m['role']=='You'?Alignment.centerRight:Alignment.centerLeft,child:Container(margin:const EdgeInsets.only(bottom:8),padding:const EdgeInsets.all(12),decoration:BoxDecoration(color:m['role']=='You'?forest:soft,borderRadius:BorderRadius.circular(14)),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[LText('${m['role']}',style:TextStyle(fontSize:10,fontWeight:FontWeight.w700,color:m['role']=='You'?accent:muted)),Text('${m['text']}',style:TextStyle(color:m['role']=='You'?Colors.white:ink))])))),
  if(capabilities['tts']==true&&conversation.any((m)=>m['role']=='Hisaab'))Wrap(spacing:8,crossAxisAlignment:WrapCrossAlignment.center,children:[DropdownButton<String>(value:speechLanguage,items:const [DropdownMenuItem(value:'en-IN',child:Text('English')),DropdownMenuItem(value:'te-IN',child:Text('తెలుగు')),DropdownMenuItem(value:'hi-IN',child:Text('हिन्दी'))],onChanged:(v)=>setState(()=>speechLanguage=v!)),OutlinedButton.icon(onPressed:busy||live.recording||live.processing?null:()async{final text=conversation.lastWhere((m)=>m['role']=='Hisaab')['text'].toString();if(text.length>1000){setState(()=>error='Spoken replies are limited to 1000 characters.');return;}await live.speakReply(text,speechLanguage);if(mounted)setState((){});},icon:const Icon(Icons.volume_up_outlined),label:const Text('Read latest reply'))]),
  if(reply.isNotEmpty)Text(reply),Wrap(spacing:4,children:[TextButton(onPressed:()=>form('sale'),child:const LText('Manual sale')),TextButton(onPressed:invoiceMenu,child:const LText('Scan invoice'))])
 ]);
 Future<void> showDiagnostics()async{
  await run(()async{
   final d=await api.call('diagnostics') as Json;if(!mounted||session==null)return;
   final wf=d['workflows'] as Map;final latency=d['latency'] as Map;final tools=d['tools'] as Map;
   String ms(dynamic value)=>value is num?'${value.round()} ms':'—';
   await showModalBottomSheet<void>(context:context,isScrollControlled:true,showDragHandle:true,builder:(ctx)=>SafeArea(child:SingleChildScrollView(padding:const EdgeInsets.fromLTRB(20,0,20,24),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
    const Text('Engineering diagnostics',style:TextStyle(fontSize:24,fontWeight:FontWeight.w700)),const SizedBox(height:8),const Text('Recent measured shop samples. Not a service uptime guarantee.'),const SizedBox(height:16),
    Row(children:[metric('Workflow completion',wf['completion_rate']==null?'—':'${((wf['completion_rate'] as num)*100).toStringAsFixed(1)}%'),metric('Workflows','${wf['samples']}')]),
    for(final entry in {'typed_and_agent':'ADK','voice_first_audio':'Voice first audio','voice_first_tool':'Voice first tool','voice_context_load':'Voice context load','voice_tool_work':'Voice tool work','voice_preview':'Voice preview','voice_draft_wait':'Voice draft to turn completion','voice_draft_send':'Voice draft release','voice_draft':'Voice draft','speech_fallback':'Speech fallback'}.entries) if(latency[entry.key] is Map) ListTile(contentPadding:EdgeInsets.zero,title:Text('${entry.value} P95'),subtitle:Text('${latency[entry.key]['samples']} samples'),trailing:Text(ms(latency[entry.key]['p95_ms']))),
    ListTile(contentPadding:EdgeInsets.zero,title:const Text('Tool errors'),trailing:Text('${tools['errors']} / ${tools['samples']}')),
    const Text('Actual cost per transaction is unavailable until billing is reconciled.')
   ]))));
  });
 }
 Widget activity()=>Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
  title('YOUR SHOP HISTORY','Activity.','Review what changed and why.'),
  Container(width:double.infinity,padding:const EdgeInsets.all(18),decoration:BoxDecoration(color:soft,borderRadius:BorderRadius.circular(20)),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[const Row(children:[BrandMark(),SizedBox(width:10),Expanded(child:LText('Business briefing',style:TextStyle(fontWeight:FontWeight.w700,fontSize:18)))]),const SizedBox(height:10),const LText('Review stock, sales and customer credit using your shop records.',style:TextStyle(color:muted)),const SizedBox(height:12),FilledButton.icon(onPressed:busy?null:()=>run(()async{final r=await api.call('agent/briefing',{}) as Json;if(mounted)setState(()=>briefing=r['reply']?.toString()??'');rememberWorkflow(r['workflow']);}),icon:const Icon(Icons.auto_awesome),label:const LText('Generate briefing'))])),
  if(briefing.isNotEmpty)Padding(padding:const EdgeInsets.all(12),child:Text(briefing)),const Section('Transactions'),
  ...rows(state['sales']).take(50).map((x){final s=x['sale'] as Map;return LedgerRow(title:'${s['customer']}',detail:'Sale · ${rows(s['items']).map((i)=>i['name']).join(', ')}',value:money(s['total']));}),
  ...rows(state['movements']).take(50).map((x)=>LedgerRow(title:tr(x['kind']=='repayment'?'Repayment':'Stock receipt'),detail:'${[...products,...customers].where((a)=>a['id']==x['entity_id']).map((a)=>a['name']).firstOrNull??'Record'}',value:x['kind']=='repayment'?money(x['amount']):'+${x['amount']}')),
  if(rows(state['sales']).isEmpty&&rows(state['movements']).isEmpty)const LText('No recorded transactions.'),
  const Section('Assistant activity'),...workflows.take(15).map((w)=>ExpansionTile(tilePadding:EdgeInsets.zero,title:Text('${w['channel']} · ${w['status']}'),subtitle:Text('${rows(w['steps']).length} recorded tool steps'),children:rows(w['steps']).map((s)=>ListTile(dense:true,title:Text(stepLabel(s)),trailing:Text('${s['status']} · ${s['elapsed_ms']} ms'))).toList())),
  if(workflows.isEmpty)const LText('No assistant workflows recorded.'),
 ]);
 Widget draftPanel(Json p,{bool movement=false,bool provisional=false}){return Container(margin:const EdgeInsets.only(bottom:18),padding:const EdgeInsets.all(15),decoration:BoxDecoration(color:soft,border:Border.all(color:line),borderRadius:BorderRadius.circular(18)),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
  Semantics(liveRegion:provisional,child:LText(provisional?'Working on your request':'REVIEW REQUIRED',style:const TextStyle(color:forest,fontSize:11,fontWeight:FontWeight.w700,letterSpacing:1.2))),const SizedBox(height:7),
  Text(movement?'${p['kind']=='repayment'?tr('Repayment'):tr('Stock receipt')} · ${p['name']}':'${tr('Sale')} · ${p['customer']}',style:Theme.of(context).textTheme.titleLarge),
  Text(movement?(p['kind']=='repayment'?money(p['amount']):'${p['amount']} ${p['unit']}'):money(p['total']),style:Theme.of(context).textTheme.headlineLarge),
  if(movement)Text('${tr('Before')}: ${p['kind']=='repayment'?money(p['prior_value']):'${p['prior_value']} ${p['unit']}'} · ${tr('After')}: ${p['kind']=='repayment'?money(p['new_value']):'${p['new_value']} ${p['unit']}'}'),
  if(!movement)...rows(p['items']).map((i)=>LedgerRow(title:'${i['name']}',detail:'${i['quantity']} ${i['unit']}',value:money(i['amount']))),
  if(!movement)Text('${tr('Cash')} ${money(p['cash'])} · ${tr('Credit')} ${money(p['credit'])}\n${tr('Outstanding')}: ${money(p['new_balance'])} · ${tr('Limit')}: ${money(p['credit_limit'])}'),
  ...((p['issues'] as List?)??[]).map((i)=>Text('$i',style:const TextStyle(color:Colors.red))),
  if(!provisional)...[const SizedBox(height:10),Row(children:[Expanded(child:FilledButton(onPressed:busy||p['can_confirm']!=true?null:approve,child:const LText('Confirm & record',textAlign:TextAlign.center))),const SizedBox(width:8),TextButton(onPressed:busy?null:discard,child:const LText('Discard'))])]
 ]));}
 Widget loginScreen()=>Scaffold(body:SafeArea(child:Center(child:SingleChildScrollView(padding:const EdgeInsets.all(25),child:ConstrainedBox(constraints:const BoxConstraints(maxWidth:430),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
  const CircleAvatar(radius:26,backgroundColor:forest,child:Icon(Icons.auto_awesome,color:accent)),const SizedBox(height:24),LText('Welcome back.',style:Theme.of(context).textTheme.headlineLarge),const LText('Sign in to your shop.'),TextButton.icon(onPressed:()=>openLanguagePicker(context),icon:const Icon(Icons.language),label:Text(languageNames[appLanguage.value]!)),const SizedBox(height:24),
  if(!api.configured)const LText('Backend not configured. Build with HISAAB_API_URL set to your authorized HTTPS service.',style:TextStyle(color:Colors.red)),
  const SizedBox(height:12),TextField(controller:email,keyboardType:TextInputType.emailAddress,autofillHints:const [AutofillHints.email],decoration:InputDecoration(labelText:tr('Email'))),const SizedBox(height:12),TextField(controller:password,obscureText:true,autofillHints:const [AutofillHints.password],decoration:InputDecoration(labelText:tr('Password'))),const SizedBox(height:12),
  if(error.isNotEmpty)LText(error,style:const TextStyle(color:Colors.red)),
  SizedBox(width:double.infinity,child:FilledButton(onPressed:busy||!api.configured?null:()=>run(()async{session=await api.login(email.text.trim(),password.text);password.clear();await refresh();await renewNotifications();}),child:LText(busy?'Signing in…':'Sign in')))
 ]))))));
 @override Widget build(BuildContext context){
  if(initial)return const Scaffold(body:Center(child:CircularProgressIndicator()));
  if(session==null)return loginScreen();
  return Scaffold(appBar:AppBar(title:const Row(children:[BrandMark(),SizedBox(width:8),LText('hisaab.',style:TextStyle(fontSize:28,fontWeight:FontWeight.w800,letterSpacing:-1.7))]),actions:[IconButton(tooltip:tr('Refresh'),onPressed:busy?null:()=>run(refresh),icon:const Icon(Icons.refresh)),PopupMenuButton<String>(onSelected:(v){if(v=='notify_on'&&!busy){unawaited(setNotifications(true));}else if(v=='notify_off'&&!busy){unawaited(setNotifications(false));}else if(v=='diagnostics'&&!busy){unawaited(showDiagnostics());}else if(v=='language'){unawaited(openLanguagePicker(context));}else if(v=='logout'&&!busy){unawaited(signOut());}else if(v=='memory'){unawaited(run(()async{await api.call('agent/context/clear',{});}));}},itemBuilder:(_)=>[if(capabilities['notifications']==true&&notifications.configured&&session?['role']=='owner')PopupMenuItem(value:'notify_on',child:Text(notificationsOn?'Refresh briefing notifications':'Enable briefing notifications')),if(notifications.configured)const PopupMenuItem(value:'notify_off',child:Text('Disable briefing notifications')),if(session?['role']=='owner')const PopupMenuItem(value:'diagnostics',child:Text('Engineering diagnostics')),const PopupMenuItem(value:'language',child:LText('Language')),const PopupMenuItem(value:'memory',child:LText('Clear remembered context')),const PopupMenuItem(value:'logout',child:LText('Sign out'))])]),
   body:SafeArea(child:RefreshIndicator(onRefresh:()=>run(refresh),child:ListView(key:PageStorageKey(page),padding:const EdgeInsets.fromLTRB(20,10,20,24),children:[if(machineTranslated)const Padding(padding:EdgeInsets.only(bottom:8),child:Text('Google machine translation · Check amounts and English approval labels.',style:TextStyle(fontSize:11,color:muted))),if(busy)const LinearProgressIndicator(minHeight:2),
    if(draft!=null)draftPanel(draft!['preview'] as Json,movement:draft!['kind']=='movement')
    else if(voicePreview!=null)draftPanel(voicePreview!['data'] as Json,provisional:true),
    if(error.isNotEmpty)Padding(padding:const EdgeInsets.only(bottom:8),child:LText(error,style:const TextStyle(color:Colors.red))),[home,stock,voice,credit,activity][page](),]))),
   bottomNavigationBar:SignatureNav(index:page,onSelect:go));
 }
}

/// The editor only constructs API requests. The gateway validates every record and draft.
class EntryForm extends StatefulWidget{
 const EntryForm({super.key,required this.kind,required this.products,required this.customers,this.selected});final String kind;final List<Json> products,customers;final Json? selected;
 @override State<EntryForm> createState()=>_EntryFormState();
}
class _EntryFormState extends State<EntryForm>{
 final name=TextEditingController(),price=TextEditingController(),stock=TextEditingController(),threshold=TextEditingController(),amount=TextEditingController(),cash=TextEditingController();
 String? entity,customer;String unit='unit',error='';final List<String?> itemIds=[];final List<TextEditingController> quantities=[];
 @override void initState(){super.initState();entity=widget.selected?['id'] as String?;if(widget.kind=='sale')addItem();}
 void addItem(){itemIds.add(null);quantities.add(TextEditingController(text:'1'));}
 @override void dispose(){for(final c in [name,price,stock,threshold,amount,cash,...quantities]){c.dispose();}super.dispose();}
 Widget field(String label, TextEditingController controller, {bool numeric = false, String? unitLabel}) {
  return Padding(
   padding: const EdgeInsets.only(bottom: 12),
   child: TextField(
    controller: controller,
    keyboardType: numeric ? const TextInputType.numberWithOptions(decimal: true) : TextInputType.text,
    decoration: InputDecoration(
     labelText: tr(label),
     suffixIcon: unitLabel == null ? null : Padding(
      padding: const EdgeInsetsDirectional.only(start: 8, end: 12),
      child: Align(alignment: AlignmentDirectional.centerEnd, widthFactor: 1, child: Text(unitLabel)),
     ),
    ),
   ),
  );
 }
 String? productUnit(String? productId) {
  for (final product in widget.products) {
   if (product['id'] == productId) {
    return switch (product['unit']) {
     'g' => 'g',
     'ml' => 'ml',
     'unit' => tr('Piece'),
     _ => null,
    };
   }
  }
  return null;
 }
 Widget select(String label,List<Json> data,String? value,void Function(String?) change,{bool walkIn=false})=>Padding(padding:const EdgeInsets.only(bottom:12),child:DropdownButtonFormField<String>(initialValue:value,isExpanded:true,decoration:InputDecoration(labelText:tr(label)),items:[if(walkIn)const DropdownMenuItem(value:'',child:LText('Walk-in')), ...data.map((x)=>DropdownMenuItem(value:x['id'] as String,child:Text('${x['name']}',overflow:TextOverflow.ellipsis)))],onChanged:change));
 void submit(){
  try{Json body;switch(widget.kind){
   case 'product':body={'name':name.text.trim(),'unit':unit,'price':paise(price.text),'stock':quantity(stock.text),'threshold':quantity(threshold.text)};break;
   case 'customer':body={'name':name.text.trim(),'credit_limit':paise(amount.text)};break;
   case 'sale':final items=<Json>[];for(var i=0;i<itemIds.length;i++){final id=itemIds[i],q=quantity(quantities[i].text);if(id==null||q<1)throw const ApiException('Select a product and positive quantity.');items.add({'product_id':id,'quantity':q});}body={'customer_id':customer==null||customer==''?null:customer,'items':items,'cash_paise':cash.text.trim().isEmpty?null:paise(cash.text)};break;
   default:if(entity==null)throw const ApiException('Choose a record.');final n=widget.kind=='repayment'?paise(amount.text):quantity(amount.text);if(n<1)throw const ApiException('Enter a positive amount.');body={'kind':widget.kind,'entity_id':entity,'amount':n};
  }if(body['name']=='')throw const ApiException('Enter a name.');Navigator.pop(context,body);}
  catch(e){setState(()=>error=e.toString());}
 }
 @override Widget build(BuildContext context){final kind=widget.kind;final title={'sale':'New sale','product':'Add product','customer':'Add customer','restock':'Receive stock','repayment':'Record repayment'}[kind]!;
  return SafeArea(child:SingleChildScrollView(padding:EdgeInsets.fromLTRB(24,0,24,24+MediaQuery.viewInsetsOf(context).bottom),child:Column(crossAxisAlignment:CrossAxisAlignment.start,mainAxisSize:MainAxisSize.min,children:[
   LText(title,style:Theme.of(context).textTheme.headlineSmall),const SizedBox(height:16),
   if(kind=='product')...[field('Product name',name),DropdownButtonFormField<String>(initialValue:unit,decoration:InputDecoration(labelText:tr('Catalogue unit')),items:const [DropdownMenuItem(value:'unit',child:LText('Piece')),DropdownMenuItem(value:'g',child:LText('Gram')),DropdownMenuItem(value:'ml',child:LText('Millilitre'))],onChanged:(v)=>setState(()=>unit=v!)),const SizedBox(height:12),field(unit=='g'?'Price per kg (₹)':unit=='ml'?'Price per litre (₹)':'Price per piece (₹)',price,numeric:true),field('Opening stock in catalogue units',stock,numeric:true),field('Low-stock threshold',threshold,numeric:true)],
   if(kind=='customer')...[field('Customer name',name),field('Credit limit (₹)',amount,numeric:true)],
   if(kind=='sale')...[select('Customer (optional)',widget.customers,customer,(v)=>setState(()=>customer=v),walkIn:true),for(int i=0;i<itemIds.length;i++)...[select('${tr('Product')} ${i+1}',widget.products,itemIds[i],(v)=>setState(()=>itemIds[i]=v)),field('Quantity',quantities[i],numeric:true,unitLabel:productUnit(itemIds[i])),if(i>0)TextButton(onPressed:()=>setState((){itemIds.removeAt(i);quantities.removeAt(i).dispose();}),child:const LText('Remove item'))],TextButton.icon(onPressed:itemIds.length>=100?null:()=>setState(addItem),icon:const Icon(Icons.add),label:const LText('Add item')),field('Cash received (₹)',cash,numeric:true),const LText('Leave blank for full cash')],
   if(kind=='restock'||kind=='repayment')...[select(kind=='restock'?'Product':'Customer',kind=='restock'?widget.products:widget.customers,entity,(v)=>setState(()=>entity=v)),field(kind=='restock'?'Quantity':'Amount (₹)',amount,numeric:true,unitLabel:kind=='restock'?productUnit(entity):null)],
   if(error.isNotEmpty)LText(error,style:const TextStyle(color:Colors.red)),SizedBox(width:double.infinity,child:FilledButton(onPressed:submit,child:LText(kind=='product'||kind=='customer'?'Save':'Review')))
  ])));
 }
}
