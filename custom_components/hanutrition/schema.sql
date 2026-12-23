CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS subjects(
 id TEXT PRIMARY KEY, ha_user_id TEXT UNIQUE, legacy_user_id INTEGER UNIQUE REFERENCES users(id),
 status TEXT NOT NULL CHECK(status IN ('bound','legacy_unbound','disabled')),
 CHECK(status!='bound' OR ha_user_id IS NOT NULL));
CREATE TABLE IF NOT EXISTS identities(
 actor_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('human','technical')),
 subject_id TEXT REFERENCES subjects(id), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
 CHECK((kind='human' AND subject_id IS NOT NULL) OR (kind='technical' AND subject_id IS NULL)));
CREATE TABLE IF NOT EXISTS identity_scopes(actor_id TEXT REFERENCES identities(actor_id), scope TEXT NOT NULL, PRIMARY KEY(actor_id,scope));
CREATE TABLE IF NOT EXISTS access_grants(
 id TEXT PRIMARY KEY, actor_id TEXT NOT NULL REFERENCES identities(actor_id), subject_id TEXT NOT NULL REFERENCES subjects(id),
 scope TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT);
CREATE INDEX IF NOT EXISTS grants_actor_subject ON access_grants(actor_id,subject_id,scope);
CREATE TABLE IF NOT EXISTS foods(
 id TEXT PRIMARY KEY, owner_subject_id TEXT REFERENCES subjects(id),
 visibility TEXT NOT NULL CHECK(visibility IN ('private','shared','public_import')),
 current_revision INTEGER NOT NULL DEFAULT 1, deleted_at TEXT,
 CHECK((visibility='public_import' AND owner_subject_id IS NULL) OR (visibility!='public_import' AND owner_subject_id IS NOT NULL)));
CREATE TABLE IF NOT EXISTS food_shares(food_id TEXT REFERENCES foods(id), subject_id TEXT REFERENCES subjects(id), PRIMARY KEY(food_id,subject_id));
CREATE TABLE IF NOT EXISTS food_revisions(
 id TEXT PRIMARY KEY, food_id TEXT NOT NULL REFERENCES foods(id), revision INTEGER NOT NULL CHECK(revision>0),
 name TEXT NOT NULL, basis_scaled INTEGER NOT NULL CHECK(typeof(basis_scaled)='integer' AND basis_scaled>0 AND basis_scaled<=1000000000),
 basis_unit TEXT NOT NULL CHECK(basis_unit IN ('g','ml')), basis_status TEXT NOT NULL DEFAULT 'known' CHECK(basis_status IN ('known','legacy_unverified')), provider TEXT, external_id TEXT,
 source_revision TEXT, source_url TEXT, license TEXT, provenance TEXT NOT NULL,
 brand TEXT, barcode TEXT, normalization_version TEXT NOT NULL DEFAULT '1',
 retrieved_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(food_id,revision));
