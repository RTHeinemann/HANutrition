"""Local catalog. Repository is trusted worker-only; CatalogService is the HA boundary.

No network, name-based identity binding, public transport or implicit booking.
"""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN
import json
import hashlib
import unicodedata
from .persistence import uid, scaled
from .storage import atomic
from .catalog_validation import (CatalogError, require, text, version, boolean,
    nutrients_valid, portions_shape, validate_request, numeric, SHAPES)

CORE=('energy_kcal','protein','fat','carbohydrate_available','carbohydrate_total')


def fold(text):
    return unicodedata.normalize('NFKC',text).casefold().replace('ä','ae').replace('ö','oe').replace('ü','ue')


def nutrients_complete(values):
    nutrients_valid(values)
    result={code:dict(item) for code,item in values.items()}
    for code in CORE:
        result.setdefault(code,dict(value=None,status='missing',unit='kcal' if code=='energy_kcal' else 'g',definition=code))
    for code,item in result.items():
        if not isinstance(code,str) or not code or item['definition']!=code:
            raise CatalogError('Explicit nutrient definition required')
        if code in CORE and item['unit']!=('kcal' if code=='energy_kcal' else 'g'):
            raise CatalogError('Invalid nutrient unit')
        if item['status'] not in {'known','missing','estimated'}:
            raise CatalogError('Only explicit reviewed input accepted')
        if (item['status']=='missing') != (item['value'] is None):
            raise CatalogError('Missing is distinct from zero')
        if item['status']=='estimated' and not item.get('method'):
            raise CatalogError('Estimate method required')
        if item['value'] is not None: scaled(item['value'])
    return result


def portions_valid(portions, unit):
    portions_shape(portions)
    result=[]
    for p in portions:
        if not isinstance(p.get('label'),str) or not p['label'].strip() or p.get('unit')!=unit or not p.get('conversion_source'):
            raise CatalogError('Explicit compatible portion conversion required')
        result.append(dict(label=p['label'],quantity=scaled(p['quantity'],positive=True,maximum='1000000'),unit=unit,conversion_source=p['conversion_source']))
    return result


