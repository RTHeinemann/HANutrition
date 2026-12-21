CREATE TABLE access_grants(
 id TEXT PRIMARY KEY, actor_id TEXT NOT NULL REFERENCES identities(actor_id), subject_id TEXT NOT NULL REFERENCES subjects(id),
 scope TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT);
CREATE TABLE audit_events(
 id INTEGER PRIMARY KEY, actor_id TEXT, subject_id TEXT REFERENCES subjects(id), operation TEXT NOT NULL,
 object_id TEXT, revision INTEGER, request_id TEXT, result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE basis_confirmations(revision_id TEXT PRIMARY KEY REFERENCES food_revisions(id), actor_id TEXT NOT NULL, evidence TEXT NOT NULL, origin_revision TEXT NOT NULL REFERENCES food_revisions(id));
CREATE TABLE command_receipts(
 actor_id TEXT NOT NULL, operation TEXT NOT NULL, idempotency_key TEXT NOT NULL,
 canonical_request_id TEXT NOT NULL, result_reference TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(actor_id,operation,idempotency_key));
CREATE TABLE confirmation_proposals(
 id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, subject_id TEXT NOT NULL REFERENCES subjects(id), operation TEXT NOT NULL,
 expected_version INTEGER NOT NULL, immutable_payload TEXT NOT NULL, expires_at TEXT NOT NULL,
 confirmed_by TEXT, consumed_at TEXT);
CREATE TABLE day_status(
 subject_id TEXT REFERENCES subjects(id), local_date TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('unknown','partial','complete','fasted')),
 actor_id TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(subject_id,local_date));
CREATE TABLE diary_entries(
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES subjects(id), meal_id TEXT NOT NULL,
 current_revision INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1,
 deleted_at TEXT, legacy_entry_id INTEGER UNIQUE REFERENCES food_entries(id),
 FOREIGN KEY(meal_id,subject_id) REFERENCES diary_meals(id,subject_id));
CREATE TABLE diary_entry_revisions(
 id TEXT PRIMARY KEY, entry_id TEXT NOT NULL REFERENCES diary_entries(id), revision INTEGER NOT NULL CHECK(revision>0),
 food_revision_id TEXT REFERENCES food_revisions(id), copied_name TEXT NOT NULL,
 quantity_scaled INTEGER CHECK(quantity_scaled IS NULL OR (typeof(quantity_scaled)='integer' AND quantity_scaled>0 AND quantity_scaled<=1000000000)),
 quantity_legacy TEXT, basis_scaled INTEGER, unit TEXT NOT NULL,
 occurred_at TEXT, local_date TEXT NOT NULL, timezone TEXT, time_precision TEXT NOT NULL CHECK(time_precision IN ('date_only','instant')),
 actor_id TEXT, reason TEXT NOT NULL, copied_notes TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK((time_precision='date_only' AND occurred_at IS NULL) OR (time_precision='instant' AND occurred_at IS NOT NULL AND timezone IS NOT NULL)),
 UNIQUE(entry_id,revision));
CREATE TABLE diary_meals(
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES subjects(id), local_date TEXT NOT NULL,
 meal_type TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, deleted_at TEXT,
 legacy_meal_id INTEGER UNIQUE REFERENCES meals(id), UNIQUE(id,subject_id));
CREATE TABLE diary_snapshot_nutrients(
 entry_revision_id TEXT NOT NULL REFERENCES diary_entry_revisions(id), code TEXT NOT NULL, unit TEXT NOT NULL, definition TEXT NOT NULL,
 basis_scaled INTEGER, consumed_scaled INTEGER CHECK(consumed_scaled IS NULL OR (typeof(consumed_scaled)='integer' AND consumed_scaled>=0 AND consumed_scaled<=1000000000000)),
 consumed_exact TEXT, status TEXT NOT NULL CHECK(status IN ('known','missing','estimated','legacy_unverified')),
 method TEXT, calculation_version TEXT NOT NULL,
 CHECK(status!='missing' OR (consumed_scaled IS NULL AND consumed_exact IS NULL)),
 CHECK(status NOT IN ('known','estimated') OR consumed_scaled IS NOT NULL),
 CHECK(status!='estimated' OR method IS NOT NULL), PRIMARY KEY(entry_revision_id,code));
