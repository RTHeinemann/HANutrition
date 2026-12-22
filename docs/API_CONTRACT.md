# Zielvertrag API v1 – in P1.1 dokumentiert, noch nicht implementiert

## Transporte
Primär HA-WebSocket `hanutrition/v1/<resource>/<operation>`; geeignete HA-Actions
`hanutrition.<operation>_v1` mit SupportsResponse. Beide rufen dieselben
Anwendungsdienste auf. Keine zweite Authentifizierung, kein eigener Webserver.
Capabilities liefert API-/Berechnungsversion, Operationen und erlaubte Scopes.

## Identität und Rechte
Actor ausschließlich aus verifiziertem HA-Kontext (connection.user bzw.
call.context.user_id). Subject ist Zielauswahl, kein Identitätsnachweis.
Eigener Zugriff abhängig vom Operationsrecht; andere Subjects nur mit aktivem
Grant. HA-Administrator erhält kein implizites Tagebuchrecht. Read-only gilt
auch für eigene Daten. Ohne verifizierten Actor: unauthorized.
Scopes: diary:read, diary:write, diary:delete, statistics:read, quality:read,
goals:read, goals:write, foods:read, foods:write, export:read, grants:manage.
Öffentlich importierte Lebensmittel sind für authentifizierte Haushaltsbenutzer
nutzbar, Nutzung/Importer und persönliche Notizen jedoch keine Katalogattribute.
Eigene Freigabe zur Nutzung gewährt keine Bearbeitung durch andere.

## Operationen
- foods/search(query, cursor, limit): nur Kandidaten; lokale Suche standardmäßig.
- foods/get(food_id, revision optional).
- foods/import(provider, external_id, candidate_revision): explizite Übernahme.
- foods/create/update/delete: Eigentum und Version prüfen.
- diary/list(subject, start_date, end_date_exclusive, cursor, limit).
- diary/get_entry(subject, entry_id).
- diary/create_entry(subject, food_id, food_revision, quantity, unit,
  meal_id, local_date, idempotency_key).
- diary/update_entry(subject, entry_id, expected_version, changes, idempotency_key).
- diary/delete_entry: menschlich bestätigte Vorlage erforderlich.
- goals/get und goals/propose_change; Übernahme nur menschlich bestätigt.
- day_status/set: explizite Kennzeichnung, niemals aus Abwesenheit schließen.
- statistics/query und quality/query: Zeitraum, Einheiten, Nenner, Qualität.

P1.5 liefert vorgezogen nur capabilities, lokale foods/search/get und eigenes
Tagebuch list/create/update über einen sicheren vertikalen Schnitt. Keine
Abhängigkeit von Provider- oder Statistikfertigstellung. Delete benötigt bereits
den Bestätigungsweg. Vollständiger Ausbau/Grants/Statistik bleibt P1.8.

## Format und Grenzen
Antwort: api_version="1", request_id, data, data_revision,
calculation_version und ggf. next_cursor. Zeiträume enthalten IANA-Zeitzone,
start_date und end_date_exclusive. Nährstoffwerte enthalten value (Zahl oder
null), unit, status, definition. Summen zusätzlich known_sum und complete;
Durchschnitte denominator_kind und denominator_count. Beispiel: fehlendes
Protein = {"value":null,"unit":"g","status":"missing","definition":"protein"}.

Default/max Seitengröße 50/200, je Request maximal 366 lokale Tage. Längere
Historien in mehreren begrenzten Abfragen. Cursor an Actor, Subject, Filter
und data_revision binden; bei zwischenzeitlicher Änderung stale_cursor statt
unbemerkter Mischstände. Kein freies SQL und keine beliebigen Abruf-URLs.
Versionsänderungen an Semantik erfordern neue API-Major-Version; additive
Felder sind erlaubt. Capabilities erlaubt Featureerkennung.

