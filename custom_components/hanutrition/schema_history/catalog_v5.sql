CREATE TABLE IF NOT EXISTS food_revision_details(
 revision_id TEXT PRIMARY KEY REFERENCES food_revisions(id), category TEXT,
 origin_food_id TEXT REFERENCES foods(id), origin_revision_id TEXT REFERENCES food_revisions(id));
CREATE TABLE IF NOT EXISTS food_preferences(
 subject_id TEXT REFERENCES subjects(id), food_id TEXT REFERENCES foods(id),
 favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN (0,1)), aliases_json TEXT NOT NULL DEFAULT '[]',
 portions_json TEXT NOT NULL DEFAULT '[]', PRIMARY KEY(subject_id,food_id));
CREATE TABLE IF NOT EXISTS nutrient_reviews(
 revision_id TEXT REFERENCES food_revisions(id), code TEXT NOT NULL, actor_id TEXT NOT NULL,
 evidence TEXT NOT NULL, PRIMARY KEY(revision_id,code));
CREATE TRIGGER IF NOT EXISTS immutable_food_revision_details_UPDATE BEFORE UPDATE ON food_revision_details BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER IF NOT EXISTS immutable_food_revision_details_DELETE BEFORE DELETE ON food_revision_details BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER IF NOT EXISTS immutable_nutrient_reviews_UPDATE BEFORE UPDATE ON nutrient_reviews BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TRIGGER IF NOT EXISTS immutable_nutrient_reviews_DELETE BEFORE DELETE ON nutrient_reviews BEGIN SELECT RAISE(ABORT,'immutable history'); END;
CREATE TABLE IF NOT EXISTS food_copy_permissions(
 food_id TEXT REFERENCES foods(id), subject_id TEXT REFERENCES subjects(id), PRIMARY KEY(food_id,subject_id));
CREATE TRIGGER IF NOT EXISTS immutable_food_revision_details_INSERT BEFORE INSERT ON food_revision_details WHEN EXISTS(SELECT 1 FROM food_revision_details old WHERE old.revision_id=NEW.revision_id) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
CREATE TRIGGER IF NOT EXISTS immutable_nutrient_reviews_INSERT BEFORE INSERT ON nutrient_reviews WHEN EXISTS(SELECT 1 FROM nutrient_reviews old WHERE old.revision_id=NEW.revision_id AND old.code=NEW.code) BEGIN SELECT RAISE(ABORT,'immutable history conflict'); END;
