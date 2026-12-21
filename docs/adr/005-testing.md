# Testbasis und Paketgrenzen

Status: akzeptiert – Lucas, 21.12.2026.

## Kontext
P1.0 zeigte einen lokalen Prototyp mit unsicheren Benutzer-Fallbacks und uneinheitlicher Datensemantik.

## Entscheidung
Primäre HA-Testbasis ist die lesend verifizierte DEV-Version 2026.12.1, Python 3.14. P1.1-Unit-Tests laufen unabhängig von HA, Providern, Tokens und Schlüsseln.

## Konsequenzen und Grenzen
Strikte erwartete Fehler dokumentieren Legacy-Defekte; XPASS bricht CI ab. Nur AssertionError wird erwartet, Harnessfehler sind echte Fehler. Keine Laufzeitkorrekturen in P1.1. HA-Integrationstests später gegen festgelegte Version, ohne Installation in HAGym-DEV während P1.1. Kein Beginn P1.2 ohne Paketabnahme. Nach P1.5 Zwischenabnahme mit minimaler UI und Agentenzugriff; Roadmap beschreibt den bewusst vorgezogenen vertikalen Schnitt.
