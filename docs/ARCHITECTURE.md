# P1 Architekturvertrag

Verbindliche Entscheidungen: [ADRs](adr/README.md), Freigabe Lucas 21.12.2026.
Historischer P1.1-Zielvertrag. P1.3 implementiert das Persistenzmodell; tatsächliches Schema, Abweichungen und ER-Diagramm: [P1.3](P1_3.md).

## Verantwortungsgrenzen
- HA-Adapter: Authentifizierungskontext, Schema-Prüfung, Übersetzung von Fehlern.
- Zentrale Autorisierung: Actor × Subject × Operation, deny by default.
- Anwendungsdienste: Lebensmittel, Tagebuch, Ziele, Auswertung/Qualität.
- Fachmodell: Mengen, Nährstoffdefinitionen, Revisionen, Zeiträume.
- SQLite-Repositories: besitzergebundene Abfragen, Transaktionen, Migrationen.
- Provider: optionale Such-/Abrufadapter, validierte Importkandidaten, niemals Buchungen.

Kein aktueller Benutzer als globaler Sicherheitszustand. Jeder Request erhält
seinen eigenen Kontext. Autorisierung gilt ebenfalls für Listen, Cursor, Exporte,
Fehlermeldungen, Events und Legacy-Actions. Andere Benutzerobjekte dürfen auch
nicht über unterschiedliche Fehlermeldungen ausgeforscht werden.

## Ziel-Datenmodell (kein DDL/Migrationscode in P1.1)
- subjects(id, ha_user_id UNIQUE nullable, status): gebunden oder legacy_unbound.
- foods(id, owner_subject_id nullable, visibility, current_revision, deleted_at):
  öffentliche importierte Lebensmittel gemeinsamer Katalog; eigene Lebensmittel mit Besitzer.
- food_revisions(id, food_id, revision UNIQUE pro food, name, brand, barcode,
  basis_quantity, basis_unit, provider, external_id, source_revision,
  source_url, retrieved_at, license, attribution, normalization_version).
- food_nutrients(food_revision_id, nutrient_code, value nullable, unit, status,
  definition, method): Eindeutigkeit pro Revision/Nährstoffdefinition.
- food_portions(id, food_revision_id, label, quantity, unit, conversion_source).
- meals(id, subject_id, local_date, meal_type, notes, version, deleted_at).
- diary_entries(id, subject_id, meal_id, current_revision, version, deleted_at).
- diary_entry_revisions(id, entry_id, revision, food_revision_id nullable,
  copied_name, quantity, unit, basis, occurred_at nullable, local_date,
  timezone, time_precision, actor_id, reason, created_at).
- diary_snapshot_nutrients(entry_revision_id, nutrient_code, copied_basis_value,
  consumed_value nullable, unit, status, definition, source, calculation_version).
- goal_revisions(id, subject_id, valid_from, valid_until, actor_id, reason),
  goal_values(goal_revision_id, metric, mode, minimum, maximum, unit).
- day_status(subject_id, local_date, status, actor_id, updated_at).
- access_grants(actor_ha_user_id, subject_id, scopes, expires_at, revoked_at).
- command_receipts(actor_id, operation, idempotency_key, canonical_request_id,
  result_reference, created_at): UNIQUE actor/operation/key.
- confirmation_proposals(id, actor_id, subject_id, operation, expected_version,
  immutable_payload, expires_at, confirmed_by, consumed_at).
- audit_events(actor, subject, operation, object_id, revision, request_id, time, result).
- schema_migrations(version PRIMARY KEY, applied_at).

Fremdschlüssel pro Verbindung aktivieren; Owner-Zugehörigkeit von Eintrag und
Mahlzeit prüfen (auch per zusammengesetztem Schlüssel möglich). Keine
kaskadierende Kataloglöschung in Tagebuch-Snapshots. Keine negativen/unendlichen
Mengen oder NaN. Kein INSERT OR REPLACE für fachliche Identitäten. Indizes auf
Subject/Datum, Mahlzeit/Eintrag, Objekt/Revision, Provider/externe ID,
Subject/Zielgültigkeit, Actor/Idempotenzschlüssel.