CREATE TABLE IF NOT EXISTS food_images(
 revision_id TEXT PRIMARY KEY REFERENCES food_revisions(id), image_url TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS food_nutrients(
 food_revision_id TEXT REFERENCES food_revisions(id), code TEXT NOT NULL, unit TEXT NOT NULL, definition TEXT NOT NULL,
 value_scaled INTEGER CHECK(value_scaled IS NULL OR (typeof(value_scaled)='integer' AND value_scaled>=0 AND value_scaled<=1000000000000)),
 status TEXT NOT NULL CHECK(status IN ('known','missing','estimated','legacy_unverified')), method TEXT, legacy_exact TEXT,
 CHECK((status='missing' AND value_scaled IS NULL) OR status!='missing'),
 CHECK(status NOT IN ('known','estimated') OR value_scaled IS NOT NULL),
 CHECK(status!='estimated' OR method IS NOT NULL), PRIMARY KEY(food_revision_id,code));
CREATE TABLE IF NOT EXISTS food_portions(
 id TEXT PRIMARY KEY, food_revision_id TEXT NOT NULL REFERENCES food_revisions(id), label TEXT NOT NULL,
 mass_scaled INTEGER NOT NULL CHECK(typeof(mass_scaled)='integer' AND mass_scaled>0 AND mass_scaled<=1000000000),
 unit TEXT NOT NULL CHECK(unit IN ('g','ml')), conversion_source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS diary_meals(
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES subjects(id), local_date TEXT NOT NULL,
 meal_type TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, deleted_at TEXT,
 legacy_meal_id INTEGER UNIQUE REFERENCES meals(id), UNIQUE(id,subject_id));
CREATE INDEX IF NOT EXISTS diary_meals_owner_date ON diary_meals(subject_id,local_date);
CREATE TABLE IF NOT EXISTS diary_entries(
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES subjects(id), meal_id TEXT NOT NULL,
 current_revision INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1,
 deleted_at TEXT, legacy_entry_id INTEGER UNIQUE REFERENCES food_entries(id),
 FOREIGN KEY(meal_id,subject_id) REFERENCES diary_meals(id,subject_id));
CREATE TABLE IF NOT EXISTS diary_entry_revisions(
 id TEXT PRIMARY KEY, entry_id TEXT NOT NULL REFERENCES diary_entries(id), revision INTEGER NOT NULL CHECK(revision>0),
 food_revision_id TEXT REFERENCES food_revisions(id), copied_name TEXT NOT NULL,
 quantity_scaled INTEGER CHECK(quantity_scaled IS NULL OR (typeof(quantity_scaled)='integer' AND quantity_scaled>0 AND quantity_scaled<=1000000000)),
 quantity_legacy TEXT, basis_scaled INTEGER, unit TEXT NOT NULL,
 occurred_at TEXT, local_date TEXT NOT NULL, timezone TEXT, time_precision TEXT NOT NULL CHECK(time_precision IN ('date_only','instant')),
 actor_id TEXT, reason TEXT NOT NULL, copied_notes TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK((time_precision='date_only' AND occurred_at IS NULL) OR (time_precision='instant' AND occurred_at IS NOT NULL AND timezone IS NOT NULL)),
 UNIQUE(entry_id,revision));
CREATE TABLE IF NOT EXISTS diary_snapshot_nutrients(
 entry_revision_id TEXT NOT NULL REFERENCES diary_entry_revisions(id), code TEXT NOT NULL, unit TEXT NOT NULL, definition TEXT NOT NULL,
 basis_scaled INTEGER, consumed_scaled INTEGER CHECK(consumed_scaled IS NULL OR (typeof(consumed_scaled)='integer' AND consumed_scaled>=0 AND consumed_scaled<=1000000000000)),
 consumed_exact TEXT, status TEXT NOT NULL CHECK(status IN ('known','missing','estimated','legacy_unverified')),
 method TEXT, calculation_version TEXT NOT NULL,
 CHECK(status!='missing' OR (consumed_scaled IS NULL AND consumed_exact IS NULL)),
 CHECK(status NOT IN ('known','estimated') OR consumed_scaled IS NOT NULL),
 CHECK(status!='estimated' OR method IS NOT NULL), PRIMARY KEY(entry_revision_id,code));
CREATE TABLE IF NOT EXISTS goal_revisions(
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES subjects(id), valid_from TEXT NOT NULL, valid_until TEXT,
 actor_id TEXT, reason TEXT NOT NULL, CHECK(valid_until IS NULL OR valid_until>valid_from), UNIQUE(subject_id,valid_from));
CREATE TRIGGER IF NOT EXISTS goals_no_overlap BEFORE INSERT ON goal_revisions BEGIN
 SELECT CASE WHEN EXISTS(SELECT 1 FROM goal_revisions g WHERE g.subject_id=NEW.subject_id
 AND (g.valid_until IS NULL OR NEW.valid_from<g.valid_until)
 AND (NEW.valid_until IS NULL OR g.valid_from<NEW.valid_until)) THEN RAISE(ABORT,'overlapping goals') END;
END;
CREATE TABLE IF NOT EXISTS goal_values(
 goal_revision_id TEXT REFERENCES goal_revisions(id), metric TEXT NOT NULL,
 mode TEXT NOT NULL CHECK(mode IN ('minimum','maximum','range','target')),
 minimum_scaled INTEGER, maximum_scaled INTEGER,
 CHECK(minimum_scaled IS NULL OR (typeof(minimum_scaled)='integer' AND minimum_scaled>=0 AND minimum_scaled<=1000000000000)),
 CHECK(maximum_scaled IS NULL OR (typeof(maximum_scaled)='integer' AND maximum_scaled>=0 AND maximum_scaled<=1000000000000)),
 CHECK(mode NOT IN ('minimum','target','range') OR minimum_scaled IS NOT NULL),
 CHECK(mode NOT IN ('maximum','range') OR maximum_scaled IS NOT NULL),
 CHECK(minimum_scaled IS NULL OR maximum_scaled IS NULL OR minimum_scaled<=maximum_scaled), PRIMARY KEY(goal_revision_id,metric));
CREATE TABLE IF NOT EXISTS day_status(
 subject_id TEXT REFERENCES subjects(id), local_date TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('unknown','partial','complete','fasted')),
 actor_id TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(subject_id,local_date));
CREATE TABLE IF NOT EXISTS command_receipts(
 actor_id TEXT NOT NULL, operation TEXT NOT NULL, idempotency_key TEXT NOT NULL,
 canonical_request_id TEXT NOT NULL, result_reference TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(actor_id,operation,idempotency_key));
CREATE TABLE IF NOT EXISTS confirmation_proposals(
 id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, subject_id TEXT NOT NULL REFERENCES subjects(id), operation TEXT NOT NULL,
 expected_version INTEGER NOT NULL, immutable_payload TEXT NOT NULL, expires_at TEXT NOT NULL,
 confirmed_by TEXT, consumed_at TEXT);
CREATE TABLE IF NOT EXISTS audit_events(
 id INTEGER PRIMARY KEY, actor_id TEXT, subject_id TEXT REFERENCES subjects(id), operation TEXT NOT NULL,
 object_id TEXT, revision INTEGER, request_id TEXT, result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS legacy_evidence(
 id INTEGER PRIMARY KEY, source_table TEXT NOT NULL, source_key TEXT NOT NULL,
 field TEXT NOT NULL, original_value TEXT, issue TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_food_links(legacy_name TEXT PRIMARY KEY, food_id TEXT NOT NULL UNIQUE REFERENCES foods(id));
CREATE TABLE IF NOT EXISTS migration_reports(version INTEGER PRIMARY KEY, report_json TEXT NOT NULL);
