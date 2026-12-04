import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hisaab/core/catalog.dart' show catalog,aliases;
import 'package:hisaab/core/i18n.dart';
void main(){
 test('all ten languages have equal coverage and valid aliases',(){
  expect(catalog.length,10);
  for(final entry in catalog.entries){
    expect(entry.value.keys.toSet(),catalog['en']!.keys.toSet());
    expect(entry.value.values.every((s)=>s.isNotEmpty),isTrue);
    for(final target in aliases.values)expect(entry.value.containsKey(target),isTrue,reason:target);
  }
 });
 testWidgets('translated labels update without changing unknown business names',(tester)async{
  addTearDown(()=>appLanguage.value='en');
  await tester.pumpWidget(const MaterialApp(home:Scaffold(body:Column(children:[LText('New sale'),LText('Confirm & record'),Text('QA rice')]))));
  for(final code in languageNames.keys){
    appLanguage.value=code;await tester.pump();
    expect(find.text(catalog[code]!['New sale']!),findsOneWidget);
    expect(find.text(catalog[code]!['Confirm & record']!),findsOneWidget);
    expect(find.text('QA rice'),findsOneWidget);
  }
 });
}
