# Separat betreibbarer Agentenadapter (P1.5.1)

HA bleibt LLM-unabhängig. Paket `agent_adapter`, Python>=3.12,
offizielles MCP SDK und websockets; keine HA-/SQLite-Abhängigkeit.
`pip install ./agent_adapter` in EIGENER venv, Start `hanutrition-agent` (stdio).
Nicht in HA-Python installieren. `scripts/p15_mcp_adapter.py` bleibt historischer
isolierter Testprototyp, nicht der neue wartbare Einstieg.

## Anschluss OpenClaw/Jarvis

Die praktische, isolierte DEV-Anbindung mit tatsächlichem Agentenmodell wird
in [P1.5.2](P1_5_2.md) dokumentiert. Die folgenden Beispiele aktivieren keine
produktive Verbindung und verändern keine vorhandene Konfiguration.
Einen separaten stdio-MCP-Prozess mit obigem Executable registrieren (über den
MCP-Anschluss der jeweiligen Installation). Umgebung sicher bereitstellen:
- HN_HA_URL: erreichbare HA-Basis-URL; HTTPS außerhalb isolierter Tests.
- HN_HA_TOKEN: Token einer getrennten technischen HA-Identität, nie Nutzertoken
  automatisch zum Chatnutzer erklären. Kein Token in Git/Kommandozeilenargumenten.
- HN_SUBJECTS: kommaseparierte explizite Subject-Allowlist; leer verweigert alles.
- HN_FOOD_WRITES=true und HN_DIARY_WRITES=true: unabhängig, default beide false.
Serverseitig muss der menschliche Owner/Administrator die technische Identität
und explizite Grants bereits zulässig provisioniert haben. Adapter hat keine
Grant-, Share-, Archive-, Delete- oder Bestätigungstools und verändert keine
OpenClaw-/HA-Konfiguration. Anleitung [Agentenablauf](AGENT_INSTRUCTIONS.md) dem
Jarvis-Agenten separat bereitstellen. Keine aktive PROD-Anbindung hier erfolgt.

## Isolierte praktische OpenClaw-Prüfung

Eine kleine Testkonfiguration darf die 13 Fachwerkzeuge direkt anzeigen:
`tools.toolSearch=false`, `tools.allow=["hanutrition-dev__nutrition_*","read"]`,
`tools.fs.workspaceOnly=true`. Dies gilt **nur für die eigene isolierte
Konfiguration**, nicht als globale Änderung einer vorhandenen großen Installation.
Provider/Modell und Reasoning-Modus ausdrücklich aus der tatsächlichen Jarvis-
Konfiguration übernehmen bzw. den verwendeten Testmodus dokumentieren.

Die versionierte AGENT_INSTRUCTIONS.md vollständig in den Agentenkontext
integrieren, etwa in die Test-AGENTS.md. Eine bloße Dateiablage ist kein Beleg:
`agents.defaults.contextInjection="always"` setzen und bei normalen lokalen
Agentenläufen `systemPromptReport.injectedWorkspaceFiles` auf Länge/Trunkierung
prüfen. Credential-Datei und Betreiber-Konfiguration außerhalb des lesbaren
Agenten-Workspaces halten. Vorhandene Produktiv-Workspaces nicht überschreiben.

Ein eigener State-/Config-Pfad trennt einen lokalen Testlauf von der laufenden
Installation. Beispiel mit anonymisierten Pfaden und vollständig vorbereiteter
Testkonfiguration (Modelle und `mcp.servers` müssen darin bereits definiert sein):

```bash
OPENCLAW_STATE_DIR=/PRIVATE/HN-TEST-STATE \
OPENCLAW_CONFIG_PATH=/PRIVATE/hanutrition-test.json \
openclaw agent --local --agent jarvis --session-id TEST-SESSION-ID \
  --thinking high --message-file /PRIVATE/testauftrag.md --json
```

Kein Gateway-Stopp oder produktiver Config-Wechsel nötig. Das Beispiel ist
keine Schreibfreigabe. Anfangs ausschließlich Read-only-Grants/Schalter prüfen,
danach gezielt Food-/Diary-Schreiben freigeben. Keine Cloud-Vision-Ausweichroute.

Die praktische Prüfung zeigte auch Fehlversuche: falsche Werkzeugzählung,
eine ungeklärte Kandidatenauswahl und eine falsche Nährwert-Bezugsbasis.
Eine Tool-Liste oder ein einzelner erfolgreicher Modelllauf ist daher **keine
Sicherheitsgarantie**. Negative Fälle und gespeicherte Mengen/Nährwerte mit dem
wirklichen finalen Kontext unabhängig zurücklesen; siehe [P1.5.2](P1_5_2.md).

