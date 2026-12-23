"""Normalized personal diary repository. Worker-only; application owns transaction/auth."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN
import json
from zoneinfo import ZoneInfo
from .catalog_validation import CatalogError, require, text, version, numeric
from .integrity import canonical_date
from .persistence import uid

MEALS=('breakfast','lunch','dinner','snack')
METRICS=('energy_kcal','protein','fat','carbohydrate_available')


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,default=str)


class DiaryRepository:
    def diary_get_entry(self, subject, entry_id, revision=None):
        text(entry_id)
        c=self.get_connection()
        entry=c.execute('SELECT * FROM diary_entries WHERE id=? AND subject_id=?',(entry_id,subject)).fetchone()
        if not entry:raise CatalogError('not_found')
        if revision is not None:version(revision)
        r=c.execute('SELECT * FROM diary_entry_revisions WHERE entry_id=? AND revision=?',(entry_id,revision or entry['current_revision'])).fetchone()
        if not r:raise CatalogError('not_found')
        meal=c.execute('SELECT meal_type FROM diary_meals WHERE id=?',(entry['meal_id'],)).fetchone()[0]
        metadata=json.loads(r['reason']) if r['reason'].startswith('{') else {'meal_type':meal}
        if not r['reason'].startswith('{'):
            successor=c.execute('SELECT reason FROM diary_entry_revisions WHERE entry_id=? AND revision=?',(entry_id,r['revision']+1)).fetchone()
            if successor and successor[0].startswith('{'):
                previous=json.loads(successor[0]).get('previous_meal_id')
                original=c.execute('SELECT meal_type FROM diary_meals WHERE id=? AND subject_id=?',(previous,subject)).fetchone()
                if original:metadata['meal_type']=original[0]
        nutrients={n['code']:dict(value=None if n['consumed_scaled'] is None else Decimal(n['consumed_scaled'])/1000,basis_value=None if n['basis_scaled'] is None else Decimal(n['basis_scaled'])/1000,unit=n['unit'],status=n['status'],definition=n['definition'],method=n['method'],legacy_exact=n['consumed_exact'] if n['status']=='legacy_unverified' else None) for n in c.execute('SELECT * FROM diary_snapshot_nutrients WHERE entry_revision_id=?',(r['id'],))}
        for code in METRICS:nutrients.setdefault(code,dict(value=None,basis_value=None,status='missing',unit='kcal' if code=='energy_kcal' else 'g',definition=code,method=None))
        return dict(entry_id=entry_id,version=entry['version'],revision=r['revision'],revision_id=r['id'],deleted=entry['deleted_at'] is not None,revision_deleted=metadata.get('change_reason')=='delete_entry',name=r['copied_name'],food_revision=r['food_revision_id'],quantity=None if r['quantity_scaled'] is None else Decimal(r['quantity_scaled'])/1000,basis=None if r['basis_scaled'] is None else Decimal(r['basis_scaled'])/1000,unit=r['unit'],local_date=r['local_date'],timezone=r['timezone'],occurred_at=r['occurred_at'],time_precision=r['time_precision'],created_at=r['created_at'],note=r['copied_notes'],nutrients=nutrients,**metadata)

    def diary_list(self, subject, start_date, end_date_exclusive, limit=50, offset=0):
        canonical_date(start_date);canonical_date(end_date_exclusive)
        from datetime import date
        require(0<(date.fromisoformat(end_date_exclusive)-date.fromisoformat(start_date)).days<=366)
        require(type(limit) is int and 1<=limit<=200 and type(offset) is int and offset>=0)
        rows=self.get_connection().execute('''SELECT e.id FROM diary_entries e JOIN diary_entry_revisions r ON r.entry_id=e.id AND r.revision=e.current_revision WHERE e.subject_id=? AND e.deleted_at IS NULL AND r.local_date>=? AND r.local_date<? ORDER BY r.local_date,e.id LIMIT ? OFFSET ?''',(subject,start_date,end_date_exclusive,limit+1,offset)).fetchall()
        return dict(entries=[self.diary_get_entry(subject,row[0]) for row in rows[:limit]],has_more=len(rows)>limit)

    def diary_day_summary(self,subject,local_date):
        canonical_date(local_date)
        c=self.get_connection()
        rows=c.execute('''SELECT n.code,n.consumed_scaled,n.status FROM diary_entries e JOIN diary_entry_revisions r ON r.entry_id=e.id AND r.revision=e.current_revision JOIN diary_snapshot_nutrients n ON n.entry_revision_id=r.id WHERE e.subject_id=? AND e.deleted_at IS NULL AND r.local_date=?''',(subject,local_date)).fetchall()
        count=c.execute('''SELECT count(*) FROM diary_entries e JOIN diary_entry_revisions r ON r.entry_id=e.id AND r.revision=e.current_revision WHERE e.subject_id=? AND e.deleted_at IS NULL AND r.local_date=?''',(subject,local_date)).fetchone()[0]
        metrics={}
        for code in METRICS:
            items=[r for r in rows if r['code']==code]
            trusted=[r for r in items if r['consumed_scaled'] is not None and r['status'] in {'known','estimated'}]
            metrics[code]=dict(known_sum=Decimal(sum(r['consumed_scaled'] for r in trusted))/1000 if trusted else None,complete=count>0 and len(trusted)==count,missing_count=count-len(trusted),estimated_count=sum(r['status']=='estimated' for r in trusted),unit='kcal' if code=='energy_kcal' else 'g')
        return dict(local_date=local_date,entry_count=count,intake_status='unknown' if count==0 else 'partial',metrics=metrics)

    def diary_write(self,subject,actor,operation,payload,timezone_name):
        c=self.get_connection();p=dict(payload);ZoneInfo(timezone_name)
        if operation=='create_entry':
            required={'food_id','food_revision','quantity','unit','local_date','meal_type'}
            require(required<=set(p) and set(p)<=required|{'occurred_at','note','portion_id','multiplier','recipe'})
            text(p['food_revision']);food=self.catalog_get(subject,p['food_id'],p['food_revision'])
            require(food['basis_status']=='known')
            old=None;entry_id=uid();number=1
        elif operation=='update_entry':
            require(set(p)=={'entry_id','expected_version','changes'} and isinstance(p['changes'],dict))
            version(p['expected_version'])
            old=self.diary_get_entry(subject,p['entry_id'])
            if old['deleted']:raise CatalogError('not_found')
            if old['version']!=p['expected_version']:raise CatalogError('conflict')
            changes=p['changes'];require(set(changes)<={'food_id','food_revision','quantity','unit','local_date','meal_type','occurred_at','note','portion_id','multiplier'})
            require(('food_id' in changes)==('food_revision' in changes))
            if 'food_revision' in changes:text(changes['food_revision'])
            if 'portion_id' in changes and 'multiplier' not in changes:changes={**changes,'multiplier':1 if changes['portion_id'] else None}
            p={key:old.get(key) for key in ('quantity','unit','local_date','meal_type','occurred_at','note','portion_id','multiplier')};p.update(changes)
            # Unchanged full forms are metadata-only. Explicit free quantity changes
            # detach a portion; explicit portions are authoritative over quantity.
            if ('food_revision' in changes and changes['food_revision']!=old['food_revision']) or ('quantity' in changes and numeric(changes['quantity'])!=numeric(old['quantity'])):
                if 'portion_id' not in changes:p.update(portion_id=None,multiplier=None)
            food=self.catalog_get(subject,p['food_id'],p['food_revision']) if 'food_id' in changes else None
            if food:require(food['basis_status']=='known')
            entry_id=old['entry_id'];number=old['version']+1
        else:raise CatalogError('validation_error')
        canonical_date(p['local_date']);require(isinstance(p['meal_type'],str) and p['meal_type'] in MEALS)
        require(p.get('note') is None or isinstance(p['note'],str) and len(p['note'])<=4000)
        if p.get('occurred_at') is not None:
            text(p['occurred_at']);instant=datetime.fromisoformat(p['occurred_at'])
            require(instant.tzinfo is not None and instant.astimezone(ZoneInfo(timezone_name)).date().isoformat()==p['local_date'])
        basis=food['basis']['quantity'] if food else old['basis'];unit=food['basis']['unit'] if food else old['unit']
        numeric(p['quantity'],positive=True,maximum='1000000');require(p['unit']==unit)
        require(p.get('multiplier') is None or bool(p.get('portion_id')))
        if p.get('portion_id'):
            # Keep immutable saved portion metadata on metadata-only edits, even
            # after catalog changes. Explicit new selection resolves its revision.
            if food is None and ('portion_id' in changes or 'multiplier' in changes):
                food=self.catalog_get(subject,c.execute('SELECT food_id FROM food_revisions WHERE id=?',(old['food_revision'],)).fetchone()[0],old['food_revision'])
            if food is not None:
                portion=self.catalog_portion_quantity(subject,food['food_id'],food['revision_id'],p['portion_id'],p['multiplier'] if p.get('multiplier') is not None else 1)
                p.update(quantity=portion['quantity'],unit=portion['unit'],multiplier=(p['multiplier'] if p.get('multiplier') is not None else 1))
        require(p['unit']==unit)
        amount=numeric(p['quantity'],positive=True,maximum='1000000');base=numeric(basis,positive=True,maximum='1000000')
        previous_meal=c.execute('SELECT meal_id FROM diary_entries WHERE id=?',(entry_id,)).fetchone() if old else None
        meal=uid();revision_id=uid()
        c.execute('INSERT INTO diary_meals(id,subject_id,local_date,meal_type) VALUES(?,?,?,?)',(meal,subject,p['local_date'],p['meal_type']))
        if old:c.execute('UPDATE diary_entries SET meal_id=?,current_revision=?,version=? WHERE id=? AND subject_id=?',(meal,number,number,entry_id,subject))
        else:c.execute('INSERT INTO diary_entries(id,subject_id,meal_id) VALUES(?,?,?)',(entry_id,subject,meal))
        metadata=dict(format_version=1,change_reason=operation,previous_meal_id=previous_meal[0] if previous_meal else None,meal_type=p['meal_type'],portion_id=p.get('portion_id'),multiplier=p.get('multiplier'))
        recipe_marker=p.get('recipe') if operation=='create_entry' else None
        require(recipe_marker is None or (isinstance(recipe_marker,dict) and set(recipe_marker)<={'id','name'} and isinstance(recipe_marker.get('id'),str) and isinstance(recipe_marker.get('name'),str) and recipe_marker['id'] and recipe_marker['name'] and len(recipe_marker['name'])<=200))
        if recipe_marker:metadata['recipe']=recipe_marker
        c.execute('''INSERT INTO diary_entry_revisions(id,entry_id,revision,food_revision_id,copied_name,quantity_scaled,basis_scaled,unit,occurred_at,local_date,timezone,time_precision,actor_id,reason,copied_notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(revision_id,entry_id,number,food['revision_id'] if food else old['food_revision'],food['name'] if food else old['name'],amount,base,unit,p.get('occurred_at'),p['local_date'],timezone_name,'instant' if p.get('occurred_at') else 'date_only',actor,canonical(metadata),p.get('note')))
        nutrients=food['nutrients'] if food else {code:{**item,'value':item['basis_value']} for code,item in old['nutrients'].items()}
        for code,item in nutrients.items():
            value=None if item['value'] is None else numeric(item['value'])
            consumed=None if value is None or item['status'] not in {'known','estimated'} else int((Decimal(value)*amount/base).quantize(Decimal(1),rounding=ROUND_HALF_EVEN))
            require(consumed is None or consumed<=1000000000000)
            c.execute('INSERT INTO diary_snapshot_nutrients VALUES(?,?,?,?,?,?,?,?,?,?)',(revision_id,code,item['unit'],item['definition'],value,consumed,None,item['status'],item.get('method'),'1'))
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,revision,result) VALUES(?,?,?,?,?,'ok')",(actor,subject,'diary:'+operation,entry_id,number))
        return dict(entry_id=entry_id,revision=number,revision_id=revision_id)

    def diary_delete_proposal(self,subject,actor,entry_id,expected_version):
        version(expected_version);entry=self.diary_get_entry(subject,entry_id)
        if entry['deleted']:raise CatalogError('not_found')
        if entry['version']!=expected_version:raise CatalogError('conflict')
        proposal=uid();expiry=(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat()
        template=canonical(dict(actor=actor,subject=subject,entry_id=entry_id,expected_version=expected_version,operation='delete_entry',expires_at=expiry))
        self.get_connection().execute('INSERT INTO confirmation_proposals(id,actor_id,subject_id,operation,expected_version,immutable_payload,expires_at) VALUES(?,?,?,?,?,?,?)',(proposal,actor,subject,'delete_entry',expected_version,template,expiry))
        # Immutable source of truth; mutable proposal columns are only an index/consumption marker.
        self.get_connection().execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,result) VALUES(?,?,'diary:delete_template',?,?)",(actor,subject,proposal,template))
        return dict(proposal_id=proposal,expires_at=expiry,entry=entry)

    def diary_confirm_delete(self,subject,actor,proposal_id):
        text(proposal_id);c=self.get_connection();identity=self.identity(actor)
        if not identity or not identity.enabled or identity.kind!='human':raise CatalogError('forbidden')
        proposal=c.execute('SELECT * FROM confirmation_proposals WHERE id=? AND subject_id=?',(proposal_id,subject)).fetchone()
        if not proposal:raise CatalogError('not_found')
        original=c.execute("SELECT result FROM audit_events WHERE object_id=? AND subject_id=? AND operation='diary:delete_template'",(proposal_id,subject)).fetchone()
        if not original or original[0]!=proposal['immutable_payload']:raise CatalogError('conflict')
        template=json.loads(original[0])
        require(template['subject']==subject and template['actor']==proposal['actor_id'] and template['operation']=='delete_entry' and template['expected_version']==proposal['expected_version'] and template['expires_at']==proposal['expires_at'])
        if proposal['consumed_at']:raise CatalogError('conflict')
        if datetime.fromisoformat(template['expires_at'])<=datetime.now(timezone.utc):raise CatalogError('confirmation_expired')
        requester=self.identity(template['actor'])
        for scope in ('diary:read','diary:delete'):
            if not requester or not requester.enabled or scope not in requester.scopes or not (requester.kind=='human' and requester.subject==subject or self.allows(template['actor'],subject,scope,datetime.now(timezone.utc))):raise CatalogError('forbidden')
        entry=self.diary_get_entry(subject,template['entry_id'])
        if entry['version']!=template['expected_version'] or entry['deleted']:raise CatalogError('conflict')
        old=c.execute('SELECT * FROM diary_entry_revisions WHERE id=?',(entry['revision_id'],)).fetchone();row=dict(old)
        metadata=json.loads(old['reason']) if old['reason'].startswith('{') else dict(meal_type=entry['meal_type'])
        metadata.update(change_reason='delete_entry',proposal_id=proposal_id)
        number=entry['version']+1;row.update(id=uid(),revision=number,actor_id=actor,reason=canonical(metadata),created_at=datetime.now(timezone.utc).isoformat())
        c.execute('INSERT INTO diary_entry_revisions('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()))
        columns=[r[1] for r in c.execute('PRAGMA table_info(diary_snapshot_nutrients)')]
        c.execute('INSERT INTO diary_snapshot_nutrients SELECT ?,code,unit,definition,basis_scaled,consumed_scaled,consumed_exact,status,method,calculation_version FROM diary_snapshot_nutrients WHERE entry_revision_id=?',(row['id'],old['id']))
        c.execute('UPDATE diary_entries SET deleted_at=?,version=?,current_revision=? WHERE id=?',(datetime.now(timezone.utc).isoformat(),number,number,entry['entry_id']))
        c.execute('UPDATE confirmation_proposals SET confirmed_by=?,consumed_at=? WHERE id=?',(actor,datetime.now(timezone.utc).isoformat(),proposal_id))
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,revision,result) VALUES(?,?,'diary:delete',?,?,'ok')",(actor,subject,entry['entry_id'],number))
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,revision,result) VALUES(?,?,'diary:confirm_proposal',?,?,?)",(actor,subject,proposal_id,number,canonical(dict(entry_id=entry['entry_id'],requester=template['actor']))))
        return dict(entry_id=entry['entry_id'],revision=number,deleted=True,proposal_id=proposal_id)

    def diary_pending_deletions(self,subject):
        c=self.get_connection();result=[]
        rows=c.execute("SELECT * FROM confirmation_proposals WHERE subject_id=? AND operation='delete_entry' AND consumed_at IS NULL AND expires_at>? ORDER BY expires_at,id LIMIT 200",(subject,datetime.now(timezone.utc).isoformat())).fetchall()
        for row in rows:
            original=c.execute("SELECT result FROM audit_events WHERE object_id=? AND subject_id=? AND operation='diary:delete_template'",(row['id'],subject)).fetchone()
            if not original or original[0]!=row['immutable_payload']:continue
            template=json.loads(original[0]);entry=self.diary_get_entry(subject,template['entry_id'])
            if entry['deleted'] or entry['version']!=template['expected_version']:continue
            result.append(dict(proposal_id=row['id'],expires_at=template['expires_at'],requester=dict(actor_id=template['actor']),entry=entry))
        return dict(proposals=result)

    def diary_reject_delete(self,subject,actor,proposal_id):
        text(proposal_id);c=self.get_connection();identity=self.identity(actor)
        if not identity or not identity.enabled or identity.kind!='human':raise CatalogError('forbidden')
        row=c.execute('SELECT * FROM confirmation_proposals WHERE id=? AND subject_id=?',(proposal_id,subject)).fetchone()
        if not row:raise CatalogError('not_found')
        if row['consumed_at']:raise CatalogError('conflict')
        if datetime.fromisoformat(row['expires_at'])<=datetime.now(timezone.utc):raise CatalogError('confirmation_expired')
        original=c.execute("SELECT result FROM audit_events WHERE object_id=? AND subject_id=? AND operation='diary:delete_template'",(proposal_id,subject)).fetchone()
        if not original or original[0]!=row['immutable_payload']:raise CatalogError('conflict')
        template=json.loads(original[0]);entry=self.diary_get_entry(subject,template['entry_id'])
        if entry['deleted'] or entry['version']!=template['expected_version']:raise CatalogError('conflict')
        c.execute('UPDATE confirmation_proposals SET confirmed_by=?,consumed_at=? WHERE id=?',(actor,datetime.now(timezone.utc).isoformat(),proposal_id))
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,result) VALUES(?,?,'diary:reject_proposal',?,'rejected')",(actor,subject,proposal_id))
        return dict(proposal_id=proposal_id,status='rejected')

    def diary_proposal_requester(self,subject,proposal_id):
        """Immutable requester lookup after caller authorization; worker only."""
        text(proposal_id)
        row=self.get_connection().execute("SELECT result FROM audit_events WHERE subject_id=? AND object_id=? AND operation='diary:delete_template'",(subject,proposal_id)).fetchone()
        if not row:raise CatalogError('not_found')
        return json.loads(row[0])['actor']
