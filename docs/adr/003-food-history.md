# Lebensmittel und Historie

Status: akzeptiert – Lucas, 21.12.2026.

## Kontext
P1.0 zeigte einen lokalen Prototyp mit unsicheren Benutzer-Fallbacks und uneinheitlicher Datensemantik.

## Entscheidung
Buchungen referenzieren eindeutige Lebensmittel-IDs und Revisionen. Unscharfe Suche liefert nur Kandidaten; Teilstringtreffer buchen niemals automatisch. Verfügbare und gesamte Kohlenhydrate getrennt; verfügbare Kohlenhydrate sind primär. Fehlende Werte sind nicht Null.

## Konsequenzen und Grenzen
Immutable Lebensmittel-/Eintragsrevisionen und eigenständige Nährwert-Snapshots. Mengenänderung nutzt die gespeicherte Basis, Quellenwechsel ist explizit. Keine Neuberechnung alter Einträge beim Provider-Refresh. Bezugsbasis 100 g oder 100 ml, keine Umrechnung ohne belegte Dichte. Legacy-Werte unverändert übernehmen, unklare Eigentümer/Nullwerte/Portionen markieren. Öffentliche Importdaten haushaltsweit, private Notizen niemals im gemeinsamen Katalog. Keine öffentliche Weitergabe kombinierter Kataloge in P1. OFF-Attribution/ODbL/DbCL und USDA-CC0 getrennt vom MIT-Code behandeln; Seed-Herkunft ist ungeklärt.