## Gemeinsamer Vertrag
Jedes Tool benötigt subject (Allowlist UND serverseitige Autorisierung).
read: foods:read bzw diary:read. Foodwrites zusätzlich foods:write, ensure und
add_portion benötigen beide foods-Scopes. Diarywrites diary:write. HA-Aktivität,
Read-only, Grantablauf/Revoke werden für jeden Aufruf erneut geprüft.

Normale Responses: bestehender v1-Envelope mit data oder error.code.
Workflow: status + Food-/Entryreferenzen, ggf. Teilfehler/resume.
Fehler: forbidden/unauthorized, validation_error, not_found, conflict,
stale_cursor, transport_unavailable. Letzterer bedeutet Ausgang unbekannt,
Retry ausschließlich mit identischer Nutzlast/Schlüssel. Keine impliziten Retries.
Writes benötigen persistenten idempotency_key (Workflow leitet zwei SHA256-
Schrittkeys aus command_id ab); anderer Payload unter gleichem Key → conflict.
Separate technische IDs/Keys für andere Nutzerintentionen. Keine zweite DB.

## Werkzeuge (Input ohne gemeinsames subject)
Alle unten aufgeführten Felder sind Pflicht, außer ausdrücklich optional.

- **nutrition_capabilities**(): erlaubte/unterstützte Operationen und HA-Zone;
  Recht registrierte aktive Identität. Beispiel `{}` → `{data:{operations:[…]}}`.
- **nutrition_search_foods**(queries:list[str]): alle Seiten jeder Suchform,
  foods:read. `{queries:["","Peragia","Pizzeria"]}` →
  `{data:{candidates:[{food_id,revision_id,name,brand,…}],complete:true}}`.
  Fehler bricht gesamte Suche ab, keine unvollständige Erfolgsliste.
- **nutrition_get_food**(food_id,revision): foods:read, konkrete Revision.
  `{food_id:"F",revision:"R"}` → `{data:{food_id:"F",revision_id:"R",…}}`.
- **nutrition_create_food**(spec,evidence,command_id): ensure statt blindem Create,
  foods:read+write. spec entspricht foods/create (name,nutrients Pflicht;
  basis/unit/portions/metadata/category optional). evidence={kind:label|estimate,
  source,captured_at}; estimate verlangt estimated+method für jeden Nichtmissingwert.
  `{spec:{name:"Pizza",nutrients:{}},evidence:{kind:"label",source:"Etikett",
  captured_at:"2026-12-22"},command_id:"intent"}` →
  `{data:{status:"created"|"reused",food:{…}}}` oder needs_selection+candidates.
  Unmittelbar vor Create erneute vollständige sichtbare Suche unter BEGIN IMMEDIATE;
  parallele semantisch gleiche Anlagen werden wiederverwendet, keine Überschreibung.
- **nutrition_add_personal_portion**(food_id,portion,idempotency_key): foods:read+write.
  portion={label,quantity,unit:g|ml,conversion_source}; append statt replace.
  `{food_id:"F",portion:{label:"Teller",quantity:300,unit:"g",
  conversion_source:"gemessen"},idempotency_key:"p1"}` → `{data:{portion:{id,…},food_revision}}`.
- **nutrition_food_preferences**(payload): foods:write; bestehender PATCH-Vertrag,
  payload={food_id,idempotency_key,favorite?/aliases?/portions?}. Beispiel
  `{payload:{food_id:"F",favorite:true,idempotency_key:"fav"}}` → `{data:null}`.
  portions ersetzt aktive persönliche Auswahl; zum Ergänzen append-Tool vorziehen.
- **nutrition_portion_quantity**(payload): foods:read;
  `{payload:{food_id:"F",revision:"R",portion_id:"P",multiplier:0.5}}` →
  `{data:{quantity:200,unit:"g",food_revision_id:"R"}}`. Keine Clientrechnung.
- **nutrition_log_meal**(payload): diary:write; Pflicht food_id,food_revision,
  quantity,unit,local_date,meal_type,idempotency_key; optional portion_id,multiplier,
  occurred_at,note. Beispiel `{payload:{food_id:"F",food_revision:"R",quantity:400,
  unit:"g",local_date:"2026-12-22",meal_type:"lunch",idempotency_key:"meal"}}`
  → `{data:{entry_id,revision,revision_id}}`.
- **nutrition_update_entry**(payload): diary:write;
  `{payload:{entry_id:"E",expected_version:1,changes:{note:"Korrektur"},
  idempotency_key:"edit"}}` → neue Revisionsreferenz; alte Version conflict.
