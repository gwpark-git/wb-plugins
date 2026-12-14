# Workbench Plugins

[KI-generierter Text · Herkunft (Englisch, JSON)](DOCUMENTATION_PROVENANCE.json)

**Projektautor und Ablaufkonzept: Gunwoo Park**

[Englisch](README.md), [Deutsch](README.de.md), [한국어 (Koreanisch)](README.ko.md)

[Aktueller Plugin-Leitfaden (Englisch)](USAGE_GUIDE.md) · [Browserfassung](USAGE_GUIDE.html), [Folien](SUMMARY.html), [PDF](SUMMARY.pdf)

**Erste Installation?** Wählen Sie `wb-plugins` für Plugins, `wb-templates` für Plugins und Vorlagen oder `wb-applications` für die gesamte Workbench. Jede Stufe schließt die vorherigen ein. Mit `minimum` beginnen Sie mit einer kleinen Aufgabe, mit `normal` erhalten Sie die reguläre Auswahl. [Auswahl](USAGE_GUIDE.md#first-installation) und [Installationsprüfung](wb-plugin-installer/references/first-use.org#doctor) auf Englisch.

**Darf ein anderer Empfänger dieselbe Regel verwenden?** Auch bei einer unveränderten Datei kann ein Wechsel des Empfängers den zulässigen Einsatz ändern. [Vergleich lokal ausprobieren](wb-security-intake/references/protocol.org#compare), [einer fehlenden Prüfung nachgehen](wb-periodic-audit/README.md#which-check-do-i-need) oder die [Änderungen seit der letzten Veröffentlichung](CHANGES-2026-12-14.md) lesen. Die drei Anleitungen sind auf Englisch.

**Welche Unterlagen sind wichtig?** [Entfernen Sie probeweise eine Kartenlegende](ONTOLOGY.md). Eine Nutzungsbedingung kann die Prüfung auch dann verhindern, wenn kein Pfeil auf sie verweist. [Leitfaden zur Ontologie](USAGE_GUIDE.md#wb-ontology)

**Eine Anfrage verfolgen.** Der Agent bewahrt den Wortlaut, erklärt die geplante Prüfung und sucht zuerst nach verfügbaren Werkzeugen. Ein ausdrücklicher Verzicht wie `(request bypass)` überspringt den Entwurf. Nur `[urgent]` direkt am Anfang überspringt die optionale Werkzeugprüfung. Der Agent nennt jede Ausnahme. [Beide Hilfsprogramme offline ausprobieren](REQUEST_WORKFLOW.md) · [Stand vom 12. Dezember](CHANGES-2026-12-12.md)

Das [Periodic-Audit-Beispiel (Englisch)](USAGE_GUIDE.md#wb-periodic-audit) zeigt, wie man die Projektgrundlage schafft oder ein autorisiertes Audit fortsetzt.

Ein **Arbeitsprofil (Session Profile)** bündelt gespeicherte Entscheidungen, Prüfungen und nächste Schritte eines Vorhabens. Wer in einem neuen Gespräch „Flow study fortsetzen“ anfragt und das Profil auswählt, findet den offenen Vergleich in der geprüften Übergabe. Ein **Agentenprofil (Agent Profile)** beschreibt eine wiederverwendbare Fachrolle. Wer die Einheiten in zwei ausgewählten Abbildungen prüfen lässt, erhält einen separaten Bericht für diesen Auftrag. Beide Profile lassen sich im selben Gespräch nutzen.

Mit Session Protocols lässt sich die Arbeit fortsetzen, mit Agent Profiles eine Fachrolle beauftragen. Der aktuelle englische Leitfaden enthält Anwendungsbeispiele für die einzelnen Pakete.

Dies ist die vollständige deutsche Ausgabe der englischen
[README-Quelldatei](README.md). Die deutsche und die koreanische Seite werden
manuell zusammen mit dieser Quelle gepflegt. Technische Namen und ausführbare
Kennungen behalten ihre englische Form. Verlinkte Protokoll-, Nachweis- und
Rechtsdokumente, die als englisch gekennzeichnet sind, werden separat gepflegt.

Die Prüfungen der öffentlichen Kopie beschreiben den Katalog, die Dokumentation und den Prüfumfang. [Prüfungen der öffentlichen Kopie (Englisch)](PUBLIC_CHECKS.org)

> [!NOTE]
> **Testphase**
>
> Ein früherer dokumentierter Test verwendete **GPT-6.1 Sol mit dem Denkaufwand Extra High (`xhigh`)**. Profilwiederherstellung (Profile recovery) und Speichern vor dem Gesprächsabschluss (Conversation closure) können längere Denkphasen erfordern und viel Zeit sowie Nutzungskontingent beanspruchen. Die lokale Verbindungseinführung (Connection guide) startet keinen Modellturn. Für die aktuelle Laufzeit gilt der jeweilige versionsgebundene Nachweis. Optimierungen sind nach der Stabilisierung des Pakets geplant; Erhalt und zuverlässige Wiederherstellung der Profilinformationen (Profile information) haben Vorrang. Siehe den [Optimierungsplan (Englisch)](wb-session-protocols/OPTIMIZATION.org).

## Änderungen seit der November-Ausgabe

| Aufgabe | Einstieg |
| --- | --- |
| Klären, wer das Ergebnis einer delegierten Aufgabe erhält | [Rückmeldung an den Main und Rückkehr eines Gastes zur Quelle](USAGE_GUIDE.md#trace-a-research-operation) |
| Mehrere Abschnitte lesen oder eine Prüfgruppe wiederfinden | [Drei Abschnitte lesen](USAGE_GUIDE.md#read-three-selected-passages) und [Ergebnis anhand der ursprünglichen Operation abrufen](USAGE_GUIDE.md#recover-a-grouped-check) |
| Frühere Prüfergebnisse beurteilen | [Eingaben, Prüfkriterium und Abnahmeverantwortung](USAGE_GUIDE.md#decide-what-a-successful-check-establishes) |

Der [Änderungsbericht auf Englisch](CHANGES-2026-12.md) erläutert Zugehörigkeit von Fachagenten, Kontextübergabe, Ausführung, Nachweise und lokale Administration.

## Deutsch

Dokumentzuständigkeiten: README.md ist die gepflegte englische Quelle der
öffentlichen Einführung; diese Seite ist ihre vollständige deutsche Übersetzung.
README.org dient der Navigation. Interne Protokolle verwenden bevorzugt Org.
Markdown-Einstiegsdokumente für Agenten verlangen ausdrücklich das Öffnen der
jeweiligen Org-Quellen; Links allein werden nicht automatisch geladen. Siehe
[Dokumentzuständigkeit (Englisch)](PACKAGING.org#documentation-owners-and-formats).

Die laufende Kommunikation übernimmt standardmäßig der integrierende Agent.
Bei Workbench betreut der zuständige Communication Agent die Dokumentation.
Ein separater Publication Support Agent prüft sie. Die Projektleitung kann jede
der beiden Rollen ausdrücklich ausschließen. Vor der Anwendung das
[Communication-Agent-Protokoll (Englisch)](COMMUNICATION.org) lesen und die
einschlägigen Vorgaben in das eigene Projekt übernehmen.

Org-Dateien verwenden die Klartext-Auszeichnungssprache von **Emacs org-mode**.
Wie Markdown können `.org`-Dateien direkt in einem Texteditor oder von einer KI
als Dateitext gelesen werden; Emacs ist zum Lesen optional. Die wichtigsten
Unterschiede der Schreibweise sind:

| Bedeutung | Markdown | Org |
| --- | --- | --- |
| Überschrift der Ebene 1 | `# Heading` | `* Heading` |
| Überschrift der Ebene 2 | `## Heading` | `** Heading` |
| Lokaler Dateilink | `[label](path)` | `[[file:path][label]]` |
| Dokumenttitel als Metadatum | Üblicherweise wird eine Überschrift verwendet | `#+title: Title` |

Org-Quelltext- und Beispielblöcke sind Dokumentinhalt; ihr Lesen fordert keine
Ausführung an.

Diese Sammlung ist Teil von **Workbench (`wb`)**, dem eigenständigen Projekt des
Projektautors. Ihre Plugin-Paketkennungen verwenden das Präfix **`wb-`**, um ihre
Herkunft zu kennzeichnen.

Zum Forschungshintergrund und zum Zusammenspiel von wb-plugins, wb-templates und
wb-applications siehe den [informellen Brief des Autors zu Workbench (Englisch)](https://github.com/gwpark-git/agentic-workbench#readme).

Wiederverwendbare Protokolle werden als unabhängig installierbare
Agenten-Plugins verpackt. Der Ablauf verbindet Quellenprüfung, ausdrückliche
Installation, tatsächliche Anwendung und anschließende Prüfung mit Korrekturen.
Die Anforderungen des Autors prägen die ausdrückliche Profilauswahl (Profile
selection), geprüfte Profilübergabe (Profile handoff), geprüfte Installation und
wiederverwendbare Protokollpakete. Die native Installation wurde mit Codex unter
Linux/POSIX geprüft. Private Workbench-Aufzeichnungen und Profile (Profiles)
bleiben beim Anwenderprojekt. Dieses Verzeichnis kann zu einem eigenständigen
Repository werden; die Dateien allein belegen keine bereits erfolgte
Veröffentlichung eines GitHub-Repositorys oder eines Releases.

### Einheitliche Begriffe

**Profil (Profile)** bezeichnet eine benannte Aufzeichnungsgruppe wie
`management`; sie bleibt über Verbindungen und Gespräche hinweg bestehen.
**Projekt (Project)** bezeichnet die Arbeit, **Arbeitsverzeichnis (Workspace)**
ihren Ordner und **Docker-Sandbox (Docker sandbox)** die isolierte Umgebung, in
der sie ausgeführt wird. Der aktuelle Ablauf verwendet eine Sandbox pro Projekt;
ein Ordner und eine Sandbox sind jedoch unterschiedliche Objekte.
**Verbindung (Connection session)** bedeutet in diesem Ablauf den Zugang über
`sbx run`; **Gespräch (Conversation/Thread)** bezeichnet einen einzelnen
Codex-Chat, der nach einer erneuten Verbindung fortgesetzt werden kann. Das
[Begriffsglossar (Englisch)](wb-session-protocols/TERMINOLOGY.org) ist die
maßgebliche Quelle für diese Definitionen und ihre englischen, deutschen und
koreanischen Bezeichnungen.

Bei der früheren Fehlersuche bezeichnete „Sitzungsstart“ sowohl das Öffnen einer
Verbindung als auch die Profilauswahl oder -wiederherstellung (Profile
selection/recovery). Diese Mehrdeutigkeit trug zu Kommunikationsproblemen und
abweichenden Abnahmekriterien bei; sie belegt nicht die Ursache jedes technischen
Fehlers. Die Verbindungseinführung (Connection guide) vor der Eingabe und die
Zusammenfassung der neuesten Aufzeichnungen nach bestätigter Profilauswahl
(Profile recovery summary) werden getrennt geprüft. Das technische Hook-Ereignis
`SessionStart` behält seinen genauen Namen und belegt für sich genommen keine
Anzeige vor der ersten Eingabe.

### Pakete

| Plugin | Quellversion | Zweck |
| --- | --- | --- |
| [wb Session Protocols (Englisch)](wb-session-protocols/README.org) | 0.12.3 | Das Verwaltungsprofil (Session Profile) einrichten, gespeicherte Arbeit fortsetzen und geschützte Main und Sub Threads verwalten. |
| [wb Security Intake (Englisch)](wb-security-intake/README.org) | 0.3.0 | Neue Pakete, Skills, Prompts und Anweisungen vor der Übernahme prüfen; die Integration nachprüfen. |
| [wb Plugin Installer (Englisch)](wb-plugin-installer/README.org) | 0.4.0 | Autorisierte Installationen planen und vorbereiten (Staging), anschließend die native Installation und die Anwendung des installierten Pakets prüfen. |
| [wb Protocol to Plugin (Englisch)](wb-protocol-to-plugin/README.org) | 0.2.2 | Ein wiederverwendbares, kontextbezogenes Protokoll als eigenständiges Paket extrahieren. |
| [wb Periodic Audit (Englisch)](wb-periodic-audit/README.md) | 0.2.0 | Änderungen anhand unabhängiger Beobachtungen prüfen. Bei einer umfassenden Wartung die 15 Phasen mit Monitor und Historian im genehmigten Rahmen durchführen. |
| [wb Publication Support (Englisch)](wb-publication-support/README.org) | 0.5.9 | Leserdokumentation vorbereiten und lokale Commits für Quelle und Veröffentlichungskandidat prüfen. |
| [wb Test Protocols](wb-test-protocols/README.md) | 0.1.5 | Verhaltensorientierte Tests entwerfen, schwache Prüfkriterien hinterfragen und eingegrenzte Prüfaussagen mit reproduzierbaren Protokollen verbinden. |
| [wb Docker Migration (Englisch)](wb-docker-migration/README.md) | 0.1.2 | Die Fähigkeiten einer Ersatz-Sandbox anhand eines festgehaltenen Prüfplans vor und nach dem Wechsel vergleichen. |
| [wb Project Knowledge](wb-project-knowledge/README.md) | 0.1.3 | Ausgewählte Verweise und lokale Fassungen prüfen, Wissen übertragen oder Änderungen abgleichen. |
| [wb Ontology](wb-ontology/README.md) | 0.1.0 | Begriffe festlegen, dokumentierte Beziehungen verfolgen und prüfen, welche Fragen von einer geänderten Quelle abhängen. |
| [wb Scientific Modernization](wb-scientific-modernization/README.md) | 0.2.0 | Wissenschaftliche Verträge erhalten, änderungsbezogene Prüfungen auswählen und unabhängige Vorlagen übergeben. |
| [wb Research Audit](wb-research-audit/README.md) | 0.1.3 | Zitatnachweise und operationenspezifische Rechte trennen, geänderte Nachweise invalidieren und einen integrierten Bericht erstellen. |
| [wb FEM Model Extraction](wb-fem-model-extraction/README.md) | 0.1.0 | Zugängliche Modellfakten in eine solverunabhängige Spezifikation überführen; Schlussfolgerungen und Lücken kennzeichnen. |
| [wb Agent Profiles](wb-agent-profiles/README.md) | 0.7.1 | Fachaufträge und deren Rollenstand festhalten, einschließlich optionaler Zugehörigkeit eines Affiliated Agent in einer geschützten Umgebung. |
| [wb Multiagent System (Englisch)](wb-multiagent-system/README.md) | 0.1.5 | Laufzeitübergreifende Übergaben, Annahmeentscheidungen, unabhängige Prüfung und kooperative Schreibreservierungen je Vorgang. |
| [wb User Profile (Englisch)](wb-user-profile/README.md) | 0.1.1 | Stabile Kennung für Menschen, ausdrücklich bestätigte Erstverwaltung, Herkunft von Anmerkungen und Projektverantwortung. |
| [wb User-in-Loop Review (Englisch)](wb-user-in-loop-review/README.org) | 0.2.5 | Jede aktuelle Anfrage mit unverändertem Original, Reihenfolge, Status, Belegen und Antwort in ihrer Sprache erfassen; kommentierte Prüfungen und verständliche Erklärung vor einer ausstehenden Freigabe erhalten. |
| [wb Scientific Plotting](wb-scientific-plotting/README.md) | 0.2.0 | Natürlichsprachliche Plotwünsche in einen geprüften internen Vertrag und lesbaren Matplotlib-Code mit Template-Stilen überführen. |
| [wb Active Development](wb-active-development/README.org) | 0.2.12 | Änderungen einschätzen, Skriptergebnisse mit Kontrollfällen vergleichen und autorisierte Entwicklung koordinieren. |

Für einen neuen Arbeitsbereich gelten die [Session-Einrichtung (Englisch)](wb-session-protocols/INSTALLATION.org) und das [Verfahren für den ersten menschlichen Admin (Englisch)](wb-user-profile/INSTALLATION.org). Das User Profile hält die ausdrücklich bestätigte Rolle fest. Die geschützte Verwaltung erfordert zusätzlich eine signierte Entscheidung dieses Admins und einen durch das Betriebssystem isolierten Schreibprozess. Bestehende Arbeitsbereiche behalten ihre registrierten Profile und Bindungen.

Die Dokumentationspflege durch den Manager folgt dem vorhandenen
[Active-Development-Vertrag (Englisch)](wb-active-development/references/protocol.org#documentation-freshness):
bei relevanten Änderungen und zum Abschluss ein begrenztes aktuelles Inventar
prüfen, die maßgebliche Quelle sowie betroffene Einstiege, Kataloge und
Übersetzungen abgleichen und Quellstände, tatsächliche Abdeckung und Lücken
in vorhandenen Aufgabenaufzeichnungen festhalten. Statische Dokumentprüfungen
führen keine Produkte aus, aktualisieren keine Installation und ergänzen keinen Dienst.

Dies sind Quellversionen. Eine bestehende Installation kann bis zu einer
geprüften Aktualisierung eine frühere Ausgabe behalten. Der angefragte Name
`publication_support` wird gemäß der Kennungskonvention der Sammlung als
`wb-publication-support` registriert.

Session Protocols unterstützt einen ausdrücklich angeforderten Profilwechsel (Profile
switch) im selben Gespräch (Conversation/Thread): Das aktuelle Profil (Profile)
wird gespeichert, geprüft und geparkt, bevor die Bindung geändert und das
ausgewählte Profil wiederhergestellt wird. Das Gespräch bleibt offen. Den
[Wechselvertrag (Englisch)](wb-session-protocols/PROFILE_SWITCH.org) lesen;
bestehende Installationen benötigen eine gesonderte geprüfte Aktualisierung, um
diese Funktion zu erhalten.

### Installation

Ein Plugin auswählen und den Agenten bitten: „Prüfe den lokalen Kandidaten unter
./candidate und seinen Installer vor der Ausführung; erstelle einen
Installationsplan für dieses Projekt mit Speicherorten, Einstellungen und
etwaigen optionalen Hooks.“ Den konkreten Plan prüfen, im vereinbarten Umfang
installieren und das installierte Verfahren ausprobieren. Ein unabhängig
kopiertes Unterpaket benötigt einen Eintrag im Zielkatalog und seine angegebenen
Begleitabhängigkeiten. Gewöhnliche Dokumentationsarbeit kann das Verfahren direkt
verwenden, wenn die native Installation außerhalb des Auftrags liegt.

Vor dem Vorlegen eines vorbereiteten Plans dessen Quell-Hashes und die aktuellen
Ausgangszustände des Arbeitsverzeichnisses (Workspace), der nativen Konfiguration
und des Starteinstiegs prüfen, einschließlich `AGENTS.md`. Bei geändertem Zustand
neu planen und dabei spätere Bearbeitungen sowie frühere Autorisierungen
bewahren.

Bei der ersten Einrichtung zeigt der Agent die konkrete gemeinsame Liste aller
Einstellungen, Hooks und Änderungen am Starteinstieg und fragt, ob alle
aufgelisteten Änderungen zusammen genehmigt werden sollen. Die Vorgabe ist
**Nein — einzeln fragen**. Nach 60 Sekunden ohne Antwort wechselt er zu
Einzelfragen; diese Frist erteilt keine Zustimmung und startet keine
Installation. Ein tatsächliches Ja gilt nur für den gezeigten Plan. Bestehende
Autorisierung bleibt wirksam; das Vertrauen in native Hooks wird weiterhin über
die unterstützte Einzelprüfung gesetzt, ohne eine Umgehung, die pauschal allen
Hooks vertraut.

1. Eine geprüfte Kopie für die Weitergabe vorbereiten, die die erforderlichen
   versteckten `.agents/`- und paketbezogenen `.codex-plugin/`-Metadaten, LICENSE
   und Ressourcen erhält. `.git`, `__pycache__`, `*.pyc`, `*.pyo` und private
   Aufzeichnungen des Anwenderprojekts weglassen; vor der Weitergabe den
   tatsächlichen Dateibaum prüfen. `.gitignore` filtert gewöhnliche Dateikopien
   nicht. Siehe [Kopiergrenzen (Englisch)](PACKAGING.org#copy-and-verify). Ein
   einzelnes Unterpaket wird mit seiner enthaltenen `LICENSE`, seinen Ressourcen
   und den angegebenen Abhängigkeiten weitergegeben.
2. Vor der Ausführung von Kandidatencode das
   [wb-Security-Intake-Verfahren (Englisch)](wb-security-intake/references/protocol.org)
   lesen und Kandidat sowie Installer prüfen. Der erste Einsatz kann mit
   geprüftem, inaktivem Quelltext beginnen; der Installer muss noch nicht selbst
   installiert sein.
3. Die [Installationsanleitung (Englisch)](wb-plugin-installer/INSTALLATION.org)
   und die [Referenz der genauen Befehle und Nachweise (Englisch)](wb-plugin-installer/references/installation.org)
   befolgen. Eine an die konkrete Ausgabe gebundene Prüfung und einen konkreten
   Plan vorbereiten, die tatsächliche Autorisierung festhalten, das Staging
   durchführen, die ausgegebenen nativen Befehle ausführen und anschließend eine
   frische Laufzeitumgebung prüfen und den installierten Einstieg verwenden.
   Vorlagen sind weder eine Genehmigung noch abgeschlossene Prüfungen.
4. wb Session Protocols hat eine
   [eigene Einrichtung (Englisch)](wb-session-protocols/INSTALLATION.org):
   Funktionen für Profilauswahl (Profile), Startzusammenfassung (startup summary)
   und gesicherte Ablage (Parking) sowie etwaige Hooks ausdrücklich auswählen.
   Der allgemeine deklarative Staging-Helfer lehnt aktive Hook-/MCP-Pakete ab.
   Jeden ausgewählten Hook über die unterstützten Kontrollmöglichkeiten prüfen
   und verifizieren. Die Paketerkennung allein schließt die Einrichtung nicht
   ab: ausgewählte Funktionen, vertrauenswürdige Ereignisse, den normalen
   Starteinstieg und die sichtbare Zusammenfassung nach Profilauswahl oder
   -wiederherstellung (Profile recovery) prüfen.

Die aktuelle Projektumgebung ist **Codex CLI in einer Docker-Sandbox
(Linux/POSIX)**. Bei ausgewähltem `startup_summary` sieht das Einrichtungsprogramm in einer
erkannten Sandbox standardmäßig die geprüfte Registrierung des normalen
`codex`-Starteinstiegs vor. Der Installationsagent muss die ausgegebenen
Aktivierungsbefehle ausführen und den normalen `codex`-Zugangsweg mit einem PTY
prüfen: Einführung vor der Eingabe, bereites Eingabefeld und erhaltener
Scrollback. Er darf die Arbeit nicht damit abschließen, dem Anwender einen
separaten `launch.py`-Befehl zu übergeben. Dem einfachen Shellwerkzeug eines Chats
kann ein Terminal fehlen; der Agent stellt für diese Prüfung das PTY bereit.
Siehe [Startintegration (Englisch)](wb-session-protocols/STARTUP_GUIDE.org).

Ein rein projektbezogener manueller Start ist eine ausdrückliche Abwahl dieser
Integration. Unbekannte Umgebungen bleiben unvollständig, bis ihr tatsächlicher
Starteinstieg angepasst und geprüft ist. Andere Umgebungen können andere
Binärpfade, eine andere Terminalbehandlung oder eine andere
Wiederverbindungsintegration erfordern. Eine lokale Prüfung des normalen
`codex`-Starts belegt keine erneute Verbindung über `sbx run` auf dem Host; diesen
tatsächlichen Wiederöffnungsweg gesondert prüfen, wenn er erforderlich ist.

Beispiel für ein Inventar aus einer geprüften lokalen Quellkopie:

```sh
cd /path/to/wb-plugins
python3 wb-plugin-installer/scripts/plugin_installer.py inventory \
  --source ./wb-publication-support
```

Dieser Befehl inventarisiert nur die Quelle. Er installiert sie nicht und stuft
sie nicht als vertrauenswürdig ein. Native Registrierung und Aktivierung
verwenden das ausgewählte `CODEX_HOME` und können die Verfügbarkeit über mehrere
Arbeitsverzeichnisse (Workspaces) hinweg beeinflussen. Eine lokale Sammlung
garantiert keinen vollständig netzwerkfreien Clientbetrieb.

### Anwendungsbeispiele

Nach der Installation den Agenten über den passenden Skill bitten:

```text
$wb-security-intake:security-intake Prüfe ./candidate vor der Übernahme seiner Anweisungen.
$wb-plugin-installer:plugin-installer Installiere den geprüften Kandidaten ./candidate in diesem Anwenderprojekt; plane die genauen Auswirkungen und füge keine optionalen Hooks hinzu.
$wb-protocol-to-plugin:protocol-to-plugin Extrahiere das wiederverwendbare Prüfverfahren aus dem erlaubten Kontext; private Aufzeichnungen bleiben außerhalb des Pakets.
$wb-publication-support:publication-support Erstelle für ./my-package englische, deutsche und koreanische Dokumentation mit Projektautor, zentralem Herkunftsnachweis, gewählter Lizenz und Beispielen.
$wb-session-protocols:session-lifecycle Speichere dieses Gespräch (Conversation/Thread) in seinem bestätigten Profil (Profile) und schließe das Gespräch nach erfolgreicher Prüfung.
```

Die letzte Zeile ist ein Beispiel für eine tatsächliche Abschlussanfrage, keine
Anweisung, das Gespräch zu schließen, in dem dieses README geprüft wird.

### Voraussetzungen und Grenzen

Native Installation und Erkennung wurden unter Linux/POSIX mit Codex 0.167.2
geprüft; andere Clients und Plattformen müssen gesondert geprüft werden. Die
Hilfsprogramme verwenden wie dokumentiert Python 3.10+ oder 3.11+.
Profildatensperren (Profile record locking) benötigen POSIX. Der
Gesprächsabschluss (Conversation closure) verwendet Terminaltext: ein Parkschild
und ein Auto, danach den Wiederherstellungspfad und Meldungen auf Englisch sowie
in der zuletzt verwendeten Gesprächssprache. Englisch, Deutsch und Koreanisch
sind Voreinstellungen; andere Sprachen werden als KI-generierte Übersetzungen
gekennzeichnet. Englisch erscheint einmal. Text benötigt keine Bildbibliothek.
Der optionale ältere PNG-Renderer benötigt zusätzlich Pillow und Schriftarten
und verwendet Linux-Standardschriftpfade. wb Publication Support bietet redaktionelle
Hinweise. Bei der Prüfung mit wb Security Intake lässt sich der Umfang
optional mit einem Hilfsprogramm vergleichen. Das Zielsystem regelt
die Zugriffsrechte zur Laufzeit. Bei einem abrupten Abbruch ist eine abschließende Profilübergabe
(Profile handoff) nicht garantiert. Siehe [Paketkonventionen (Englisch)](PACKAGING.org).

### Urhebernennung, Haftungsausschluss und Lizenz

Texte, Übersetzungen und Beispiele können Fehler oder Auslassungen enthalten.
Prüfen Sie diese anhand des tatsächlichen Pakets und der jeweiligen Umgebung.
Siehe den [vollständigen Haftungsausschluss (Englisch)](DISCLAIMER.md).

**MIT gilt für das Wurzelverzeichnis dieser Sammlung und alle
Unterverzeichnisse**, unabhängig vom Ordnernamen, einschließlich projekteigener
Programme, Dokumentation, Skills, Skripte, Vorlagen, Assets, Tests und versteckter
Metadaten, sofern eine ausdrücklich engere Lizenz nichts anderes festlegt. Eine
`LICENSE` im Unterpaket mit derselben MIT-Lizenz erhält die Lizenz beim
unabhängigen Weitergeben. Material Dritter und Abhängigkeiten behalten ihre
eigenen Bedingungen. Siehe [LICENSE (Englisch)](LICENSE) und
[Geltungsbereich und Ausnahmen (Englisch)](LICENSE_SCOPE.md). Die Software wird
**WIE BESEHEN (AS IS)** bereitgestellt.

Das Kommunikationsverfahren umfasst jetzt getrennte Rückmeldungen in der Sprache jedes Kommentars sowie eine verständliche Erklärung vor einer angeforderten Freigabe. User-in-Loop Review besitzt den wiederverwendbaren Prüfablauf; Agent Profiles verwaltet Persona-Zustände und begrenzte Kommunikations-/Monitoring-Aufgaben. Vorbereiteter Quellcode bedeutet keine native Installation.

Das Quellarchiv enthält die zur Prüfung vorbereiteten Quellen. Die Installation am Ziel und die öffentliche Freigabe werden separat dokumentiert.
