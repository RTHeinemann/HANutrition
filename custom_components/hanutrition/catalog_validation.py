"""Explicit catalog input shapes. No catch-all conversion of programming errors."""
from decimal import Decimal
from .persistence import scaled


class CatalogError(ValueError):
    """Expected domain/validation failure, safe to map at the HA boundary."""


def require(condition):
    if not condition: raise CatalogError('validation_error')


def text(value, nullable=False):
    require((nullable and value is None) or (isinstance(value,str) and bool(value.strip())))


def version(value):
    require(type(value) is int and value>0)


def boolean(value):
    require(type(value) is bool)


def numeric(value, positive=False, maximum='1000000000'):
    require(isinstance(value,(int,float,str,Decimal)))
    try: return scaled(value,positive=positive,maximum=maximum)
    except ValueError: raise CatalogError('validation_error') from None


def metadata_valid(value):
    if value is None: return
    fields={'external_id','source_revision','source_url','retrieved_at','brand','barcode','image_url','normalization_version'}
    require(isinstance(value,dict) and set(value)<=fields)
    for key,item in value.items():
        require(item is None or isinstance(item,str))
        if key=='normalization_version': text(item)


def aliases_valid(value):
    require(isinstance(value,(list,tuple)))
    for item in value: text(item)


def nutrients_valid(values, *, passthrough=False):
    require(isinstance(values,dict))
    required={'value','status','unit','definition'}
    for code,item in values.items():
        text(code)
        require(isinstance(item,dict) and required<=set(item) and set(item)<=required|({'method','legacy_exact'} if passthrough else {'method'}))
        require(isinstance(item['definition'],str) and bool(item['definition']) and (passthrough or item['definition']==code))
        if 'legacy_exact' in item: require(item['legacy_exact'] is None or isinstance(item['legacy_exact'],str))
        text(item['unit'])
        require(isinstance(item['status'],str) and item['status'] in ({'known','missing','estimated','legacy_unverified'} if passthrough else {'known','missing','estimated'}))
        require((item['status']=='missing' and item['value'] is None) or (item['status']=='legacy_unverified' and passthrough) or (item['status'] in {'known','estimated'} and item['value'] is not None))
        if item.get('method') is not None: text(item['method'])
        if item['status']=='estimated': text(item.get('method'))
        if item['value'] is not None: numeric(item['value'])
        if code in {'energy_kcal','protein','fat','carbohydrate_available','carbohydrate_total'}:
            require(item['unit']==('kcal' if code=='energy_kcal' else 'g'))


def portions_shape(value):
    require(isinstance(value,(list,tuple)))
    required={'label','quantity','unit','conversion_source'}
    for item in value:
        require(isinstance(item,dict) and required<=set(item) and set(item)<=required|{'id'})
        for field in ('label','conversion_source'): text(item[field])
        require(isinstance(item['unit'],str) and item['unit'] in {'g','ml'})
        numeric(item['quantity'],positive=True,maximum='1000000')
        if 'id' in item: text(item['id'])


# Required and optional keys are explicit for every entry point, including reads.
SHAPES={
 'ensure':({'name','nutrients'},{'basis','unit','portions','metadata','category','provenance','rejected_candidates','variant','search_queries','selection'}),
 'add_portion':({'food','portion'},set()),
 'get':({'food'},{'revision','archived'}),
 'search':(set(),{'query','limit','favorites','offset','archived'}),
 'create':({'name','nutrients'},{'basis','unit','portions','metadata','category','provenance'}),
 'update':({'food','expected_version'},{'name','nutrients','basis','unit','portions','metadata','category'}),
 'archive':({'food','expected_version'},{'archived'}),
 'share':({'food','expected_version','recipient'},{'revoke','allow_copy'}),
 'preferences':({'food'},{'favorite','aliases','portions'}),
 'duplicate':({'food'},set()),
 'review':({'food','expected_version','values','evidence'},set()),
 'portion_quantity':({'food','revision','portion_id'},{'multiplier'}),
 'set_image':({'food','data_base64','mime_type'},set()),
}


def validate_request(operation,payload):
    require(isinstance(operation,str) and operation in SHAPES)
    required,optional=SHAPES[operation]
    require(required<=set(payload) and set(payload)<=required|optional)
    for key,value in payload.items():
        if key in {'food','recipient','name','evidence','portion_id','provenance'}: text(value)
        elif key in {'category','revision'}: text(value,nullable=operation!='portion_quantity')
        elif key=='expected_version': version(value)
        elif key in {'archived','revoke','allow_copy','favorites','favorite'}: boolean(value)
        elif key in {'nutrients','values'}: nutrients_valid(value,passthrough=operation=='update')
        elif key=='portions': portions_shape(value)
        elif key=='portion': portions_shape([value])
        elif key=='variant':
            from .agent_foods import variant_valid
            variant_valid(value)
        elif key=='search_queries':require(isinstance(value,(list,tuple)) and all(isinstance(item,str) for item in value))
        elif key=='selection':
            require(isinstance(value,dict) and set(value)=={'food_id','revision_id'})
            for item in value.values():text(item)
        elif key=='rejected_candidates':
            require(isinstance(value,dict))
            for food,revision in value.items():text(food);text(revision)
        elif key=='aliases': aliases_valid(value)
        elif key=='metadata': metadata_valid(value)
        elif key=='unit': require(isinstance(value,str) and value in {'g','ml'})
        elif key in {'basis','multiplier'}: numeric(value,positive=True,maximum='1000000')
        elif key=='query': require(isinstance(value,str))
        elif key=='offset': require(type(value) is int and 0<=value<=1000000)
        elif key=='limit': require(type(value) is int and 1<=value<=200)
