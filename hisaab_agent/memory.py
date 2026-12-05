"""Model context contains bounded entity references, never arbitrary stored text."""
import uuid


def _id(value):
    if not isinstance(value,str) or len(value)!=36:
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


def bounded_memory(value):
    if not isinstance(value,dict):
        return {}
    result={}
    for key in ('last_customer_id','last_product_id'):
        if (entity_id:=_id(value.get(key))) is not None:
            result[key]=entity_id
    ids=value.get('last_product_ids')
    if isinstance(ids,list):
        # Never walk an unbounded legacy or corrupted list.
        values=[entity_id for item in ids[:12] if (entity_id:=_id(item)) is not None]
        if values:
            result['last_product_ids']=list(dict.fromkeys(values))
    return result