CREATE TABLE food_db (
                name TEXT PRIMARY KEY,
                calories REAL NOT NULL,
                protein REAL NOT NULL,
                carbs REAL NOT NULL,
                fat REAL NOT NULL,
                serving_g REAL,
                serving_unit TEXT DEFAULT 'g'
            );
CREATE TABLE food_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meal_id INTEGER NOT NULL,
                food_name TEXT NOT NULL,
                calories REAL NOT NULL,
                protein REAL NOT NULL,
                carbs REAL NOT NULL,
                fat REAL NOT NULL,
                serving_g REAL,
                serving_unit TEXT DEFAULT 'g',
                quantity REAL DEFAULT 1,
                FOREIGN KEY (meal_id) REFERENCES meals(id)
            );
CREATE TABLE food_nutrients(
 food_revision_id TEXT REFERENCES food_revisions(id), code TEXT NOT NULL, unit TEXT NOT NULL, definition TEXT NOT NULL,
 value_scaled INTEGER CHECK(value_scaled IS NULL OR (typeof(value_scaled)='integer' AND value_scaled>=0 AND value_scaled<=1000000000000)),
 status TEXT NOT NULL CHECK(status IN ('known','missing','estimated','legacy_unverified')), method TEXT, legacy_exact TEXT,
 CHECK((status='missing' AND value_scaled IS NULL) OR status!='missing'),
 CHECK(status NOT IN ('known','estimated') OR value_scaled IS NOT NULL),
 CHECK(status!='estimated' OR method IS NOT NULL), PRIMARY KEY(food_revision_id,code));
CREATE TABLE food_portions(
 id TEXT PRIMARY KEY, food_revision_id TEXT NOT NULL REFERENCES food_revisions(id), label TEXT NOT NULL,
 mass_scaled INTEGER NOT NULL CHECK(typeof(mass_scaled)='integer' AND mass_scaled>0 AND mass_scaled<=1000000000),
 unit TEXT NOT NULL CHECK(unit IN ('g','ml')), conversion_source TEXT NOT NULL);
CREATE TABLE food_revisions(
 id TEXT PRIMARY KEY, food_id TEXT NOT NULL REFERENCES foods(id), revision INTEGER NOT NULL CHECK(revision>0),
 name TEXT NOT NULL, basis_scaled INTEGER NOT NULL CHECK(typeof(basis_scaled)='integer' AND basis_scaled>0 AND basis_scaled<=1000000000),
 basis_unit TEXT NOT NULL CHECK(basis_unit IN ('g','ml')), basis_status TEXT NOT NULL DEFAULT 'known' CHECK(basis_status IN ('known','legacy_unverified')), provider TEXT, external_id TEXT,
 source_revision TEXT, source_url TEXT, license TEXT, provenance TEXT NOT NULL,
 brand TEXT, barcode TEXT, normalization_version TEXT NOT NULL DEFAULT '1',
 retrieved_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(food_id,revision));
CREATE TABLE food_shares(food_id TEXT REFERENCES foods(id), subject_id TEXT REFERENCES subjects(id), PRIMARY KEY(food_id,subject_id));
CREATE TABLE foods(
 id TEXT PRIMARY KEY, owner_subject_id TEXT REFERENCES subjects(id),
 visibility TEXT NOT NULL CHECK(visibility IN ('private','shared','public_import')),
 current_revision INTEGER NOT NULL DEFAULT 1, deleted_at TEXT,
 CHECK((visibility='public_import' AND owner_subject_id IS NULL) OR (visibility!='public_import' AND owner_subject_id IS NOT NULL)));
CREATE TABLE goal_revisions(
 id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES subjects(id), valid_from TEXT NOT NULL, valid_until TEXT,
 actor_id TEXT, reason TEXT NOT NULL, CHECK(valid_until IS NULL OR valid_until>valid_from), UNIQUE(subject_id,valid_from));
