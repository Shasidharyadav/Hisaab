"""Generate both clients' compile-time catalogues from checked-in ARB source."""
from pathlib import Path
import json
root=Path(__file__).resolve().parents[1]
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def dump(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
names=read(root/'localization/languages.json')
aliases=read(root/'localization/aliases.json')
arbs={l:read(root/f'mobile/lib/l10n/app_{l}.arb') for l in names}
keys=[k for k in arbs['en'] if not k.startswith('@')]
assert all(set(k for k in a if not k.startswith('@'))==set(keys) for a in arbs.values())
catalog={l:{arbs['en'][k]:a[k] for k in keys} for l,a in arbs.items()}
def ds(v):return dump(v).replace('$',r'\$')
web='// Generated from mobile/lib/l10n/*.arb. Do not hand-edit.\nexport const catalog='+dump(catalog)+';\nexport const aliases='+dump(aliases)+';\nexport const languages='+dump(names)+';\n'
dart='// Generated from ARB source files. Do not hand-edit.\nconst languageNames=<String,String>{'+','.join(ds(k)+':'+ds(v) for k,v in names.items())+'};\nconst aliases=<String,String>{'+','.join(ds(k)+':'+ds(v) for k,v in aliases.items())+'};\nconst catalog=<String,Map<String,String>>{\n'+',\n'.join(ds(l)+':{'+',\n'.join(ds(k)+':'+ds(v) for k,v in d.items())+'}' for l,d in catalog.items())+'\n};\n'
for path,data in [('static/i18n-catalog.js',web),('mobile/lib/core/catalog.dart',dart)]:
    target=root/path
    if '--check' in __import__('sys').argv:
        assert target.read_text(encoding='utf-8')==data,path+' is stale'
    else:target.write_text(data,encoding='utf-8')
