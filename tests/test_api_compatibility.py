from copy import deepcopy
from scripts.api_compatibility import compare

BASE={'paths':{'/api/test':{'get':{'parameters':[{'in':'query','name':'limit','required':False,'schema':{'type':'integer'}}],
          'responses':{'200':{'content':{'application/json':{'schema':{'$ref':'#/components/schemas/Record'}}}}}}}},
      'components':{'schemas':{'Record':{'type':'object','properties':{'id':{'type':'string'}},'required':['id']}}}}


def test_additive_api_changes_pass():
    new=deepcopy(BASE)
    new['paths']['/api/test']['get']['parameters'].append({'in':'query','name':'after','required':False,'schema':{'type':'string'}})
    new['components']['schemas']['Record']['properties']['name']={'type':'string'}
    assert compare(BASE,new)['passed']


def test_breaking_api_changes_fail():
    new=deepcopy(BASE)
    new['paths']['/api/test']['get']['parameters'][0]['required']=True
    new['components']['schemas']['Record']['properties']['id']['type']='integer'
    assert not compare(BASE,new)['passed']
    assert not compare(BASE,{'paths':{},'components':{}})['passed']