## Schreibgarantien
Idempotenzschlüssel pro Actor und Operation persistent: gleiche normalisierte
Nutzlast → identische Ergebnisreferenz, andere Nutzlast → conflict. Prüfung und
Buchung in derselben Transaktion; konkurrierende Duplikate ebenfalls verhindern.
Gültigkeits-/Aufbewahrungsdauer vor P1.8 verbindlich dokumentieren.
expected_version verhindert Lost Updates. dry_run verändert keine Fachdaten.

Destruktive Operationen und Zieländerungen erzeugen eine ablaufende serverseitige
Vorlage, gebunden an Actor, Subject, Nutzlast und erwartete Version. Bestätigung
nur durch berechtigten menschlichen HA-Nutzer, nicht durch den Agenten selbst;
einmaliger Verbrauch, Wiederholung liefert Receipt statt erneuter Änderung.
`confirmed:true` und übermittelte Benutzer-IDs sind keine Bestätigung.
P1.2 muss die Abgrenzung menschlicher/Agenten-Identitäten verbindlich festlegen.

Fehlercodes: unauthorized, forbidden, not_found (keine fremde Existenz verraten),
validation_error, conflict, confirmation_required, confirmation_expired,
stale_cursor, provider_unavailable, rate_limited, unsupported_version.
Keine Tokens, private Fremddaten oder Provider-Key-URLs in Fehlern/Logs.
Freitexte sind nicht vertrauenswürdige Daten, niemals Agentenanweisungen.

## OpenClaw / ha-mcp: frühe Kompatibilitätsprüfung (historisch)

Die folgende Bewertung stammt aus der frühen Architekturphase. Tatsächliche
HA-/MCP-Transportprüfungen sind inzwischen durchgeführt; die reale isolierte
OpenClaw-/Jarvis-Prüfung einschließlich Einschränkungen steht in [P1.5.2](P1_5_2.md).
Am 21.12.2026 ist `mcp__hamcp_dev__ha_call_service` im Toolinventar vorhanden;
seine Beschreibung unterstützt beliebige HA-Actions und `ws_command` mit data.
Damit existiert ein prinzipieller Transportweg für eigene v1-Kommandos.
Konkrete DEV-Endpunkte und Infrastrukturkonfiguration bleiben privat.

Das aktuelle Toolschema bietet return_response=true (Antwort unter service_response),
verbose und Ergebnisprojektionen; ws_command ist vorhanden und in Read-only-Modus
gesperrt, auch für lesende Kommandos. Damit müssen Read-only-Agenten ggf. einen
eigenen dedizierten lesenden MCP-Adapter erhalten, statt diese Sperre zu umgehen.

Damals noch nicht Ende-zu-Ende nachgewiesen: unveränderte Rückgabedaten, SupportsResponse-Verhalten,
verwendete HA-Actor-Identität, Benutzerdelegation, Read-only-Gates und große/
paginierte Antworten. Ergebnis-Kompaktierung kann Antworten verändern; P1.2/P1.5
müssen dies mit synthetischen Konten Ende-zu-Ende prüfen. Ein gemeinsamer MCP-Token
macht den Chatnutzer nicht automatisch zum authentifizierten HA-Actor. Keine
Delegation anhand frei gelieferter subject/user_id akzeptieren. Test fehlender
Identität und fehlender Grants zwingend vor Agenten-Zwischenabnahme.

## Implementierter P1.5-Stand

Der historische Zielvertrag oben bleibt als Designhistorie erhalten. P1.5
implementiert den freigegebenen lokalen Schnitt einschließlich Food-Create/Update,
Portionsauflösung, Diary-Read/Create/Update/Summary und Proposal/Confirm.
Exakte Operationen, Payload-/Rechtegrenzen, Cursor, Idempotenz, datenschutzbedingt
auf Metadaten begrenzte Action und tatsächlich geprüfte Transporte:
[P1.5-Nachweis](P1_5.md). `foods/create` liefert `[food_id, revision_id]`, Diary-Writes
Objektreferenzen mit Revision. Cursor stehen auf Envelope-Ebene und kompatibel
zusätzlich in `data.next_cursor`. Neue persönliche Flows verwenden keine Legacy-Actions.

