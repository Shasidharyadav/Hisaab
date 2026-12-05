from types import SimpleNamespace as N
import pytest
from app.translations import source,version,valid_code,valid_messages,translate_pack,discover,chunks

class Client:
    def __init__(self):self.calls=[]
    def get_supported_languages(self,**kw):
        return N(languages=[N(language_code='fr',display_name='French',support_target=True),N(language_code='en',display_name='English',support_target=True),N(language_code='bad/path',display_name='Bad',support_target=True)])
    def translate_text(self,request,**kw):
        self.calls.append(request)
        return N(translations=[N(translated_text='FR '+v) for v in request['contents']])

def test_provider_contract_and_batch_bounds():
    c=Client()
    assert discover(c,'projects/test/locations/global')=={'fr':'French'}
    pack=translate_pack(c,'projects/test/locations/global','fr','French')
    assert pack['version']==version() and valid_messages(pack['messages'])
    assert set(pack['messages'])==set(source())
    assert all(sum(map(len,b))<=4500 and len(b)<=100 for b in chunks(source()))
    assert all(call['mime_type']=='text/plain' and call['source_language_code']=='en' and call['target_language_code']=='fr' for call in c.calls)
    assert [v for call in c.calls for v in call['contents']]==list(source())

def test_pack_validation_and_invalid_targets():
    assert valid_code('zh-TW') and valid_code('fr') and not valid_code('../x')
    assert not valid_messages({'arbitrary':'text'})
    assert not valid_messages(dict.fromkeys(source(),''))
    with pytest.raises(ValueError):translate_pack(Client(),'projects/test/locations/global','../x','Bad')

def test_public_discovery_is_disabled_by_default(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.delenv('HISAAB_TRANSLATION_PACKS',raising=False)
    c=TestClient(main.app, base_url="http://localhost")
    assert c.get('/api/localization/languages').json()['languages']==[]
    assert c.get('/api/localization/packs/fr').status_code==404

def test_public_routes_only_read_published_packs(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main,translations
    monkeypatch.setenv('HISAAB_TRANSLATION_PACKS','1')
    db=object()
    monkeypatch.setattr(main,'security',N(production=True,origin='https://hisaab.example',db=db))
    pack=translate_pack(Client(),'projects/test/locations/global','fr','French')
    calls=[]
    def public(actual,code=None):
        assert actual is db
        calls.append(code)
        return [{'code':'fr','name':'French','machine_translated':True}] if code is None else pack if code=='fr' else None
    monkeypatch.setattr(translations,'cached_public',public)
    c=TestClient(main.app, base_url="http://localhost")
    assert c.get('/api/localization/languages').json()['languages'][0]['code']=='fr'
    assert c.get('/api/localization/packs/fr').json()==pack
    assert c.get('/api/localization/packs/zz').status_code==404
    assert c.get('/api/localization/packs/INVALID!').status_code==404
    assert calls==[None,'fr','zz']
