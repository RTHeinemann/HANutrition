"""Internal repositories, not public APIs. All methods run on the SQLite worker."""
from datetime import datetime, date, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo
import sqlite3

from .storage import atomic
from .integrity import canonical_date, protections


def uid():
    return str(uuid4())


def scaled(value, *, positive=False, maximum='1000000000'):
    if isinstance(value, bool):
        raise ValueError('Invalid numeric value')
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number < 0 or number > Decimal(maximum) or (positive and number <= 0):
            raise ValueError('Invalid numeric value')
        result = int((number * 1000).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
        if positive and result <= 0:
            raise ValueError('Quantity below precision')
        return result
    except (InvalidOperation, TypeError):
        raise ValueError('Invalid numeric value') from None


def install(conn):
    # executescript would implicitly COMMIT: parse complete statements instead.
    buffer = ''
    for line in Path(__file__).with_name('schema.sql').read_text().splitlines(True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            conn.execute(buffer)
            buffer = ''
    for table, field, definition in (
        ('food_nutrients','legacy_exact','TEXT'),
        ('diary_entry_revisions','copied_notes','TEXT'),
        ('food_revisions','brand','TEXT'),
        ('food_revisions','barcode','TEXT'),
        ('food_revisions','normalization_version',"TEXT NOT NULL DEFAULT '1'"),
        ('food_revisions','basis_status',"TEXT NOT NULL DEFAULT 'known' CHECK(basis_status IN ('known','legacy_unverified'))"),
    ):
        if field not in {row[1] for row in conn.execute(f'PRAGMA table_info({table})')}:
            conn.execute(f'ALTER TABLE {table} ADD COLUMN {field} {definition}')
    for table in ('food_revisions','food_nutrients','food_portions','diary_entry_revisions',
                  'diary_snapshot_nutrients','goal_revisions','goal_values','audit_events'):
        for action in ('UPDATE','DELETE'):
            conn.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable history'); END")
    conn.execute('INSERT OR IGNORE INTO schema_migrations(version) VALUES(1)')
    conn.execute('INSERT OR IGNORE INTO schema_migrations(version) VALUES(2)')
    protections(conn)


class Repository:
    """Mixin used by NutritionDatabase; no connection sharing or implicit commits."""
    @atomic
    def create_subject(self, legacy_user_id=None):
        c = self.get_connection()
        if legacy_user_id is None:
            legacy_user_id = c.execute("INSERT INTO users(name) VALUES('Unbound subject')").lastrowid
        subject = uid()
        c.execute("INSERT INTO subjects(id,legacy_user_id,status) VALUES(?,?,'legacy_unbound')", (subject,legacy_user_id))
        return subject

    @atomic
    def configure_identity(self, actor, kind, subject, scopes, enabled=True):
        from .authorization import OPERATIONS
        if not actor or kind not in {'human','technical'} or not set(scopes) <= set(OPERATIONS.values()):
            raise ValueError('Invalid identity configuration')
        c = self.get_connection()
        if kind == 'human':
            row = c.execute('SELECT ha_user_id FROM subjects WHERE id=?',(subject,)).fetchone()
            if row is None or row[0] not in (None,actor):
                raise ValueError('Explicit subject binding conflict')
            # HAGym-parity auto-trust may already have bound this actor to its
            # own deterministic lane (subjects.id == actor). An explicit binding
            # wins: release the auto lane so the UNIQUE ha_user_id is freed.
            c.execute("UPDATE subjects SET ha_user_id=NULL,status='legacy_unbound' WHERE ha_user_id=? AND id!=?",(actor,subject))
            c.execute("UPDATE subjects SET ha_user_id=?,status='bound' WHERE id=?",(actor,subject))
        elif subject is not None:
            raise ValueError('Technical identity cannot own human subject')
        existing = c.execute('SELECT kind,subject_id FROM identities WHERE actor_id=?',(actor,)).fetchone()
        # An auto-trust identity (human, subject_id == actor_id) is a provisional
        # default, not a deliberate choice: explicit configuration may replace it.
        # Any other existing identity still requires a separate reviewed migration.
        if existing and tuple(existing) != (kind,subject) and not (existing[0]=='human' and existing[1]==actor):
            raise ValueError('Identity rebinding requires separate reviewed migration')
        # Full replacement is safe because the guard above only lets this call
        # through when the existing identity is auto-trust shaped (subject_id ==
        # actor_id, the provisional default) or already matches (kind, subject).
        c.execute('INSERT INTO identities VALUES(?,?,?,?) ON CONFLICT(actor_id) DO UPDATE SET kind=excluded.kind,subject_id=excluded.subject_id,enabled=excluded.enabled',(actor,kind,subject,int(enabled)))
        c.execute('DELETE FROM identity_scopes WHERE actor_id=?',(actor,))
        c.executemany('INSERT INTO identity_scopes VALUES(?,?)',[(actor,s) for s in scopes])
        c.execute("INSERT INTO audit_events(subject_id,operation,object_id,result) VALUES(?,'identity:configure',?,'ok')",(subject,actor))

    def identity(self, actor):
        from .authorization import Identity
        c = self.get_connection()
        row = c.execute('SELECT * FROM identities WHERE actor_id=?',(actor,)).fetchone()
        if not row:
            return None
        if row['kind'] == 'human' and not c.execute("SELECT 1 FROM subjects WHERE id=? AND ha_user_id=? AND status='bound'",(row['subject_id'],actor)).fetchone():
            return None
        scopes = frozenset(r[0] for r in c.execute('SELECT scope FROM identity_scopes WHERE actor_id=?',(actor,)))
        return Identity(row['kind'],row['subject_id'],scopes,bool(row['enabled']))

    def _top_up_own_lane(self, c, actor, existing):
        """Add the current standard scopes to an existing identity when it
        is a human's own bound lane provisioned with the core diary/foods
        scopes (i.e. an older standard provisioning, not a custom grant).
        Foreign lanes, technical identities and custom minimal grants are
        never touched."""
        from .authorization import AUTO_TRUST_HUMAN_SCOPES
        if not existing or existing[0] != 'human' or existing[1] is None:
            return False
        if not c.execute("SELECT 1 FROM subjects WHERE id=? AND ha_user_id=? AND status='bound'",
                         (existing[1], actor)).fetchone():
            return False
        scopes = {r[0] for r in c.execute('SELECT scope FROM identity_scopes WHERE actor_id=?', (actor,))}
        if not {'diary:read', 'diary:write', 'foods:read', 'foods:write'} <= scopes:
            return False
        c.executemany('INSERT OR IGNORE INTO identity_scopes VALUES(?,?)',
                      [(actor, s) for s in sorted(AUTO_TRUST_HUMAN_SCOPES)])
        return True

    @atomic
    def top_up_auto_trust_scopes(self, actor):
        """Additive scope top-up for a human's own bound lane (covers
        auto-provisioned lanes where subject_id == actor_id and
        onboarding-bound lanes): new standard scopes (e.g. goals:*)
        become effective on existing lanes without rebinding or removing
        anything. Returns True when a top-up was applied."""
        from .authorization import AUTO_TRUST_HUMAN_SCOPES, OPERATIONS
        if not actor or not AUTO_TRUST_HUMAN_SCOPES <= frozenset(OPERATIONS.values()):
            return False
        c = self.get_connection()
        existing = c.execute('SELECT kind,subject_id FROM identities WHERE actor_id=?',(actor,)).fetchone()
        return self._top_up_own_lane(c, actor, existing)

    @atomic
    def auto_provision_human(self, actor, name):
        """HAGym-parity auto-trust: bind a calling HA user to their own subject.

        Creates the missing identity only; never rebinds, enables or replaces
        an existing one. The subject id IS the caller's HA user id, so every
        trusted human owns exactly one deterministic, unclaimable diary lane.
        """
        from .authorization import AUTO_TRUST_HUMAN_SCOPES, OPERATIONS
        if not actor or not AUTO_TRUST_HUMAN_SCOPES <= frozenset(OPERATIONS.values()):
            raise ValueError('Invalid auto-trust identity')
        c = self.get_connection()
        existing = c.execute('SELECT kind,subject_id FROM identities WHERE actor_id=?',(actor,)).fetchone()
        if existing:
            # Additive scope top-up for the actor's own bound lane (see
            # _top_up_own_lane); never rebinds or replaces the identity.
            self._top_up_own_lane(c, actor, existing)
            return False
        legacy_user_id = c.execute('INSERT INTO users(name) VALUES(?)',(name,)).lastrowid
        c.execute("INSERT INTO subjects(id,ha_user_id,legacy_user_id,status) VALUES(?,?,?,'bound')",
                  (actor, actor, legacy_user_id))
        c.execute("INSERT INTO identities VALUES(?,?,?,1)",(actor,'human',actor))
        c.executemany('INSERT INTO identity_scopes VALUES(?,?)',[(actor,s) for s in sorted(AUTO_TRUST_HUMAN_SCOPES)])
        c.execute("INSERT INTO audit_events(subject_id,operation,object_id,result) VALUES(?,'identity:auto_trust',?,'ok')",
                  (actor,actor))
        return True

    def subject_row(self, subject):
        row = self.get_connection().execute("SELECT legacy_user_id FROM subjects WHERE id=? AND status='bound'",(subject,)).fetchone()
        return row[0] if row else None

    @atomic
    def grant(self, actor, subject, scope, expires_at):
        from .authorization import OPERATIONS
        if scope not in OPERATIONS.values() or expires_at.tzinfo is None:
            raise ValueError('Invalid grant')
        identifier = uid()
        self.get_connection().execute('INSERT INTO access_grants VALUES(?,?,?,?,?,NULL)',
            (identifier,actor,subject,scope,expires_at.astimezone(timezone.utc).isoformat()))
        self.get_connection().execute("INSERT INTO audit_events(subject_id,operation,object_id,result) VALUES(?,'grant:create',?,'ok')",(subject,identifier))
        return identifier

    @atomic
    def revoke(self, grant):
        self.get_connection().execute('UPDATE access_grants SET revoked_at=? WHERE id=?',(datetime.now(timezone.utc).isoformat(),grant))
        self.get_connection().execute("INSERT INTO audit_events(subject_id,operation,object_id,result) SELECT subject_id,'grant:revoke',id,'ok' FROM access_grants WHERE id=?",(grant,))

    def allows(self, actor, subject, scope, now):
        return bool(self.get_connection().execute("SELECT 1 FROM access_grants g JOIN subjects s ON s.id=g.subject_id WHERE g.actor_id=? AND g.subject_id=? AND g.scope=? AND g.revoked_at IS NULL AND g.expires_at>? AND s.status='bound' LIMIT 1",(actor,subject,scope,now.astimezone(timezone.utc).isoformat())).fetchone())

    @atomic
    def create_food(self, owner, name, nutrients, *, visibility='private', provider=None, license=None, provenance='manual', basis=100, unit='g', metadata=None):
        if visibility == 'public_import' and (not provider or not license or not provenance):
            raise ValueError('Public import requires provenance and license')
        food, revision = uid(), uid()
        c = self.get_connection()
        c.execute('INSERT INTO foods(id,owner_subject_id,visibility) VALUES(?,?,?)',(food,owner,visibility))
        self._food_revision(food,revision,1,name,nutrients,basis,unit,provider,license,provenance,metadata)
        return food,revision

    def _food_revision(self, food, revision, version, name, nutrients, basis, unit, provider, license, provenance, metadata=None, basis_status='known'):
        metadata = metadata or {}
        fields = ('external_id','source_revision','source_url','retrieved_at','brand','barcode','image_url','normalization_version')
        if set(metadata) - set(fields):
            raise ValueError('Unknown provenance metadata')
        c = self.get_connection()
        c.execute('INSERT INTO food_revisions(id,food_id,revision,name,basis_scaled,basis_unit,provider,license,provenance,external_id,source_revision,source_url,retrieved_at,brand,barcode,normalization_version,basis_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (revision,food,version,name,scaled(basis,positive=True,maximum='1000000'),unit,provider,license,provenance,
                   *(metadata.get(field,'1' if field=='normalization_version' else None) for field in fields if field!='image_url'),basis_status))
        if metadata.get('image_url'):
            c.execute('INSERT OR REPLACE INTO food_images(revision_id,image_url) VALUES(?,?)',(revision,metadata['image_url']))
        for code, item in nutrients.items():
            value,status,definition,nutrient_unit = item['value'],item['status'],item['definition'],item['unit']
            if (status=='missing' and value is not None) or (status in {'known','estimated'} and value is None):
                raise ValueError('Missing is distinct from numeric zero')
            c.execute('INSERT INTO food_nutrients(food_revision_id,code,unit,definition,value_scaled,status,method,legacy_exact) VALUES(?,?,?,?,?,?,?,?)',(revision,code,nutrient_unit,definition,
                None if value is None else scaled(value),status,item.get('method'),item.get('legacy_exact')))

    @atomic
    def revise_food(self, food, expected_version, name, nutrients, *, portions=None, metadata=None, basis=None, unit=None, category=..., review_codes=()):
        c = self.get_connection()
        old = c.execute('SELECT r.* FROM foods f JOIN food_revisions r ON r.food_id=f.id AND r.revision=f.current_revision WHERE f.id=? AND f.current_revision=?',(food,expected_version)).fetchone()
        if old is None:
            raise ValueError('Version conflict')
        revision=uid()
        self._food_revision(food,revision,expected_version+1,name,nutrients,Decimal(old['basis_scaled'])/1000 if basis is None else basis,old['basis_unit'] if unit is None else unit,old['provider'],old['license'],old['provenance'],{**{field:old[field] for field in ('external_id','source_revision','source_url','retrieved_at','brand','barcode','normalization_version')},**({'image_url':c.execute('SELECT image_url FROM food_images WHERE revision_id=?',(old['id'],)).fetchone()[0]} if c.execute('SELECT 1 FROM food_images WHERE revision_id=?',(old['id'],)).fetchone() else {}),**(metadata or {})},basis_status=old['basis_status'])
        self._copy_portions(old['id'],revision,portions,unit or old['basis_unit'])
        detail=c.execute('SELECT * FROM food_revision_details WHERE revision_id=?',(old['id'],)).fetchone()
        if category is ...:
            c.execute('INSERT INTO food_revision_details SELECT ?,category,origin_food_id,origin_revision_id FROM food_revision_details WHERE revision_id=?',(revision,old['id']))
        else:
            c.execute('INSERT INTO food_revision_details VALUES(?,?,?,?)',(revision,category,detail['origin_food_id'] if detail else None,detail['origin_revision_id'] if detail else None))
        same_basis=(basis is None or scaled(basis,positive=True,maximum='1000000')==old['basis_scaled']) and (unit is None or unit==old['basis_unit'])
        if same_basis:
            c.execute('INSERT INTO basis_confirmations SELECT ?,actor_id,evidence,origin_revision FROM basis_confirmations WHERE revision_id=?',(revision,old['id']))
        if same_basis: self._copy_reviews(old['id'],revision,exclude=review_codes)
        self._carry_personal_portions(old['id'],revision)
        c.execute('UPDATE foods SET current_revision=current_revision+1 WHERE id=? AND current_revision=?',(food,expected_version))
        return revision

    @atomic
    def book_snapshot(self, subject, actor, food_revision, quantity, local_date, *, timezone_name='UTC', occurred_at=None):
        canonical_date(local_date)
        ZoneInfo(timezone_name)
        if occurred_at is not None and datetime.fromisoformat(occurred_at).tzinfo is None:
            raise ValueError('Instant must have timezone offset')
        amount = scaled(quantity,positive=True,maximum='1000000')
        c=self.get_connection()
        food=c.execute('SELECT * FROM food_revisions WHERE id=?',(food_revision,)).fetchone()
        if food is None:
            raise ValueError('Food revision not found')
        header=c.execute('SELECT * FROM foods WHERE id=?',(food['food_id'],)).fetchone()
        shared=c.execute('SELECT 1 FROM food_shares WHERE food_id=? AND subject_id=?',(food['food_id'],subject)).fetchone()
        if header['deleted_at'] is not None or not (header['owner_subject_id']==subject or header['visibility']=='public_import' or (header['visibility']=='shared' and shared)):
            raise ValueError('Food unavailable for subject')
        if not self._basis_trusted(food_revision):
            raise ValueError('Unverified legacy food basis')
        meal,entry,revision=uid(),uid(),uid()
        c.execute("INSERT INTO diary_meals(id,subject_id,local_date,meal_type) VALUES(?,?,?,'snack')",(meal,subject,local_date))
        c.execute('INSERT INTO diary_entries(id,subject_id,meal_id) VALUES(?,?,?)',(entry,subject,meal))
        c.execute('INSERT INTO diary_entry_revisions(id,entry_id,revision,food_revision_id,copied_name,quantity_scaled,basis_scaled,unit,occurred_at,local_date,timezone,time_precision,actor_id,reason) VALUES(?,?,1,?,?,?,?,?,?,?,?,?,?,?)',
            (revision,entry,food_revision,food['name'],amount,food['basis_scaled'],food['basis_unit'],occurred_at,local_date,timezone_name,'instant' if occurred_at else 'date_only',actor,'booking'))
        nutrients=c.execute('SELECT * FROM food_nutrients WHERE food_revision_id=?',(food_revision,)).fetchall()
        statuses=self._review_statuses(food['food_id'],food_revision,{n['code']:n['status'] for n in nutrients})
        for n in nutrients:
            status=statuses[n['code']]
            value = None if n['value_scaled'] is None or status=='legacy_unverified' else int((Decimal(n['value_scaled'])*amount/food['basis_scaled']).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
            c.execute('INSERT INTO diary_snapshot_nutrients VALUES(?,?,?,?,?,?,?,?,?,?)',(revision,n['code'],n['unit'],n['definition'],n['value_scaled'],value,None,status,n['method'],'1'))
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,revision,result) VALUES(?,?,'diary:create',?,1,'ok')",(actor,subject,entry))
        return entry

    @atomic
    def add_goal(self, subject, start, end, values, actor):
        canonical_date(start)
        if end:
            canonical_date(end)
        identifier=uid()
        c=self.get_connection()
        c.execute('INSERT INTO goal_revisions VALUES(?,?,?,?,?,?)',(identifier,subject,start,end,actor,'explicit internal configuration'))
        for metric, item in values.items():
            c.execute('INSERT INTO goal_values VALUES(?,?,?,?,?)',(identifier,metric,item['mode'],
                None if item.get('minimum') is None else scaled(item['minimum']),
                None if item.get('maximum') is None else scaled(item['maximum'])))
        return identifier


    @atomic
    def confirm_food_basis(self, food, expected_version, basis, unit, actor, evidence):
        """Trusted internal human confirmation, never a payload boolean/public API."""
        c=self.get_connection()
        header=c.execute('SELECT * FROM foods WHERE id=? AND current_revision=?',(food,expected_version)).fetchone()
        identity=self.identity(actor)
        if header is None or identity is None or not identity.enabled or identity.kind!='human' or identity.subject!=header['owner_subject_id'] or 'foods:write' not in identity.scopes or not isinstance(evidence,str) or not evidence.strip():
            raise ValueError('Human owner confirmation required')
        old=c.execute('SELECT * FROM food_revisions WHERE food_id=? AND revision=?',(food,expected_version)).fetchone()
        row=dict(old);row.update(id=uid(),revision=expected_version+1,basis_scaled=scaled(basis,positive=True,maximum='1000000'),basis_unit=unit,basis_status='known',created_at=datetime.now(timezone.utc).isoformat())
        c.execute('INSERT INTO food_revisions('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()))
        columns=[r[1] for r in c.execute('PRAGMA table_info(food_nutrients)')]
        same_basis=(row['basis_scaled'],unit)==(old['basis_scaled'],old['basis_unit']) and self._basis_trusted(old['id'])
        expressions=['?' if col=='food_revision_id' else "CASE WHEN status='missing' THEN 'missing' ELSE 'legacy_unverified' END" if col=='status' and not same_basis else col for col in columns]
        c.execute('INSERT INTO food_nutrients('+','.join(columns)+') SELECT '+','.join(expressions)+' FROM food_nutrients WHERE food_revision_id=?',(row['id'],old['id']))
        if same_basis: self._copy_reviews(old['id'],row['id'])
        self._copy_portions(old['id'],row['id'],None,unit)
        c.execute('INSERT INTO food_revision_details SELECT ?,category,origin_food_id,origin_revision_id FROM food_revision_details WHERE revision_id=?',(row['id'],old['id']))
        self._carry_personal_portions(old['id'],row['id'])
        c.execute('INSERT INTO basis_confirmations VALUES(?,?,?,?)',(row['id'],actor,evidence,row['id']))
        c.execute('UPDATE foods SET current_revision=? WHERE id=?',(expected_version+1,food))
        c.execute("INSERT INTO audit_events(actor_id,subject_id,operation,object_id,result) VALUES(?,?,'food:basis_confirm',?,'ok')",(actor,identity.subject,row['id']))
        return row['id']