CREATE TABLE goal_values(
 goal_revision_id TEXT REFERENCES goal_revisions(id), metric TEXT NOT NULL,
 mode TEXT NOT NULL CHECK(mode IN ('minimum','maximum','range','target')),
 minimum_scaled INTEGER, maximum_scaled INTEGER,
 CHECK(minimum_scaled IS NULL OR (typeof(minimum_scaled)='integer' AND minimum_scaled>=0 AND minimum_scaled<=1000000000000)),
 CHECK(maximum_scaled IS NULL OR (typeof(maximum_scaled)='integer' AND maximum_scaled>=0 AND maximum_scaled<=1000000000000)),
 CHECK(mode NOT IN ('minimum','target','range') OR minimum_scaled IS NOT NULL),
 CHECK(mode NOT IN ('maximum','range') OR maximum_scaled IS NOT NULL),
 CHECK(minimum_scaled IS NULL OR maximum_scaled IS NULL OR minimum_scaled<=maximum_scaled), PRIMARY KEY(goal_revision_id,metric));
CREATE TABLE identities(
 actor_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('human','technical')),
 subject_id TEXT REFERENCES subjects(id), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
 CHECK((kind='human' AND subject_id IS NOT NULL) OR (kind='technical' AND subject_id IS NULL)));
CREATE TABLE identity_scopes(actor_id TEXT REFERENCES identities(actor_id), scope TEXT NOT NULL, PRIMARY KEY(actor_id,scope));
CREATE TABLE legacy_evidence(
 id INTEGER PRIMARY KEY, source_table TEXT NOT NULL, source_key TEXT NOT NULL,
 field TEXT NOT NULL, original_value TEXT, issue TEXT NOT NULL);
CREATE TABLE legacy_food_links(legacy_name TEXT PRIMARY KEY, food_id TEXT NOT NULL UNIQUE REFERENCES foods(id));
CREATE TABLE meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                meal_type TEXT NOT NULL,
                meal_date TEXT NOT NULL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
CREATE TABLE migration_reports(version INTEGER PRIMARY KEY, report_json TEXT NOT NULL);
CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE subjects(
 id TEXT PRIMARY KEY, ha_user_id TEXT UNIQUE, legacy_user_id INTEGER UNIQUE REFERENCES users(id),
 status TEXT NOT NULL CHECK(status IN ('bound','legacy_unbound','disabled')),
 CHECK(status!='bound' OR ha_user_id IS NOT NULL));
CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE,
                goal_calories REAL DEFAULT 2500,
                goal_protein REAL DEFAULT 200,
                goal_carbs REAL DEFAULT 300,
                goal_fat REAL DEFAULT 70,
                active INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
CREATE INDEX diary_meals_owner_date ON diary_meals(subject_id,local_date);
CREATE INDEX grants_actor_subject ON access_grants(actor_id,subject_id,scope);
CREATE INDEX idx_food_entries_meal
            ON food_entries(meal_id)
        ;
CREATE INDEX idx_meals_user_date
            ON meals(user_id, meal_date)
        ;
