import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hisaab/core/api.dart';
import 'package:hisaab/features/workspace.dart';
import 'package:hisaab/main.dart';

/// Test-only fixtures. No records are added to the application or its database.
class PreviewApi extends Api {
  PreviewApi({this.legacyDashboard=false});
  final bool legacyDashboard;
  @override Future<bool> restore() async=>true;
  @override Future<dynamic> call(String path,[Json? body]) async {
    final products=<Json>[
      {'id':'p1','name':'QA rice','price':6000,'stock':3000,'unit':'g','threshold':1000},
      {'id':'p2','name':'QA milk','price':6400,'stock':500,'unit':'ml','threshold':1000}
    ];
    final customers=<Json>[{'id':'c1','name':'QA buyer','credit_limit':100000,'balance':20000}];
    switch(path){
      case 'session':return {'uid':'qa','shop_id':'qa','role':'owner'};
      case 'dashboard':
        if(legacyDashboard)throw const ApiException('Not found',404);
        return {'state':await call('state'),'summary':await call('summary')};
      case 'state':return {'products':products,'customers':customers,'sales':[
        {'sale':{'customer':'QA buyer','total':12000,'cash':10000,'credit':2000,'items':[{'name':'QA rice','quantity':2000,'unit':'g','amount':12000}]}}
      ],'movements':[],'events':[]};
      case 'summary':return {'total_sales':12000,'cash_sales':10000,'repayments':0,'outstanding':20000,'low_stock':[products[1]]};
      case 'agent/alerts':return {'low_stock':{'products':[products[1]],'count':1},'near_credit_limit':[]};
      case 'agent/workflows':return [];
      case 'agent/briefing':return null;
      case 'config':return {'cloud_configured':false};
      default:throw StateError('Unexpected preview request: $path');
    }
  }
}
void main(){
  testWidgets('render actual Flutter screens and verify mobile layout',(tester)async{
    tester.view.physicalSize=const Size(780,1688);
    tester.view.devicePixelRatio=2;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final output=Platform.environment['HISAAB_NATIVE_SCREENSHOTS'];
    {
      final sdk=Platform.environment['FLUTTER_ROOT'];
      if(sdk!=null){final icon=File('$sdk/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf');if(icon.existsSync()){final loader=FontLoader('MaterialIcons')..addFont(Future.value(ByteData.sublistView(icon.readAsBytesSync())));await tester.runAsync(loader.load);}}
      final font=File('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf');
      if(font.existsSync()){
        final loader=FontLoader('Roboto')..addFont(Future.value(ByteData.sublistView(font.readAsBytesSync())));
        await tester.runAsync(loader.load);
      }
      if(output!=null)Directory(output).createSync(recursive:true);
    }
    final key=GlobalKey();
    await tester.pumpWidget(RepaintBoundary(key:key,child:HisaabApp(api:PreviewApi())));
    await tester.pumpAndSettle();
    Future<void> capture(String name)async{
      expect(tester.takeException(),isNull);
      if(output==null)return;
      final render=key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
      await tester.runAsync(()async{
        final image=await render.toImage(pixelRatio:2);
        final bytes=(await image.toByteData(format:ui.ImageByteFormat.png))!;
        File('$output/$name.png').writeAsBytesSync(bytes.buffer.asUint8List(bytes.offsetInBytes,bytes.lengthInBytes));
        image.dispose();
      });
    }
    expect(find.text('Your shop,\nin your hands.'),findsOneWidget);
    await capture('home');
    for(final name in ['Stock','Speak','Credit','Activity']){
      await tester.tap(find.text(name).last);
      await tester.pumpAndSettle();
      await capture(name.toLowerCase());
    }
    await tester.tap(find.text('Home').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('New sale'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Review').last); // empty form must stay open
    await tester.pumpAndSettle();
    expect(find.text('Select a product and positive quantity.'),findsOneWidget);
    Navigator.of(tester.element(find.text('New sale').last)).pop();
    await tester.pumpAndSettle();
    await tester.tap(find.text('New sale'));
    await tester.pumpAndSettle();
    final productSelector = find.byType(DropdownButtonFormField<String>).last;
    await tester.tap(productSelector);
    await tester.pumpAndSettle();
    await tester.tap(find.text('QA rice').last);
    await tester.pumpAndSettle();
    expect(find.text('g'), findsOneWidget);
    await capture('sale');
    await tester.tap(productSelector);
    await tester.pumpAndSettle();
    await tester.tap(find.text('QA milk').last);
    await tester.pumpAndSettle();
    expect(find.text('ml'), findsOneWidget);
    expect(find.text('g'), findsNothing);
    Navigator.of(tester.element(find.text('New sale').last)).pop();
    await tester.pumpAndSettle();
    tester.view.physicalSize=const Size(640,1480);
    await tester.pumpAndSettle();
    for(final name in ['Stock','Speak','Credit','Activity','Home']){
      await tester.tap(find.text(name).last);
      await tester.pumpAndSettle();
      expect(tester.takeException(),isNull,reason:'320px layout on $name');
    }
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
    expect(tester.takeException(),isNull);
  });

  testWidgets('voice sale preview clears on interruption and only the final draft can be approved', (tester) async {
    await tester.pumpWidget(HisaabApp(api: PreviewApi(legacyDashboard:true)));
    await tester.pumpAndSettle();
    final dynamic workspace = tester.state(find.byType(Workspace));
    final preview = <String, dynamic>{
      'customer': 'QA buyer',
      'items': [{'name': 'Spoken sale item', 'quantity': 1, 'unit': 'unit', 'amount': 500}],
      'total': 500, 'cash': 500, 'credit': 0,
      'new_balance': 20000, 'credit_limit': 100000, 'issues': [], 'can_confirm': false,
    };
    workspace.onVoice({'type': 'draft_preview', 'turn_index': 1, 'data': preview});
    await tester.pumpAndSettle();
    expect(find.text('Spoken sale item'), findsOneWidget);
    expect(find.text('Confirm & record'), findsNothing);

    workspace.onVoice({'type': 'interrupted'});
    await tester.pumpAndSettle();
    expect(find.text('Spoken sale item'), findsNothing);

    workspace.onVoice({'type': 'draft_preview', 'turn_index': 2, 'data': preview});
    workspace.onVoice({'type': 'draft_preview_cleared', 'turn_index': 1});
    await tester.pumpAndSettle();
    expect(find.text('Spoken sale item'), findsOneWidget);
    expect(find.text('Confirm & record'), findsNothing);

    workspace.onVoice({'type': 'draft', 'turn_index': 2, 'data': {
      'draft_id': 'test-draft',
      'confirmation_token': 'test-token',
      'preview': {...preview, 'can_confirm': true},
    }});
    await tester.pumpAndSettle();
    expect(find.text('Working on your request'), findsNothing);
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Confirm & record')).onPressed, isNotNull);
  });
}