- **nutrition_list_entries**(payload): diary:read;
  `{payload:{start_date:"2026-12-22",end_date_exclusive:"2026-12-23",limit:50}}`
  → `{data:{entries:[…],has_more,…},next_cursor?}`; Folgeseite payload.cursor.
- **nutrition_get_entry**(entry_id): diary:read;
  `{entry_id:"E"}` → `{data:{quantity,nutrients,…}}`.
- **nutrition_get_day_summary**(local_date): diary:read;
  `{local_date:"2026-12-22"}` → `{data:{metrics:{protein:{known_sum,…}},…}}`.
- **nutrition_capture_meal**(spec,evidence,meal,command_id,queries? optional):
  durchsucht vollständig, verwendet eindeutigen exakten Treffer, andernfalls
  atomarer Ensure. meal wie Create ohne Foodreferenzen/Key, optional portion_label
  statt portion_id. `{spec:…,evidence:…,meal:{portion_label:"Ganze Pizza24cm",
  multiplier:0.5,local_date:"2026-12-22",meal_type:"lunch"},command_id:"intent2"}`
  → `{status:"booked",food_status,food,entry,summary}`. Mehrdeutig: needs_selection,
  falsche Portion: food_ready_needs_portion, Schreibdeny: food_ready_diary_failed
  mit unverändertem resume.payload für log_meal. Summaryfehler nach erfolgreicher
  Buchung: booked_summary_unavailable, niemals erneute Buchung mit neuem Key.

## Qualität / Größen / Grenzen
100g/100ml bleiben bestehender Vertrag. Kein DDL/keine Migration. Pro-Portion-Werte
OHNE Gewicht können nicht als bestätigte Grammbasis dargestellt werden; Gewicht
rückfragen oder explizit estimated-Masse in conversion_source und JEDEM method
mit Unsicherheit dokumentieren. 24cm niemals in g umdeuten. Methoden und evidence
werden in bestehender Provenienz abgelegt, Actor über persistente Receipts gebunden.
Originalbilder werden nicht gespeichert. Kein automatischer Visiondienst.

F26 – **nur UI-Backlog, Definition inzwischen von Lucas geliefert**: Human öffnet
manuellen Löschdialog, Proposal-ID liegt in sessionStorage. Nach Entzug von
diary:delete bei weiterhin diary:read scheitert Reload-Cleanup mit forbidden;
UI zeigt fälschlich Willkommen. Erwartung: lesbares Tagebuch anzeigen, kein
Onboarding aufgrund Cleanupfehler. In P1.5.1a ausdrücklich NICHT implementiert.

### Geprüfte Nichttreffer / neue Varianten
F32/F33: `needs_selection` berücksichtigt auch auswählbare persönliche Portionen.
Bei gleichem normalisiertem Label blockieren abweichende Menge oder Einheit
automatisches Reuse. Kandidaten trennen `product_portions`, `personal_portions`
(mit `selectable`/`status`/Revisionsbindung) und angefragte **Produktportionen**
in `requested_portions`. Stale/retired/unbound sind keine aktive Auswahl und
verursachen keinen aktiven Portionskonflikt; sie werden nicht reaktiviert.
Kompatible Portionen und persönliche Multiplikatoren bleiben unverändert nutzbar.

Identischer Barcode überstimmt keine ausdrücklich verschiedene Marke:
`differences` enthält dann `brand_conflict`, die vorhandene Identität steht in
`name`/`brand`/`barcode`, die angefragte in `requested_identity`.
`personal_portion_conflict` kennzeichnet entsprechend einen persönlichen
Portionswiderspruch. Ohne Klärung keine automatische Buchung, Änderung oder
Neuanlage. Fehlende Marken und normalisierte Schreibweisen bleiben zulässig;
der Barcode verlangt keine allgemeine Namensgleichheit. Eine fachlich neue
Auswahl ist eine neue Intention mit neuer `command_id`, kein geänderter Retry.

`spec.rejected_candidates` ist optional ausschließlich für Ensure/Create-Tool:
Mapping `{food_id:revision_id}` aus der tatsächlich geprüften Kandidatenliste.
Agent darf diese IDs erst nach Fooddetails/Variantenvergleich als unpassend
verwerfen. Kein pauschales Ignorieren ähnlicher Foods. Der Server filtert nur
exakt diese Revisionen; neue/geänderte Kandidaten führen erneut zu needs_selection.
Ein eindeutiger exakter vorhandener Treffer wird weiterhin wiederverwendet,
nicht über diese Liste dupliziert. Neue Entscheidung = neue Schritt-Intention/
command_id; identische Retries behalten identische Kandidatenentscheidung.
Ensure-/Add-Portion-Receipt-Replay prüft zusätzlich aktuelle Food-Sichtbarkeit.
Nach Share-Widerruf kann deshalb selbst ein identischer früher erfolgreicher
Auftrag not_found liefern; dies ist kein leerer Katalog und kein Anlageauftrag.