CREATE TRIGGER canonical_day_status_INSERT BEFORE INSERT ON day_status WHEN (NEW.local_date IS NOT NULL AND (length(NEW.local_date)!=10 OR substr(NEW.local_date,1,4)='0000' OR NEW.local_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.local_date,'+0 days') IS NULL OR date(NEW.local_date,'+0 days')!=NEW.local_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_day_status_UPDATE BEFORE UPDATE ON day_status WHEN (NEW.local_date IS NOT NULL AND (length(NEW.local_date)!=10 OR substr(NEW.local_date,1,4)='0000' OR NEW.local_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.local_date,'+0 days') IS NULL OR date(NEW.local_date,'+0 days')!=NEW.local_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_diary_entry_revisions_INSERT BEFORE INSERT ON diary_entry_revisions WHEN (NEW.local_date IS NOT NULL AND (length(NEW.local_date)!=10 OR substr(NEW.local_date,1,4)='0000' OR NEW.local_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.local_date,'+0 days') IS NULL OR date(NEW.local_date,'+0 days')!=NEW.local_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_diary_entry_revisions_UPDATE BEFORE UPDATE ON diary_entry_revisions WHEN (NEW.local_date IS NOT NULL AND (length(NEW.local_date)!=10 OR substr(NEW.local_date,1,4)='0000' OR NEW.local_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.local_date,'+0 days') IS NULL OR date(NEW.local_date,'+0 days')!=NEW.local_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_diary_meals_INSERT BEFORE INSERT ON diary_meals WHEN (NEW.local_date IS NOT NULL AND (length(NEW.local_date)!=10 OR substr(NEW.local_date,1,4)='0000' OR NEW.local_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.local_date,'+0 days') IS NULL OR date(NEW.local_date,'+0 days')!=NEW.local_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_diary_meals_UPDATE BEFORE UPDATE ON diary_meals WHEN (NEW.local_date IS NOT NULL AND (length(NEW.local_date)!=10 OR substr(NEW.local_date,1,4)='0000' OR NEW.local_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.local_date,'+0 days') IS NULL OR date(NEW.local_date,'+0 days')!=NEW.local_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_goal_revisions_INSERT BEFORE INSERT ON goal_revisions WHEN (NEW.valid_from IS NOT NULL AND (length(NEW.valid_from)!=10 OR substr(NEW.valid_from,1,4)='0000' OR NEW.valid_from NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.valid_from,'+0 days') IS NULL OR date(NEW.valid_from,'+0 days')!=NEW.valid_from)) OR (NEW.valid_until IS NOT NULL AND (length(NEW.valid_until)!=10 OR substr(NEW.valid_until,1,4)='0000' OR NEW.valid_until NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.valid_until,'+0 days') IS NULL OR date(NEW.valid_until,'+0 days')!=NEW.valid_until)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_goal_revisions_UPDATE BEFORE UPDATE ON goal_revisions WHEN (NEW.valid_from IS NOT NULL AND (length(NEW.valid_from)!=10 OR substr(NEW.valid_from,1,4)='0000' OR NEW.valid_from NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.valid_from,'+0 days') IS NULL OR date(NEW.valid_from,'+0 days')!=NEW.valid_from)) OR (NEW.valid_until IS NOT NULL AND (length(NEW.valid_until)!=10 OR substr(NEW.valid_until,1,4)='0000' OR NEW.valid_until NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.valid_until,'+0 days') IS NULL OR date(NEW.valid_until,'+0 days')!=NEW.valid_until)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_meals_INSERT BEFORE INSERT ON meals WHEN (NEW.meal_date IS NOT NULL AND (length(NEW.meal_date)!=10 OR substr(NEW.meal_date,1,4)='0000' OR NEW.meal_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.meal_date,'+0 days') IS NULL OR date(NEW.meal_date,'+0 days')!=NEW.meal_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER canonical_meals_UPDATE BEFORE UPDATE ON meals WHEN (NEW.meal_date IS NOT NULL AND (length(NEW.meal_date)!=10 OR substr(NEW.meal_date,1,4)='0000' OR NEW.meal_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' OR date(NEW.meal_date,'+0 days') IS NULL OR date(NEW.meal_date,'+0 days')!=NEW.meal_date)) BEGIN SELECT RAISE(ABORT,'noncanonical local date'); END;
CREATE TRIGGER goals_no_overlap BEFORE INSERT ON goal_revisions BEGIN
 SELECT CASE WHEN EXISTS(SELECT 1 FROM goal_revisions g WHERE g.subject_id=NEW.subject_id
 AND (g.valid_until IS NULL OR NEW.valid_from<g.valid_until)
 AND (NEW.valid_until IS NULL OR g.valid_from<NEW.valid_until)) THEN RAISE(ABORT,'overlapping goals') END;
END;
CREATE TRIGGER immutable_audit_events_DELETE BEFORE DELETE ON audit_events BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_audit_events_INSERT BEFORE INSERT ON audit_events WHEN EXISTS(SELECT 1 FROM audit_events old WHERE old.id=NEW.id) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_audit_events_UPDATE BEFORE UPDATE ON audit_events BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_basis_confirmations_DELETE BEFORE DELETE ON basis_confirmations BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_basis_confirmations_INSERT BEFORE INSERT ON basis_confirmations WHEN EXISTS(SELECT 1 FROM basis_confirmations old WHERE old.revision_id=NEW.revision_id) OR EXISTS(SELECT 1 FROM basis_confirmations old WHERE old.revision_id=NEW.revision_id) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_basis_confirmations_UPDATE BEFORE UPDATE ON basis_confirmations BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_diary_entry_revisions_DELETE BEFORE DELETE ON diary_entry_revisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_diary_entry_revisions_INSERT BEFORE INSERT ON diary_entry_revisions WHEN EXISTS(SELECT 1 FROM diary_entry_revisions old WHERE old.id=NEW.id) OR EXISTS(SELECT 1 FROM diary_entry_revisions old WHERE old.entry_id=NEW.entry_id AND old.revision=NEW.revision) OR EXISTS(SELECT 1 FROM diary_entry_revisions old WHERE old.id=NEW.id) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_diary_entry_revisions_UPDATE BEFORE UPDATE ON diary_entry_revisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_diary_snapshot_nutrients_DELETE BEFORE DELETE ON diary_snapshot_nutrients BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_diary_snapshot_nutrients_INSERT BEFORE INSERT ON diary_snapshot_nutrients WHEN EXISTS(SELECT 1 FROM diary_snapshot_nutrients old WHERE old.entry_revision_id=NEW.entry_revision_id AND old.code=NEW.code) OR EXISTS(SELECT 1 FROM diary_snapshot_nutrients old WHERE old.entry_revision_id=NEW.entry_revision_id AND old.code=NEW.code) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_diary_snapshot_nutrients_UPDATE BEFORE UPDATE ON diary_snapshot_nutrients BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_food_nutrients_DELETE BEFORE DELETE ON food_nutrients BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_food_nutrients_INSERT BEFORE INSERT ON food_nutrients WHEN EXISTS(SELECT 1 FROM food_nutrients old WHERE old.food_revision_id=NEW.food_revision_id AND old.code=NEW.code) OR EXISTS(SELECT 1 FROM food_nutrients old WHERE old.food_revision_id=NEW.food_revision_id AND old.code=NEW.code) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_food_nutrients_UPDATE BEFORE UPDATE ON food_nutrients BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_food_portions_DELETE BEFORE DELETE ON food_portions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_food_portions_INSERT BEFORE INSERT ON food_portions WHEN EXISTS(SELECT 1 FROM food_portions old WHERE old.id=NEW.id) OR EXISTS(SELECT 1 FROM food_portions old WHERE old.id=NEW.id) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_food_portions_UPDATE BEFORE UPDATE ON food_portions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_food_revisions_DELETE BEFORE DELETE ON food_revisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_food_revisions_INSERT BEFORE INSERT ON food_revisions WHEN EXISTS(SELECT 1 FROM food_revisions old WHERE old.id=NEW.id) OR EXISTS(SELECT 1 FROM food_revisions old WHERE old.food_id=NEW.food_id AND old.revision=NEW.revision) OR EXISTS(SELECT 1 FROM food_revisions old WHERE old.id=NEW.id) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_food_revisions_UPDATE BEFORE UPDATE ON food_revisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_goal_revisions_DELETE BEFORE DELETE ON goal_revisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_goal_revisions_INSERT BEFORE INSERT ON goal_revisions WHEN EXISTS(SELECT 1 FROM goal_revisions old WHERE old.id=NEW.id) OR EXISTS(SELECT 1 FROM goal_revisions old WHERE old.subject_id=NEW.subject_id AND old.valid_from=NEW.valid_from) OR EXISTS(SELECT 1 FROM goal_revisions old WHERE old.id=NEW.id) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_goal_revisions_UPDATE BEFORE UPDATE ON goal_revisions BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_goal_values_DELETE BEFORE DELETE ON goal_values BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER immutable_goal_values_INSERT BEFORE INSERT ON goal_values WHEN EXISTS(SELECT 1 FROM goal_values old WHERE old.goal_revision_id=NEW.goal_revision_id AND old.metric=NEW.metric) OR EXISTS(SELECT 1 FROM goal_values old WHERE old.goal_revision_id=NEW.goal_revision_id AND old.metric=NEW.metric) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER immutable_goal_values_UPDATE BEFORE UPDATE ON goal_values BEGIN SELECT RAISE(ABORT,'immutable history'); END;