Dezimalverarbeitung, dokumentierte Quantisierung und Überlaufgrenzen; Quellwerte
mit Präzision erhalten. Skalierte Ganzzahlen für Verbrauchssummen sind vorgesehen;
konkrete Skala vor P1.3 durch Grenzwerttests festlegen. Kein Genauigkeitsversprechen
über die Quelle hinaus. Aggregate zunächst abgeleitet, kein zweiter Wahrheitsbestand.

## Datenvertrag
Stabile IDs, keine Namensschlüssel. Kandidatenauswahl und Buchung strikt getrennt.
Bezugsbasis 100 g oder 100 ml. Stück/Portion nur mit expliziter Umrechnung.
Keine Mass-/Volumenumrechnung ohne dokumentierte Dichte.
Nährstoffe: energy_kcal, protein, fat, carbohydrate_available,
carbohydrate_total. Primäre KH-Auswertung ausschließlich available; fehlende
available-Werte nicht durch total ersetzen. Abgeleitete Werte als estimated
mit Methode markieren, keine stillschweigende Subtraktion von Ballaststoffen.
Wertstatus: known (inklusive deklarierter Null), missing, estimated,
legacy_unverified. Missing bedeutet value=null; known erfordert Zahl >=0.
Quelle, Einheit und Definition gehören zum Wert, nicht nur zur Anzeige.

Snapshots speichern Basis UND verzehrte Werte. Mengenänderung erzeugt Revision
mit alter Basis; Lebensmittelwechsel/Neuberechnung ist ausdrücklich. Ziele
zeitlich versionieren; keine überlappenden Intervalle gleicher Zielart.

## Statistikvertrag
UTC-Zeitpunkte plus explizites lokales Tagebuchdatum und IANA-Zeitzone.
Unbekannte Verzehrzeit bleibt date_only. Halb offene Zeiträume [start,end).
Letzte sieben Tage inklusive heute: heute-6 bis morgen, nicht heute-7 bis morgen.
Kein Eintrag bedeutet unbekannte Aufnahme, nicht bestätigte Null.
Bekannte Teilsumme separat von Vollständigkeit ausgeben. Durchschnitt benennt
seinen Nenner (erfasste oder bestätigte vollständige Tage); unbekannte Tage
nicht stillschweigend mit Null auffüllen. Unvollständige Tage bleiben sichtbar.
Ziele: minimum, maximum, range oder target; fehlendes Ziel ist nicht Ziel=0.
Qualität: fehlende Werte je Nährstoff, bestätigte Tage, Schätz-/Legacy-Anteile,
Herkunft und inkompatible Definitionen. Kein undurchsichtiger Gesamt-Score.

## Migration und Betrieb
Legacy-Werte exakt übernehmen, nicht nochmals mit quantity multiplizieren.
Unklare Benutzerzuordnung quarantänisieren; niemals nach Namen erraten.
Legacy-Nullwerte nicht rückwirkend als echte Null behaupten. Sicherung,
Migration auf Kopie, Integritäts-/Summenvergleich, atomarer Abbruch und Restore-Test.
Schema-, Config-Entry- und API-Version sind unabhängig. Neuere unbekannte
DB-Version ablehnen. Deinstallation löscht keine Nutzerdaten automatisch.
Aufbewahrungs-/Purge-Fristen und Idempotenzgarantie sind vor P1.3/P1.8 abzustimmen.

## Referenzen
- https://developers.home-assistant.io/docs/auth_permissions/
- https://developers.home-assistant.io/docs/asyncio_blocking_operations/
- https://openfoodfacts.github.io/openfoodfacts-server/api/
- https://world.openfoodfacts.org/terms-of-use
- https://fdc.nal.usda.gov/api-guide/
- https://fdc.nal.usda.gov/Foundation_Foods_Documentation/

Externe API-Versionen und Limits vor P1.6 erneut verifizieren. MIT für Code
ersetzt keine Providerlizenzen. Keine öffentliche kombinierte Katalogweitergabe in P1.

## P1.3d verbindliche Persistenz-/Kompatibilitätsgrenze
Normalisierte Tabellen sind die langfristige fachliche Quelle der Wahrheit;
Legacy bleibt nur Übergangskompatibilität/Originalevidenz. Neue Statistik- und
Agentenabfragen ausschließlich normalisiert, inklusive Unsicherheitsstatus.
Optionalen Legacy-Kaloriensensor spätestens P1.5 konsistent umstellen.
Schema-v3→v4, Strukturprüfung und Schutzgrenzen: [P1.3d](P1_3d.md).
