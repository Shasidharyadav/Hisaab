import 'package:intl/intl.dart';
import 'api.dart';
String money(dynamic v)=>NumberFormat.currency(locale:'en_IN',symbol:'₹',decimalDigits:2).format(((v as num?)??0)/100);
List<Json> rows(dynamic value)=>value is List?value.whereType<Map>().map((v)=>Map<String,dynamic>.from(v)).toList():[];
String draftPath(Json d)=>'${d['kind']=='movement'?'actions':'drafts'}/${d['draft_id']}';
int paise(String text){
  final s=text.trim();if(!RegExp(r'^\d{1,10}(\.\d{1,2})?$').hasMatch(s))throw const ApiException('Enter a valid rupee amount.');
  final parts=s.split('.');return int.parse(parts[0])*100+(parts.length==2?int.parse(parts[1].padRight(2,'0')):0);
}
int quantity(String text){final n=int.tryParse(text.trim());if(n==null||n<0||n>1000000000000)throw const ApiException('Enter a valid whole quantity.');return n;}