class CatalogRepository:
    def _copy_portions(self, old, new, portions, unit):
        c=self.get_connection()
        if portions is None:
            portions=[dict(label=r['label'],quantity=Decimal(r['mass_scaled'])/1000,unit=r['unit'],conversion_source=r['conversion_source']) for r in c.execute('SELECT * FROM food_portions WHERE food_revision_id=?',(old,))]
        for p in portions_valid(portions,unit):
            c.execute('INSERT INTO food_portions VALUES(?,?,?,?,?,?)',(uid(),new,p['label'],p['quantity'],p['unit'],p['conversion_source']))

    def _visible(self, subject, food, archived=False):
        text(subject);text(food);boolean(archived)
        c=self.get_connection()
        row=c.execute('SELECT * FROM foods WHERE id=?',(food,)).fetchone()
        bound=c.execute("SELECT 1 FROM subjects WHERE id=? AND status='bound'",(subject,)).fetchone()
        if not row or not bound or (row['deleted_at'] and not archived): raise CatalogError('not_found')
        share=c.execute('SELECT 1 FROM food_shares WHERE food_id=? AND subject_id=?',(food,subject)).fetchone()
        if not (row['owner_subject_id']==subject or row['visibility']=='public_import' or (row['visibility']=='shared' and share)):
            raise CatalogError('not_found')
        return row

    def _owned(self, subject, food, expected_version):
        version(expected_version)
        row=self._visible(subject,food,True)
        if row['owner_subject_id']!=subject: raise CatalogError('not_found')
        if row['current_revision']!=expected_version: raise CatalogError('conflict')
        return row

    def _legacy_lineage(self, food, *, basis_only=False):
        """Revision provenance, not the current Food-ID, carries the review duty.

        UNION terminates even damaged/cyclic graphs; immutable source revisions
        retain the original review duty through arbitrarily many private copies.
        """
        return bool(self.get_connection().execute("""
            WITH RECURSIVE lineage(food_id) AS (
              SELECT ? UNION
              SELECT source.food_id FROM lineage l
              JOIN food_revisions revision ON revision.food_id=l.food_id
              JOIN food_revision_details d ON d.revision_id=revision.id
              JOIN food_revisions source ON source.id=d.origin_revision_id)
            SELECT 1 FROM lineage l CROSS JOIN food_revisions r ON r.food_id=l.food_id
            WHERE r.basis_status='legacy_unverified' OR (?=0 AND EXISTS(
              SELECT 1 FROM food_nutrients n WHERE n.food_revision_id=r.id AND n.status='legacy_unverified')) LIMIT 1
            """,(food,int(basis_only))).fetchone())

    def _basis_trusted(self, revision):
        c=self.get_connection()
        r=c.execute('SELECT food_id,basis_status FROM food_revisions WHERE id=?',(revision,)).fetchone()
        if r['basis_status']!='known': return False
        return not self._legacy_lineage(r['food_id'],basis_only=True) or bool(c.execute('SELECT 1 FROM basis_confirmations WHERE revision_id=?',(revision,)).fetchone())

    @staticmethod
    def _same_nutrients(supplied, original):
        # Compare stored precision and semantic status/definition, never interpret
        # a full form as human verification. Missing core fields stay missing.
        def canonical(values):
            values={code:dict(item) for code,item in values.items()}
            for code in CORE: values.setdefault(code,dict(value=None,status='missing',unit='kcal' if code=='energy_kcal' else 'g',definition=code))
            return {code:(None if item['value'] is None else scaled(item['value']),item['unit'],item['status'],item['definition'],item.get('method'),item.get('legacy_exact')) for code,item in values.items()}
        supplied={code:{**item,'legacy_exact':item.get('legacy_exact',original.get(code,{}).get('legacy_exact'))} for code,item in supplied.items()}
        return canonical(supplied)==canonical(original)

    def _copy_reviews(self, old, new, exclude=()):
        c=self.get_connection()
        for review in c.execute('SELECT * FROM nutrient_reviews WHERE revision_id=?',(old,)).fetchall():
            if review['code'] in exclude: continue
            fields='unit,definition,value_scaled,status,method,legacy_exact'
            before=c.execute('SELECT '+fields+' FROM food_nutrients WHERE food_revision_id=? AND code=?',(old,review['code'])).fetchone()
            after=c.execute('SELECT '+fields+' FROM food_nutrients WHERE food_revision_id=? AND code=?',(new,review['code'])).fetchone()
            if before is not None and after is not None and tuple(before)==tuple(after):
                c.execute('INSERT INTO nutrient_reviews VALUES(?,?,?,?)',(new,review['code'],review['actor_id'],review['evidence']))

    def _review_statuses(self, food, revision, statuses):
        """Historical stored Known is not proof of an individual human review.

        Projection only: old revisions/snapshots remain immutable. Legitimate
        copied human checks retain their revision-bound evidence rows.
        """
        if not self._legacy_lineage(food): return statuses
        checked={r[0] for r in self.get_connection().execute('SELECT code FROM nutrient_reviews WHERE revision_id=?',(revision,))}
        return {code:'legacy_unverified' if status in {'known','estimated'} and code not in checked else status for code,status in statuses.items()}

    def catalog_get(self, subject, food, revision=None, archived=False):
        if revision is not None: text(revision)
        header=self._visible(subject,food,archived)
        c=self.get_connection()
        r=c.execute('SELECT * FROM food_revisions WHERE food_id=? AND '+('id=?' if revision else 'revision=?'),(food,revision or header['current_revision'])).fetchone()
        if not r: raise CatalogError('not_found')
        data={k:r[k] for k in ('id','food_id','revision','name','brand','barcode','provider','external_id','source_revision','source_url','license','provenance','retrieved_at','created_at','basis_status','normalization_version')}
        data.update(revision_id=data.pop('id'),version=header['current_revision'],archived=header['deleted_at'] is not None,basis={'quantity':Decimal(r['basis_scaled'])/1000,'unit':r['basis_unit']},visibility=header['visibility'])
        image_row=c.execute('SELECT image_url FROM food_images WHERE revision_id=?',(r['id'],)).fetchone()
        data['image_url']=image_row[0] if image_row else None
        if header['visibility']!='public_import':
            data['owner']={'subject_id':header['owner_subject_id'],'is_self':header['owner_subject_id']==subject}
        data['nutrients']={n['code']:dict(value=None if n['value_scaled'] is None else Decimal(n['value_scaled'])/1000,unit=n['unit'],status=n['status'],definition=n['definition'],method=n['method'],legacy_exact=n['legacy_exact']) for n in c.execute('SELECT * FROM food_nutrients WHERE food_revision_id=?',(r['id'],))}
        for code in CORE: data['nutrients'].setdefault(code,dict(value=None,unit='kcal' if code=='energy_kcal' else 'g',status='missing',definition=code,method=None,legacy_exact=None))
        statuses=self._review_statuses(r['food_id'],r['id'],{code:n['status'] for code,n in data['nutrients'].items()})
        for code,status in statuses.items(): data['nutrients'][code]['status']=status
        trusted=self._basis_trusted(r['id'])
        data['basis_status']='known' if trusted else 'legacy_unverified'
        data['normalized_basis']={'quantity':100,'unit':r['basis_unit']}
        data['normalized_nutrients']={code:{**n,'status':'legacy_unverified' if not trusted and n['status']!='missing' else n['status'],'value':None if n['value'] is None or n['status']=='legacy_unverified' or not trusted else (n['value']*100000/Decimal(r['basis_scaled'])).quantize(Decimal('0.001'),rounding=ROUND_HALF_EVEN)} for code,n in data['nutrients'].items()}
        data['portions']=[dict(id=p['id'],label=p['label'],quantity=Decimal(p['mass_scaled'])/1000,unit=p['unit'],conversion_source=p['conversion_source']) for p in c.execute('SELECT * FROM food_portions WHERE food_revision_id=? ORDER BY label,id',(r['id'],))]
        detail=c.execute('SELECT * FROM food_revision_details WHERE revision_id=?',(r['id'],)).fetchone()
        data['category']=detail['category'] if detail else None
        if detail and header['visibility']!='public_import': data['origin']={k:detail[k] for k in ('origin_food_id','origin_revision_id')}
        pref=c.execute('SELECT * FROM food_preferences WHERE subject_id=? AND food_id=?',(subject,food)).fetchone()
        data['personal']=dict(favorite=bool(pref['favorite']) if pref else False,aliases=json.loads(pref['aliases_json']) if pref else [],portions=self._personal_portions(pref,r['id']) if pref else [])
        # Usage = any diary revision or recipe component pinning a revision of
        # this food. Used foods must be archived, never hard-deleted.
        data['used']=bool(c.execute('''SELECT 1 FROM diary_entry_revisions WHERE food_revision_id IN
            (SELECT id FROM food_revisions WHERE food_id=?) UNION ALL SELECT 1 FROM recipe_components WHERE food_revision_id IN
            (SELECT id FROM food_revisions WHERE food_id=?) LIMIT 1''',(food,food)).fetchone())
        return data

    def catalog_set_image(self, subject, food, data_base64, mime_type):
        import base64
        from pathlib import Path
        ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}.get(mime_type)
        require(ext is not None)
        try: data=base64.b64decode(data_base64, validate=True)
        except Exception: raise CatalogError('validation_error')
        require(0 < len(data) <= 2 * 1024 * 1024)
        current=self.catalog_get(subject, food)
        directory=Path(self.db_dir) / 'food-images'
        directory.mkdir(parents=True, exist_ok=True)
        target=directory / f"{food}.{ext}"
        target.write_bytes(data)
        for stale in directory.glob(f'{food}.*'):
            if stale != target: stale.unlink()
        url=f'/hanutrition-food-images/{food}.{ext}'
        c=self.get_connection()
        c.execute('INSERT INTO food_images(revision_id,image_url) VALUES(?,?) ON CONFLICT(revision_id) DO UPDATE SET image_url=excluded.image_url',(current['revision_id'], url))
        c.commit()
        return dict(food_id=food, revision_id=current['revision_id'], image_url=url)

    @atomic
    def catalog_create(self, subject, name, nutrients, *, basis=100, unit='g', portions=(), metadata=None, category=None, provenance='manual'):
        validate_request('create',dict(name=name,nutrients=nutrients,basis=basis,unit=unit,portions=portions,metadata=metadata,category=category,provenance=provenance))
        if not isinstance(name,str) or not name.strip() or unit not in {'g','ml'}: raise CatalogError('validation_error')
        if metadata and metadata.get('barcode') is not None and not isinstance(metadata['barcode'],str): raise CatalogError('Barcode must be TEXT')
        c=self.get_connection()
        if not c.execute("SELECT 1 FROM subjects WHERE id=? AND status='bound'",(subject,)).fetchone(): raise CatalogError('not_found')
        food,revision=uid(),uid()
        c.execute("INSERT INTO foods(id,owner_subject_id,visibility) VALUES(?,?,'private')",(food,subject))
        self._food_revision(food,revision,1,name,nutrients_complete(nutrients),basis,unit,None,None,provenance,metadata)
        self._copy_portions(None,revision,portions,unit)
        c.execute('INSERT INTO food_revision_details VALUES(?,?,NULL,NULL)',(revision,category))
        return food,revision

    @atomic
    def catalog_update(self, subject, food, expected_version, **changes):
        validate_request('update',dict(food=food,expected_version=expected_version,**changes))
        # Ownership and expected_version checked in same write transaction as revision.
        header=self._owned(subject,food,expected_version)
        if header['visibility']=='public_import': raise CatalogError('not_found')
        old=self.catalog_get(subject,food,archived=True)
        if set(changes)-{'name','nutrients','portions','metadata','basis','unit','category'}: raise CatalogError('validation_error')
        if 'name' in changes and (not isinstance(changes['name'],str) or not changes['name'].strip()): raise CatalogError('validation_error')
        if (changes.get('metadata') or {}).get('barcode') is not None and not isinstance(changes['metadata']['barcode'],str): raise CatalogError('validation_error')
        provided_values='nutrients' in changes
        values=changes.pop('nutrients',None)
        basis_changed=('basis' in changes and scaled(changes['basis'],positive=True,maximum='1000000')!=scaled(old['basis']['quantity'],positive=True,maximum='1000000')) or ('unit' in changes and changes['unit']!=old['basis']['unit'])
        if basis_changed and any(n['value'] is not None and code not in (values or {}) for code,n in old['nutrients'].items()):
            raise CatalogError('Explicit nutrient values required for basis change')
        legacy=self._legacy_lineage(food)
        if values is not None:
            merged={k:dict(v) for k,v in old['nutrients'].items()}
            for code,item in values.items():
                original=old['nutrients'].get(code,{})
                if 'legacy_exact' in item and item['legacy_exact']!=original.get('legacy_exact'):
                    raise CatalogError('Read-only evidence')
                # Omitted fields are untouched; explicit status=missing removes a value.
                merged[code]={**item,'legacy_exact':original.get('legacy_exact')}
            values=merged
        if values is not None and self._same_nutrients(values,old['nutrients']): values=None
        if values is not None and legacy: raise CatalogError('Individual nutrient review required')
        if legacy and (('basis' in changes and scaled(changes['basis'],positive=True,maximum='1000000')!=scaled(old['basis']['quantity'],positive=True,maximum='1000000')) or ('unit' in changes and changes['unit']!=old['basis']['unit'])):
            raise CatalogError('Explicit human basis confirmation required')
        if not provided_values and (('basis' in changes and Decimal(str(changes['basis']))!=old['basis']['quantity']) or ('unit' in changes and changes['unit']!=old['basis']['unit'])):
            raise CatalogError('Explicit nutrient values required for basis change')
        if values is None:
            values=old['nutrients']
        else:
            checked=nutrients_complete({k:{field:v for field,v in item.items() if field!='legacy_exact'} for k,item in values.items()})
            values={k:{**item,'legacy_exact':values[k].get('legacy_exact')} for k,item in checked.items()}
        return self.revise_food.__wrapped__(self,food,expected_version,changes.pop('name',old['name']),values,**changes)

    @atomic
    def catalog_archive(self, subject, food, expected_version, archived=True):
        boolean(archived)
        self._owned(subject,food,expected_version)
        self.get_connection().execute('UPDATE foods SET deleted_at=?,current_revision=current_revision+1 WHERE id=?',(datetime.now(timezone.utc).isoformat() if archived else None,food))
        # Revision numbering must remain contiguous even for status-only changes.
        c=self.get_connection(); old=c.execute('SELECT * FROM food_revisions WHERE food_id=? ORDER BY revision DESC LIMIT 1',(food,)).fetchone()
        row=dict(old);row.update(id=uid(),revision=expected_version+1,created_at=datetime.now(timezone.utc).isoformat())
        c.execute('INSERT INTO food_revisions('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()))
        self._clone_values(old['id'],row['id'])
        return row['id']

    def _clone_values(self, old, new):
        c=self.get_connection()
        for table,key in [('food_nutrients','food_revision_id'),('food_revision_details','revision_id'),('basis_confirmations','revision_id')]:
            cols=[r[1] for r in c.execute('PRAGMA table_info('+table+')')]
            c.execute('INSERT INTO '+table+'('+','.join(cols)+') SELECT '+','.join('?' if col==key else col for col in cols)+' FROM '+table+' WHERE '+key+'=?',(new,old))
        unit=c.execute('SELECT basis_unit FROM food_revisions WHERE id=?',(new,)).fetchone()[0]
        self._copy_portions(old,new,None,unit)
        self._copy_reviews(old,new)
        self._carry_personal_portions(old,new)

    @atomic
    def catalog_share(self, subject, food, expected_version, recipient, revoke=False, allow_copy=False):
        boolean(revoke);boolean(allow_copy);text(recipient)
        self._owned(subject,food,expected_version)
        c=self.get_connection()
        if revoke:
            existing=c.execute('SELECT 1 FROM food_shares WHERE food_id=? AND subject_id=? UNION SELECT 1 FROM food_copy_permissions WHERE food_id=? AND subject_id=?',(food,recipient,food,recipient)).fetchone()
            if not existing:
                return c.execute('SELECT id FROM food_revisions WHERE food_id=? AND revision=?',(food,expected_version)).fetchone()[0]
        elif not c.execute("SELECT 1 FROM subjects WHERE id=? AND status='bound'",(recipient,)).fetchone(): raise CatalogError('not_found')
        c.execute('DELETE FROM food_copy_permissions WHERE food_id=? AND subject_id=?',(food,recipient))
        if revoke: c.execute('DELETE FROM food_shares WHERE food_id=? AND subject_id=?',(food,recipient))
        else:
            c.execute('INSERT OR IGNORE INTO food_shares VALUES(?,?)',(food,recipient))
            c.execute("UPDATE foods SET visibility='shared' WHERE id=?",(food,))

        if not revoke and allow_copy:
            c.execute('INSERT INTO food_copy_permissions VALUES(?,?)',(food,recipient))
        header=c.execute('SELECT deleted_at FROM foods WHERE id=?',(food,)).fetchone()
        return self.catalog_archive.__wrapped__(self,subject,food,expected_version,header['deleted_at'] is not None)

    def _personal_portions(self, pref, revision):
        """JSON format upgrade is conservative: old unbound entries stay unbound."""
        result=[]
        for stored in json.loads(pref['portions_json']):
            item=dict(stored)
            item['quantity']=Decimal(str(item['quantity']))
            bindings=item.get('bound_revision_ids',[])
            selectable=revision in bindings and not item.get('retired',False)
            item.update(food_revision_id=revision if selectable else item.get('origin_revision_id'),
                        bound_revision_ids=bindings,selectable=selectable,
                        status='retired' if item.get('retired',False) else 'current' if selectable else 'stale' if bindings else 'unbound')
            result.append(item)
        return result

    def _carry_personal_portions(self, old, new):
        c=self.get_connection()
        rows=c.execute('SELECT id,food_id,basis_scaled,basis_unit FROM food_revisions WHERE id IN (?,?)',(old,new)).fetchall()
        before=next(r for r in rows if r['id']==old);after=next(r for r in rows if r['id']==new)
        if (before['basis_scaled'],before['basis_unit'])!=(after['basis_scaled'],after['basis_unit']): return
        for pref in c.execute('SELECT * FROM food_preferences WHERE food_id=?',(before['food_id'],)).fetchall():
            entries=json.loads(pref['portions_json']);changed=False
            for item in entries:
                bindings=item.get('bound_revision_ids',[])
                if old in bindings and new not in bindings and not item.get('retired',False):
                    bindings.append(new);changed=True
            if changed: c.execute('UPDATE food_preferences SET portions_json=? WHERE subject_id=? AND food_id=?',(json.dumps(entries),pref['subject_id'],before['food_id']))

    @atomic
    def catalog_preferences(self, subject, food, *, favorite=..., aliases=..., portions=...):
        validate_request('preferences',dict(food=food,**{k:v for k,v in [('favorite',favorite),('aliases',aliases),('portions',portions)] if v is not ...}))
        header=self._visible(subject,food)
        c=self.get_connection()
        current=c.execute('SELECT * FROM food_revisions WHERE food_id=? AND revision=?',(food,header['current_revision'])).fetchone()
        pref=c.execute('SELECT * FROM food_preferences WHERE subject_id=? AND food_id=?',(subject,food)).fetchone()
        entries=json.loads(pref['portions_json']) if pref else []
        by_id={item['id']:item for item in entries if 'id' in item}
        desired=[item.get('id') for item in entries if not item.get('retired',False)] if portions is ... else []
        selected=() if portions is ... else portions
        for raw,validated in zip(selected,portions_valid(selected,current['basis_unit'])):
            item=dict(validated);item['quantity']=str(Decimal(item['quantity'])/1000)
            if 'id' in raw:
                existing=by_id.get(raw['id'])
                require(existing is not None and all(existing[k]==item[k] for k in ('label','quantity','unit','conversion_source')))
                require(raw['id'] not in desired)
                existing['retired']=False
                if current['id'] not in existing['bound_revision_ids']: existing['bound_revision_ids'].append(current['id'])
                desired.append(raw['id'])
            else:
                item.update(id=uid(),format_version=1,origin_revision_id=current['id'],bound_revision_ids=[current['id']],retired=False)
                entries.append(item);desired.append(item['id'])
        if portions is not ...:
            for entry in entries: entry['retired']=entry.get('id') not in desired
        favorite=(bool(pref['favorite']) if pref else False) if favorite is ... else favorite
        aliases=(json.loads(pref['aliases_json']) if pref else []) if aliases is ... else list(aliases)
        c.execute('INSERT INTO food_preferences VALUES(?,?,?,?,?) ON CONFLICT(subject_id,food_id) DO UPDATE SET favorite=excluded.favorite,aliases_json=excluded.aliases_json,portions_json=excluded.portions_json',(subject,food,int(favorite),json.dumps(list(aliases)),json.dumps(entries)))

    @atomic
    def catalog_duplicate(self, subject, food):
        old=self.catalog_get(subject,food)
        header=self._visible(subject,food)
        # Read/use does not grant copying a private shared product.
        if header['owner_subject_id']!=subject and header['visibility']!='public_import' and not self.get_connection().execute('SELECT 1 FROM food_copy_permissions WHERE food_id=? AND subject_id=?',(food,subject)).fetchone(): raise CatalogError('not_found')
        f,r=uid(),uid();c=self.get_connection()
        c.execute("INSERT INTO foods(id,owner_subject_id,visibility) VALUES(?,?,'private')",(f,subject))
        src=dict(c.execute('SELECT * FROM food_revisions WHERE id=?',(old['revision_id'],)).fetchone());src.update(id=r,food_id=f,revision=1,basis_status='known' if self._basis_trusted(old['revision_id']) else 'legacy_unverified',created_at=datetime.now(timezone.utc).isoformat())
        c.execute('INSERT INTO food_revisions('+','.join(src)+') VALUES('+','.join('?' for _ in src)+')',tuple(src.values()))
        cols=[x[1] for x in c.execute('PRAGMA table_info(food_nutrients)')]
        c.execute('INSERT INTO food_nutrients('+','.join(cols)+') SELECT '+','.join('?' if x=='food_revision_id' else x for x in cols)+' FROM food_nutrients WHERE food_revision_id=?',(r,old['revision_id']))
        self._copy_portions(old['revision_id'],r,None,old['basis']['unit'])
        c.execute('INSERT INTO food_revision_details VALUES(?,?,?,?)',(r,old['category'],food,old['revision_id']))
        c.execute('INSERT INTO basis_confirmations SELECT ?,actor_id,evidence,origin_revision FROM basis_confirmations WHERE revision_id=?',(r,old['revision_id']))
        self._copy_reviews(old['revision_id'],r)
        # A copy retains both original evidence and any outstanding review duty.
        return f,r

    def catalog_portion_quantity(self, subject, food, revision, portion_id, multiplier=1):
        validate_request('portion_quantity',dict(food=food,revision=revision,portion_id=portion_id,multiplier=multiplier))
        item=self.catalog_get(subject,food,revision)
        amount=Decimal(scaled(multiplier,positive=True,maximum='1000000'))/1000
        for portion in [*item['portions'],*(p for p in item['personal']['portions'] if p['selectable'])]:
            if portion['id']==portion_id:
                quantity=Decimal(str(portion['quantity']))*amount
                numeric(quantity,positive=True,maximum='1000000')
                return {'quantity':quantity,'unit':portion['unit'],'food_revision_id':revision}
        raise CatalogError('not_found')

    def catalog_search(self, subject, query='', *, limit=50, favorites=False, offset=0, archived=False):
        validate_request('search',dict(query=query,limit=limit,favorites=favorites,offset=offset,archived=archived))
        c=self.get_connection()
        q=fold(query)
        def rank(food,barcode,name,brand,aliases):
            terms=[fold(name),fold(brand or ''),*[fold(t) for t in json.loads(aliases or '[]')]]
            if query==food:return 0
            if query and query==barcode:return 1
            if q in terms:return 2
            if not query or all(any(token in term for term in terms) for token in q.split()):return 3
            return 4
        c.create_function('hn_rank',5,rank,deterministic=True)
        c.create_function('hn_fold',1,fold,deterministic=True)
        # Only authorized lightweight rows enter ranking. Details are loaded by get
        # after an explicit selection, never N+1 for the entire catalog.
        rows=c.execute("""WITH visible AS NOT MATERIALIZED (
          SELECT f.id food_id,r.id revision_id,r.revision,r.name,r.brand,r.barcode,fi.image_url,
                 f.visibility,f.owner_subject_id,f.deleted_at IS NOT NULL archived,coalesce(p.favorite,0) favorite,
                 p.aliases_json,r.basis_scaled,r.basis_unit,
                 (SELECT fn.value_scaled FROM food_nutrients fn WHERE fn.food_revision_id=r.id AND fn.code='energy_kcal') energy_scaled,
                 (SELECT fn.value_scaled FROM food_nutrients fn WHERE fn.food_revision_id=r.id AND fn.code='protein') protein_scaled,
                 (SELECT fn.value_scaled FROM food_nutrients fn WHERE fn.food_revision_id=r.id AND fn.code='fat') fat_scaled,
                 (SELECT fn.value_scaled FROM food_nutrients fn WHERE fn.food_revision_id=r.id AND fn.code='carbohydrate_available') carb_scaled
          FROM foods f JOIN food_revisions r ON r.food_id=f.id AND r.revision=f.current_revision
          LEFT JOIN food_images fi ON fi.revision_id=r.id
          LEFT JOIN food_preferences p ON p.food_id=f.id AND p.subject_id=:subject
          WHERE (CASE WHEN :archived THEN f.deleted_at IS NOT NULL ELSE f.deleted_at IS NULL END)
          AND (:archived=0 OR f.owner_subject_id=:subject)
          AND EXISTS(SELECT 1 FROM subjects WHERE id=:subject AND status='bound')
          AND (f.owner_subject_id=:subject OR f.visibility='public_import' OR
               (f.visibility='shared' AND EXISTS(SELECT 1 FROM food_shares WHERE food_id=f.id AND subject_id=:subject)))
          AND (:favorites=0 OR p.favorite=1)), candidates AS (
          SELECT *,0 rank FROM visible WHERE food_id=:query
          UNION ALL SELECT *,1 rank FROM visible WHERE :query!='' AND barcode=:query AND food_id!=:query
          UNION ALL SELECT *,hn_rank(food_id,barcode,name,brand,aliases_json) rank
          FROM visible WHERE food_id!=:query AND (:query='' OR barcode IS NULL OR barcode!=:query))
          SELECT *,count(*) OVER() total FROM candidates WHERE rank<4
          ORDER BY rank,hn_fold(name),food_id LIMIT :limit OFFSET :offset""",
          dict(subject=subject,query=query,favorites=int(favorites),limit=limit,offset=offset,archived=bool(archived))).fetchall()
        result=[]
        for row in rows:
            item={k:row[k] for k in ('food_id','revision_id','revision','name','brand','barcode','image_url','visibility')}
            item['archived']=bool(row['archived'])
            item['personal']={'favorite':bool(row['favorite'])}
            if row['visibility']!='public_import':item['owner']={'subject_id':row['owner_subject_id'],'is_self':row['owner_subject_id']==subject}
            basis=row['basis_scaled']
            def preview_norm(scaled,basis=basis):
                return None if scaled is None or not basis else float((Decimal(scaled)*100/Decimal(basis)).quantize(Decimal('0.00')))
            item['preview']={'unit':row['basis_unit'],'energy_kcal':preview_norm(row['energy_scaled']),'protein':preview_norm(row['protein_scaled']),'fat':preview_norm(row['fat_scaled']),'carbohydrate_available':preview_norm(row['carb_scaled'])}
            result.append(item)
        count=rows[0]['total'] if rows else 0
        return dict(candidates=result,count=count,has_more=count>offset+limit)

    @atomic
    def catalog_ensure(self,subject,**payload):
        """Called only in application BEGIN IMMEDIATE; exhaustive visible recheck."""
        from .agent_foods import ensure
        return ensure(self,subject,payload)

    @atomic
    def catalog_add_portion(self,subject,food,portion):
        validate_request('add_portion',dict(food=food,portion=portion))
        current=self.catalog_get(subject,food)
        existing=[p for p in current['personal']['portions'] if p['selectable']]
        for item in [*current['portions'],*existing]:
            if all(str(item[k])==str(portion[k]) for k in ('label','unit')) and numeric(item['quantity'])==numeric(portion['quantity']):return dict(portion=item,food_revision=current['revision_id'])
        fields=('id','label','quantity','unit','conversion_source')
        self.catalog_preferences.__wrapped__(self,subject,food,portions=[{k:p[k] for k in fields} for p in existing]+[portion])
        updated=self.catalog_get(subject,food)
        return dict(portion=updated['personal']['portions'][-1],food_revision=current['revision_id'])

    @atomic
    def catalog_adopt_legacy(self, actor, food, evidence):
        """Trusted explicit single-item adoption; not exposed as a payload operation.

        Creates a new private identity, keeps originals quarantined/unmodified.
        Basis and each nutrient still require their separate human reviews.
        """
        identity=self.identity(actor)
        c=self.get_connection()
        old=c.execute("SELECT f.* FROM foods f JOIN subjects s ON s.id=f.owner_subject_id WHERE f.id=? AND s.status='legacy_unbound' AND f.visibility='private' AND f.deleted_at IS NULL",(food,)).fetchone()
        if not old or not identity or not identity.enabled or identity.kind!='human' or 'foods:write' not in identity.scopes or not isinstance(evidence,str) or not evidence.strip():
            raise CatalogError('not_found')
        source=c.execute('SELECT * FROM food_revisions WHERE food_id=? AND revision=?',(food,old['current_revision'])).fetchone()
        f,r=uid(),uid()
        c.execute("INSERT INTO foods(id,owner_subject_id,visibility) VALUES(?,?,'private')",(f,identity.subject))
        row=dict(source);row.update(id=r,food_id=f,revision=1,basis_status='legacy_unverified',created_at=datetime.now(timezone.utc).isoformat())
        c.execute('INSERT INTO food_revisions('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()))
        cols=[x[1] for x in c.execute('PRAGMA table_info(food_nutrients)')]
        c.execute('INSERT INTO food_nutrients('+','.join(cols)+') SELECT '+','.join('?' if x=='food_revision_id' else x for x in cols)+' FROM food_nutrients WHERE food_revision_id=?',(r,source['id']))
        self._copy_portions(source['id'],r,None,source['basis_unit'])
        c.execute('INSERT INTO food_revision_details VALUES(?,NULL,?,?)',(r,food,source['id']))
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,result) VALUES(?,?,'food:legacy_adopt',?,'ok')",(actor,identity.subject,f))
        # Evidence is immutable and bound to this adoption, not a basis confirmation.
        c.execute('INSERT INTO nutrient_reviews VALUES(?,?,?,?)',(r,'__adoption_only__',actor,evidence))
        return f,r

    @atomic
    def review_food_nutrients(self, food, expected_version, values, actor, evidence):
        validate_request('review',dict(food=food,expected_version=expected_version,values=values,evidence=evidence))
        identity=self.identity(actor)
        if not identity or not identity.enabled or identity.kind!='human' or 'foods:write' not in identity.scopes or not isinstance(evidence,str) or not evidence.strip(): raise CatalogError('Human nutrient review required')
        self._owned(identity.subject,food,expected_version)
        old=self.catalog_get(identity.subject,food)
        if not self._basis_trusted(old['revision_id']): raise CatalogError('Explicit basis confirmation required first')
        # Individually selected values are reviewed; unselected legacy evidence remains unchanged.
        checked=nutrients_complete(values)
        nutrients=old['nutrients'];nutrients.update({k:checked[k] for k in values})
        r=self.revise_food.__wrapped__(self,food,expected_version,old['name'],nutrients,review_codes=tuple(values))
        self.get_connection().executemany('INSERT INTO nutrient_reviews VALUES(?,?,?,?)',[(r,k,actor,evidence) for k in values])
        return r


