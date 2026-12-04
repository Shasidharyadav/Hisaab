import 'package:flutter_test/flutter_test.dart';
import 'package:hisaab/core/api.dart';
import 'package:hisaab/core/models.dart';
void main(){
 test('integer paise and quantity validation',(){expect(paise('120.05'),12005);expect(paise('0.1'),10);expect(()=>paise('1.001'),throwsA(isA<ApiException>()));expect(()=>quantity('-1'),throwsA(isA<ApiException>()));});
 test('draft routes',(){expect(draftPath({'kind':'movement','draft_id':'x'}),'actions/x');expect(draftPath({'draft_id':'y'}),'drafts/y');});
 test('production origin validation',(){expect(Api(origin:'https://example.com').configured,true);expect(Api(origin:'http://example.com').configured,false);expect(Api(origin:'https://example.com/path').configured,false);expect(Api(origin:'https://user@example.com').configured,false);});
}