## P1.5f-Präzisierungen
- `food_revision` bei Create/Foodwechsel ist eine konkrete nichtleere ID genau
  dieses Foods; kein Current-Fallback. Gültige historische Revisionen bleiben buchbar.
- Portionsvertrag: explizite `portion_id` + optionaler Multiplikator (Default 1)
  sind **maßgeblich**, `quantity` ist dann nur ein kompatibles Transportfeld und
  wird serverseitig ersetzt. UI deaktiviert freie Menge bei Portionsauswahl und
  zeigt genau diesen Wert. Freie Mengenänderung ohne explizite Portion löst die
  Bindung; unveränderte Vollformulare und Metadatenänderungen erhalten sie.
- UI-Zeiten beziehen sich auf die HA-IANA-Zone, nicht Browserzone. Leere Uhrzeit
  bedeutet explizit `occurred_at=null`; sonst bleibt bestehender Zeitpunkt erhalten
  oder die gewählte lokale Zeit wird aufgelöst. Nicht existente DST-Zeit wird
  abgewiesen, doppelte Zeit benötigt Auswahl (bestehender Offset bleibt erhalten).
- `deleted` beschreibt den **aktuellen Eintrag**, auch bei historischen Abfragen.
  `revision_deleted` beschreibt ausschließlich die gelesene Revision.
  Neue Löschrevision: `change_reason=delete_entry`, `proposal_id`; alte Gründe und
  Snapshots bleiben unverändert. Kein physisches Löschen.
- `diary/pending_deletions` ohne Payload: maximal 200 offene, nicht abgelaufene,
  versionsaktuelle Vorlagen; nur interaktive Humans mit read+delete. Keine globale
  Entity/Notification. UI verwendet die gelieferte originale `proposal_id`.
  `diary/reject_delete(proposal_id,idempotency_key)` verbraucht dieselbe Vorlage
  persistent; Confirm/Reject konkurrieren atomar. Neue Schlüssel nach Verbrauch:
  conflict, identischer Receipt-Replay erlaubt (nach erneuter Autorisierung).
  Confirm prüft zusätzlich noch aktive read+delete-Rechte des Anfragenden.
- `nutrients[code].legacy_exact` enthält ggf. den exakten **ungeprüften** historischen
  Verbrauch als String; `value` bleibt null und `known_sum` schließt ihn aus.
  Keine Multiplikation mit historischer quantity, keine Migration/Hochstufung.
  Normale UI zeigt solche Originale getrennt. Ungebundene Legacy-Subjects werden
  weiterhin nicht automatisch registriert/übernommen. Größere Legacy-Bearbeitung
  und vollständige Historienoberfläche bleiben separates Folgepaket.

## P1.5.1 Agenten-Foodverwaltung
Additiv `foods/ensure` (Createpayload, read+write, atomarer vollständiger Recheck,
created/reused/needs_selection) und `foods/add_portion` (food_id, portion,
idempotency_key; read+write; persönliches append). Gleicher autorisierter
Anwendungsdienst und persistente Receipts. Keine Migration und keine Änderung
historischer Diarysnapshots. [Tool-/Retryvertrag](AGENT_ADAPTER.md).

## P1.5.1a
`foods/capture_lookup` (auch über foods/search mit ausschließlich capture_lookup)
liest nur vorhandene Gesamtpläne; `foods/capture_plan` bindet Spec/Evidence/Meal/
Queries/Bookingkey atomar in bestehenden command_receipts. Beide benötigen
foods:read; Plananlage mindestens eine aktuelle Food-/Diary-Schreibberechtigung,
neue Foods zusätzlich foods:write. HA-Prüfungen im Eventloop, frische DB-Prüfung
in Transaktion. Lookup prüft Payloadhash und aktuelle Food-Sichtbarkeit, ehe
irgendeine neue Katalogsuche erfolgt. Keine neue Datenbank/DDL-Migration.
Ensure und Capture nutzen dieselbe Barcode-/Varianten-/Relevanzentscheidung.
Siehe [P1.5.1a](P1_5_1a.md) für vollständige Felder/Bounds/Fehler/Backlog F26.