class CatalogService:
    """Internal application API. Only a verified HA Context supplies actor identity."""
    def __init__(self, runtime): self.runtime=runtime

    async def execute(self, hass, context, subject, operation, **payload):
        if isinstance(operation,str) and operation in {'ensure','add_portion'}:
            return await self.runtime.application.execute(hass,context,subject,'foods/'+operation,**payload)
        from .runtime import Unavailable
        async with self.runtime.lock:
            if not self.runtime.loaded: raise Unavailable()
            return await self._execute(hass,context,subject,operation,**payload)

    async def _execute(self, hass, context, subject, operation, **payload):
        if not isinstance(operation,str) or operation not in SHAPES:
            return dict(api_version='1',request_id=uid(),error={'code':'validation_error'})
        gate='foods_read' if operation in {'get','search','portion_quantity'} else 'foods_share' if operation=='share' else 'foods_write'
        identity=await self.runtime.authorizer.authorize(hass,getattr(context,'user_id',None),subject,gate)
        if operation=='share':
            await self.runtime.authorizer.authorize(hass,getattr(context,'user_id',None),subject,'foods_write')
            if identity.kind!='human' or identity.subject!=subject:
                from .authorization import AccessDenied
                raise AccessDenied()
        try: validate_request(operation,payload)
        except CatalogError:
            return dict(api_version='1',request_id=uid(),error={'code':'validation_error'})
        def work():
            db=self.runtime.db
            if operation=='share':
                fresh=db.identity(context.user_id)
                if not fresh or not fresh.enabled or fresh.kind!='human' or fresh.subject!=subject or not {'foods:write','grants:manage'}<=fresh.scopes:
                    from .authorization import AccessDenied
                    raise AccessDenied()
            if operation=='review':
                db._owned(subject,payload['food'],payload['expected_version'])
                return db.review_food_nutrients(actor=context.user_id,**payload)
            return getattr(db,'catalog_'+operation)(subject,**payload)
        try:
            result=await self.runtime.worker(work)
        except CatalogError as error:
            code=str(error) if str(error) in {'not_found','conflict','validation_error'} else 'validation_error'
            return dict(api_version='1',request_id=uid(),error={'code':code})
        revision=hashlib.sha256(json.dumps(result,default=str,sort_keys=True).encode()).hexdigest()
        result=json.loads(json.dumps(result,default=lambda v:float(v) if isinstance(v,Decimal) else str(v)))
        return dict(api_version='1',request_id=uid(),calculation_version='1',data_revision=revision,data=result)
