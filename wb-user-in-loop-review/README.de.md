# wb User-in-Loop Review

[English](README.md), [Deutsch](README.de.md), [한국어](README.ko.md)

Teil von Workbench (`wb`), einem Projekt von Gunwoo Park. Paketkennung:
`wb-user-in-loop-review`; Quellversion **0.2.5**. Das Verfahren erfasst
Anmerkungen und aktuelle Benutzeranfragen in den ausgewählten Projekten. Es bewahrt das tatsächliche
Original und erfasst Eingang, Bearbeitungsreihenfolge/Abhängigkeiten, Status,
Behandlung, Ergebnis, Belege, offene Gründe und eine getrennte Antwort in der
Originalsprache.

Wenn eine Leserin die Korrektur einer Achsenbeschriftung verlangt, bleibt die Anfrage auch dann erhalten, wenn sie später die Einheit ändert. Verknüpfen Sie die Änderung mit der Quelle, prüfen Sie die korrigierte Abbildung und antworten Sie in der Sprache der Anfrage. Steht die neue Abbildung bei einer anderen Stelle noch aus, benennen Sie diese Abhängigkeit und lassen Sie die Anfrage offen.

Der Agent formuliert aus dem Kontext einen Arbeitsauftrag und teilt die Kurzfassung beim Beginn mit. Ein ausdrücklicher Verzicht wie `(request bypass)` überspringt den Entwurf. Nur `[urgent]` direkt am Textanfang überspringt die optionale Werkzeugsuche und Verbesserung. Der Agent nennt jede Ausnahme. [Beispiele und Lesebefehl brief](references/request-records.org#working-prompt)

## Verwendung und Quellenverantwortung

`$wb-user-in-loop-review:user-in-loop-review` mit der aktuellen Anfrage oder dem
kommentierten Artefakt, erlaubten Pfaden/Ausschlüssen, Quellenreihenfolge und
Ablageort des Zielprojekts aufrufen. Das
[Prüfverfahren (englisches Org)](references/protocol.org) vollständig lesen;
für Erfassung/Status zusätzlich das vollständige
[Anfragenverfahren (englisches Org)](references/request-records.org).
Der [Skill](skills/user-in-loop-review/SKILL.md) dient der Agentenerkennung.
Die Org-Verfahren besitzen die Methodendetails; das englische README besitzt
den öffentlichen Einstiegstext. Deutsch/Koreanisch sind vollständige, manuell
gepflegte Übersetzungen und werden bei Quellenänderungen gemeinsam geprüft.
Verlinkte technische Verfahren bleiben Englisch; ein Link belegt kein Lesen.

Org ist der Klartext von Emacs org-mode und ohne Emacs lesbar. Markdown
`# Heading` und `## Heading` entsprechen Org `* Heading` und `** Heading`.
Org `[[file:path][label]]` ist ein lokaler Link, `#+title:` sind Metadaten.
Quell-/Beispielblöcke enthalten Text, keinen Ausführungsauftrag. Erforderliche
Quellen ausdrücklich öffnen und fehlende/abgeschnittene Inhalte vor abhängiger
Arbeit melden.

## Genaue Originale und getrennte Bearbeitung

Vorhandene genaue Erfassungen und stabile Kennungen des Zielprojekts verwenden.
Benutzertext niemals in einen glatteren Prompt umschreiben oder durch eine
Assistentenzusammenfassung ersetzen. Das optionale Hilfsprogramm kopiert explizit
übergebene UTF8-Bytes samt Leerraum, Zeilenenden und Unicode unverändert.
Der Quellschlüssel bezeichnet die tatsächliche Nachricht: gleicher Schlüssel,
gleiches Original und gleiche Herkunft werden dedupliziert; Änderungen werden
abgelehnt. Verschiedene Nachrichten bleiben trotz gleichen Texts getrennt.

Unbekannte Quellenzeit/-reihenfolge kann ausdrücklich `null` sein; Empfangszeit
und -reihenfolge des Hilfsprogramms sind getrennt. Fehlende Originale bleiben
mit Grund blockiert; es entsteht keine erfundene Originaldatei. Ein später
gefundenes Original braucht eine neue verknüpfte Erfassung, der alte Datensatz
bleibt erhalten. Historische Erfassungen beginnen zurückgestellt und starten
keine Arbeit. Anhänge behalten erlaubte Quellverweise. Hashes identifizieren
kopierte Bytes; die tatsächliche Herkunft muss der Aufrufer belegen.

## Status, Reihenfolge und Rückmeldung

Statuswerte: `received`, `queued`, `in_progress`, `implemented`, `verified`,
`blocked`, `deferred`, `completed`, `cancelled`. Empfangs-/Warteschlangenfolge
und Abhängigkeiten sind explizite Planungsdaten; sie starten keinen Arbeiter und
erzwingen keine strikt serielle Ausführung. `in_progress` ist eine Erklärung
eines Bearbeiters, keine Prozessbeobachtung. `implemented` bedeutet keine
Verhaltensprüfung.

Blockiert/zurückgestellt benötigt einen offenen Grund. Implementiert/geprüft/
abgeschlossen benötigt Ergebnis und Belege; geprüft zusätzlich den genauen
Prüfumfang. Geprüft/abgeschlossen/abgebrochen benötigt getrennte Rückmeldung in
der Originalsprache. Abgeschlossen darf keinen Grund für offene Arbeit behalten.
Ohne Original verweigert das Hilfsprogramm implementiert/geprüft/abgeschlossen.
Wiederaufnahme braucht aktuelle Befugnis; historische Einträge erteilen sie nicht.

Technische Belege und verständliche Antworten in der Originalsprache getrennt
halten. Jede Anmerkung erhält eine Behandlung, auch bei gemeinsamer Aktion für
Duplikate. Beobachteten Nutzen/Aufwand und ungemessene Vergleiche erläutern,
ohne die Person zu bewerten. Erfasste Rückmeldung ist keine zugestellte/gelesene
Rückmeldung: behauptete Zustellung braucht ihren tatsächlichen Belegort.
Das Hilfsprogramm sendet keine Nachrichten.

## Optionales Hilfsprogramm und Ablage

Das Verfahren benötigt einen Agenten, der Markdown/Org und erlaubte lokale
Dateien lesen kann. Nur Hilfsprogramm/Tests benötigen **Python 3.11+, POSIX und
Standardbibliothek**; keine Fremdbibliothek oder Begleit-Plugin ist erforderlich.

Standardwurzel: `USER_REQUESTS/live_requests`, relativ zum gewählten Projekt.
Die Wurzel muss neu/leer sein oder die genaue `ledger.json`-Kennung tragen.
Die Ablage enthält `requests/R-ID/record.json`, gegebenenfalls das genaue
`original.txt`, anhängendes `history.jsonl` und das atomar abgeleitete
`manifest.json` (Schema `wb.user-requests.v1`). Original/Metadaten werden nur neu
angelegt. Ereignisse binden Datensatzhash und vorherigen Ereignishash; die
Projektion ist ersetzbar. Eine belegte Schreibsperre wird sofort abgelehnt.
Unterbrechung/Kapazitätsfehler können Teilaufnahmen oder dauerhafte Ereignisse
mit veralteter Projektion hinterlassen: bewahren, melden und im erlaubten Umfang
abgleichen. Verlauf nicht stillschweigend löschen oder reparieren.

Dies sind manuelle Schnittstellenbeispiele; Großbuchstaben-Platzhalter durch
erlaubte explizite Eingaben ersetzen. Sie laufen nicht automatisch.

```sh
python3 scripts/request_records.py --root USER_REQUESTS/live_requests capture --metadata SOURCE.json --source-file EXACT_UTF8
python3 scripts/request_records.py --root USER_REQUESTS/live_requests capture --metadata SOURCE.json --missing-original-reason TEXT
python3 scripts/request_records.py --root USER_REQUESTS/live_requests event --id R-ID --event EVENT.json
python3 scripts/request_records.py --root USER_REQUESTS/live_requests verify
python3 scripts/request_records.py --root USER_REQUESTS/live_requests rebuild
python3 scripts/request_records.py --root USER_REQUESTS/live_requests list
```

`capture` bewahrt die Quelle oder dokumentiert ihr Fehlen; `event` hängt die
Behandlung an. `verify` prüft Originale, Metadaten, Ereigniskette, Abhängigkeiten
und Projektion. `rebuild` prüft maßgebliche Dateien und ersetzt nur die Projektion;
`list` liefert die geprüfte Projektion. `--excluded-root PATH` vor dem Befehl
wiederholen; Ausschlüsse werden lexikalisch vor Dateizugriffen geprüft.
Eingaben müssen begrenzte reguläre Dateien mit einem Hardlink ohne symbolische
Links im Pfad sein. [Synthetische Beispiele (englisches Org)](assets/README.org)
erklären Erfassungs-/Ereignis-JSON;
[Rückmeldungsvorlage (englisches Org)](assets/feedback.org) ist optional.

## Studio und Projektübersicht

Ein Studio nutzendes Zielprojekt soll ausdrücklich registrierte, erlaubte
Projektregister global und unabhängig vom Anzeige-Profile-Filter über seinen
bestehenden Aktualisierungsmechanismus beobachten. Die Oberfläche liest die
Projektion und prüft den erwarteten Originalhash vor dem Öffnen des Rohtexts.
Fehlende/veraltete/integritätsverletzte Quellen bleiben sichtbar. Dieses Paket
liefert den Vertrag, keine Studio-Erweiterung, Registrierung, Überwachungsdienst
oder Befugnis zur Suche nach privaten Projekten/nativem Verlauf. Regeln für
Profile und Conversation/Thread gehören dem Zielprojekt.

## Installation, Aktualisierung und Entfernung

Vorbereiten/Kopieren ist keine native Installation. Dem
[Installationsverfahren (englisches Org)](INSTALLATION.org) folgen, die genaue
Ausgabe prüfen und den geprüften Installer des Zielprojekts verwenden. Keine
Hook-Auswahl kommt hinzu. Für einen unterstützenden Codex-Client und einen
bereits geprüften Sammlungskatalog lautet die beispielhafte Schnittstelle:

```sh
codex plugin marketplace add /path/to/wb-plugins --json
codex plugin add wb-user-in-loop-review@wb-plugins --json
codex plugin list --json
codex plugin remove wb-user-in-loop-review@wb-plugins
```

Tatsächlichen registrierten Marketplace/Client/Version und erlaubten Umfang
verwenden. Native Einträge/Cache/Konfiguration können workspaceübergreifend sein.
Alte Quellen/Belege und spätere Änderungen erhalten; bestehende Katalogeinträge
brauchen einen geprüften Updateweg, kein unzulässiges Überschreiben per
Add-only-Installer. Erkennung und eine begrenzte installierte Anwendung getrennt
prüfen. Entfernung löscht keine Erfassungen, Register, Rückmeldungen oder Belege.
Installation allein benötigt keine Änderung an Startdateien, Profile-Bindungen,
Hooks oder Vertrauensspeichern.

## Prüfungen und Grenzen

Bei entsprechender Befugnis die synthetische Suite manuell im Paket starten:

```sh
python3 -B -m unittest discover -s tests -v
```

Sie prüft Byte-Erhalt, Deduplizierung, Manipulationsablehnung, angehängten Verlauf,
Rückmeldung, fehlende/historische Datensätze, Abhängigkeiten, Pfadausschlüsse und
Sperrkonflikte mit wegwerfbaren synthetischen Daten. Tests starten das lokale
Hilfsprogramm als begrenzten Unterprozess; das Hilfsprogramm selbst ruft weder
Unterprozesse noch Netzwerk/Provider auf. Kopie-/Link-/Übersetzungsprüfungen
bleiben von nativer Installation und realer Nutzung getrennt. Sie belegen weder
universelle Laufzeit-/Plattformunterstützung noch Langzeitstabilität.

Grenzen: 8.000.000 Bytes je Original, 10.000 Datensätze, 16.000.000 Bytes je
Verlauf und 32.000.000 Bytes je Projektion. Kapazitätsfehler melden; nichts wird
verdrängt/abgeschnitten. Große Register können eine separat geprüfte Teilung
benötigen. Derselbe Dateieigentümer kann Dateien und Hashes neu schreiben:
dies ist Nachverfolgungs-/Ablehnungslogik, keine ACL oder digitale Signatur.
Quellenherkunft, Interpretation, Belegkorrektheit, Benutzerverständnis oder
wissenschaftliche Wahrheit werden nicht bewiesen. Keine automatische Erfassung,
Aufgabenausführung, externe Übertragung, Telemetrie, Hooks, MCP-Server oder
Dauerüberwachung. Nutzen außerhalb beobachteter Prüfungen, Kostenersparnis und
künftige Modellverbesserung bleiben ungemessen.

## Autor, Herkunft, Haftungshinweis und Lizenz

Unter der Leitung von Gunwoo Park unterstützte KI die Ausarbeitung, Redaktion und Übersetzung.

Projekt und konzeptionelle Leitung: **Gunwoo Park**. Die Übersetzungen werden
manuell gepflegt. Die semantische Prüfung und der Befehlsabgleich belegen weder
eine muttersprachliche Prüfung noch eine Zeilenprüfung durch Menschen. Private
Anfragen, Profiles, Transkripte und Belege bleiben beim Zielprojekt.

[LICENSE](LICENSE) enthält die unveränderte MIT-Erlaubnis mit maßgeblichem
englischem Urheber-/Erlaubnisvermerk. Sie gilt für projekteigene Dokumentation,
Code, Skills, Skripte, Vorlagen, Assets, Tests und versteckte Metadaten unter
diesem Paket, sofern keine ausdrückliche engere Lizenz etwas anderes bestimmt.
Sie gewährt keine Rechte an Zielprojektaufzeichnungen, Fremdabhängigkeiten,
Marken oder Diensten. Den Vermerk mit eigenständig kopierten wesentlichen Teilen
behalten. Quellvorbereitung veröffentlicht nichts. Ergebnisse können Fehler
enthalten; MIT-Gewährleistungs-/Haftungsregeln gelten vorbehaltlich zwingenden
Rechts. Diese Erläuterung fügt weder Nutzungsbeschränkung noch berufliche,
rechtliche oder wissenschaftliche Zertifizierung hinzu.