## Konkretes OpenClaw-Beispiel (Platzhalter für getrennte DEV-Verbindung)
Nach offizieller Dokumentation:
https://docs.openclaw.ai/tools/mcp und
https://docs.openclaw.ai/cli/mcp/transports

Owner: **Settings → MCP → Add server → Stdio**. Als command den absoluten
Pfad `<eigene-adapter-venv>/bin/hanutrition-agent` angeben. Erweiterte Umgebung
im dortigen Configeditor konfigurieren; vorhandene Einträge zusammenführen,
nicht gesamte Konfiguration ersetzen. Beispiel absichtlich deaktiviert:

```json
{
  "mcp": {
    "servers": {
      "hanutrition-agent": {
        "enabled": false,
        "command": "/ABSOLUT/ADAPTER-VENV/bin/hanutrition-agent",
        "cwd": "/ABSOLUT/HANutrition",
        "env": {
          "HN_HA_URL": "https://ha.example.invalid",
          "HN_HA_TOKEN": "${HANUTRITION_AGENT_TOKEN}",
          "HN_SUBJECTS": "AUTORISIERTES-SUBJECT",
          "HN_FOOD_WRITES": "false",
          "HN_DIARY_WRITES": "false"
        }
      }
    }
  }
}
```

Token aus sicherer Gateway-Prozessumgebung/Secret-Verwaltung beziehen, keinen
Literalwert in Config/Git. Erst nach Freigabe und expliziter HA-Provisionierung
aktivieren und separat mit `openclaw mcp doctor hanutrition-agent --probe` prüfen.
Probe beweist Werkzeugverbindung, keine fachlichen Schreibrechte. Danach gezielt
Food-/Diary-Schalter und jeweilige Grants freigeben. Eine isolierte Testanbindung
ist keine aktive produktive Jarvis-Anbindung. Die bestehende produktive
Agenten-/MCP-Konfiguration wird dabei nicht verändert.

## P1.5.1a: Gesamtauftrag, Produktidentität, Herkunft
Capture bindet jetzt VOR erneuter Katalogsuche einen serverseitigen persistenten
Gesamtplan. Alle spec/evidence/meal/queries-Felder sind an command_id gebunden;
Änderung → conflict vor weiteren Writes. Gleicher Auftrag nach Rename/neuer
Foodrevision/Neustart verwendet ursprüngliche Referenzen. Partials bleiben mit
identischem Diarypayload sicher wiederholbar; aktuelle Rechte/Sichtbarkeit gelten.
Der erste foods/search-Aufruf mit capture_lookup ist ausschließlich eine
Receipt-Leseabfrage, kein Katalogscan; normale Suche bleibt unverändert.
Neue Captureaufträge brauchen diese HA-Serverversion; ältere Server verweigern
kontrolliert, kein Fallback auf blindes Create. Bereits vor dieser Version
begonnene Altaufträge über die damals ausgegebene Resume-Nutzlast abschließen.

Spec zusätzlich: variant={diameter_cm?,size_label?,product_quantity?,product_unit?}.
Produktmenge/-einheit gemeinsam; g oder ml, keine Umrechnung aus Durchmesser.
Widerspruch zu Barcode/Variante/gleichnamiger Produktportion → Auswahl statt Reuse.
Keine Konfliktprüfung gegen meal.quantity/multiplier (das ist Verzehr, kein Produkt).
Führende Barcode-Nullen bleiben erhalten, mehrdeutiger Barcode nie automatisch.
selection={food_id,revision_id} ist explizite Entscheidung nach Kandidatenprüfung;
geänderte Entscheidung braucht neue command_id. Alternativquery ist nur plausibel,
persönlicher exakter Alias dagegen eine explizite Zuordnung. matched_queries und
differences sowie vorhandene/angefragte Varianten/Portionen bleiben sichtbar.

Evidence-Allowed-Fields ausschließlich kind/source/captured_at/method?/uncertainty?.
Quelltext<=500, method/uncertainty<=1000, Datum kanonisches YYYY-MM-DD oder
ISO-Datetime mit Zone; keine Bilder/Attachments/Base64/Volldokumente. Serverseitig
unabhängig validiert, nicht durch manuellen MCP-Payload umgehbar. Fehler enthalten
keine Quelltextteile. Details und Persistenzgrenzen: P1_5_1a.md.
