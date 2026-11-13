# Workbench Plugins

[Englisch](README.md) · [Deutsch](README.de.md) · [한국어 (Koreanisch)](README.ko.md)

Dies ist die vollständige, KI-übersetzte deutsche Ausgabe der englischen
[README-Quelldatei](README.md). Die deutsche und die koreanische Seite werden
manuell zusammen mit dieser Quelle gepflegt. Technische Namen und ausführbare
Kennungen behalten ihre englische Form. Verlinkte Protokoll-, Nachweis- und
Rechtsdokumente, die als englisch gekennzeichnet sind, werden separat gepflegt.

Prüfnachweise:
[Verträge und Nachweise für Projektmigration und Wissensupdates (Englisch)](verification/project-knowledge-v1/README.org) ·
[Testverträge, kritische Testprüfung und aktuelle Protokolle (Englisch)](verification/2026-11-13/README.org) ·
[frühere Startprüfungen und ihre Grenzen (Englisch)](verification/2026-11-12/README.org).

> [!NOTE]
> **Testphase**
>
> Die aktuelle Testkonfiguration des Projekts ist **GPT-6.1 Sol mit dem Denkaufwand Extra High (`xhigh`)**. Profilwiederherstellung (Profile recovery) und Speichern vor dem Gesprächsabschluss (Conversation closure) können längere Denkphasen erfordern und viel Zeit sowie Nutzungskontingent beanspruchen. Die lokale Verbindungseinführung (Connection guide) startet keinen Modellturn. Optimierungen sind nach der Stabilisierung des Pakets geplant; Erhalt und zuverlässige Wiederherstellung der Profilinformationen (Profile information) haben Vorrang. Siehe den [Optimierungsplan (Englisch)](wb-session-protocols/OPTIMIZATION.org).

**Projektautor und Ablaufkonzept: Gunwoo Park**  
**KI-generierter Text (AI-generated text)**  
Werkzeug für die Dokumentüberarbeitung: **OpenAI Codex**; genaues Überarbeitungsmodell nicht verifiziert · 2026-11-13.
Früher dokumentiertes Modell der englischen Quelle: OpenAI `gpt-6.1-sol`; das genaue Übersetzungsmodell ist nicht verifiziert.

## Deutsch

Dokumentzuständigkeiten: README.md ist die gepflegte englische Quelle der
öffentlichen Einführung; diese Seite ist ihre vollständige deutsche Übersetzung.
README.org dient der Navigation. Interne Protokolle verwenden bevorzugt Org.
Markdown-Einstiegsdokumente für Agenten verlangen ausdrücklich das Öffnen der
jeweiligen Org-Quellen; Links allein werden nicht automatisch geladen. Siehe
[Dokumentzuständigkeit (Englisch)](PACKAGING.org#documentation-owners-and-formats).

Die Kommunikation aus Nutzersicht ist während der gesamten Arbeit eine fest
zugeordnete Verantwortung. Standardmäßig übernimmt sie der integrierende Agent:
tatsächliche Änderungen und ihre Bedeutung kurz erklären und auf Nachfrage die
relevanten Arbeiten, Belege und offenen Punkte erläutern. Vor Anwendung dieser
Rolle das [Communication-Agent-Protokoll (Englisch)](COMMUNICATION.org) lesen und
ausdrücklich in die Anweisungen des Anwenderprojekts einbinden. Dies ist eine
Vorgabe der Sammlung, kein installiertes Upgrade, neues Plugin oder automatischer
Hintergrundagent.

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
| [wb Session Protocols (Englisch)](wb-session-protocols/README.org) | 0.5.0 | Ein Profil (Profile) auswählen oder ausdrücklich wechseln, Aufzeichnungen bewahren und einen geprüften Gesprächsabschluss (Conversation closure) vorbereiten. |
| [wb Security Intake (Englisch)](wb-security-intake/README.org) | 0.2.2 | Neue Pakete, Skills, Prompts und Anweisungen vor der Übernahme prüfen; die Integration nachprüfen. |
| [wb Plugin Installer (Englisch)](wb-plugin-installer/README.org) | 0.2.3 | Autorisierte Installationen planen und vorbereiten (Staging), anschließend die native Installation und die Anwendung des installierten Pakets prüfen. |
| [wb Protocol to Plugin (Englisch)](wb-protocol-to-plugin/README.org) | 0.2.2 | Ein wiederverwendbares, kontextbezogenes Protokoll als eigenständiges Paket extrahieren. |
| [wb Publication Support (Englisch)](wb-publication-support/README.org) | 0.4.3 | Publikationsdokumentation, Herkunftsnachweise und Lizenzierung vorbereiten; angeforderte KI-Prüfungen aus Nutzer-/Lesersicht sowie technischer und rechtlicher/lizenzbezogener Sicht zusammenführen. |
| [wb Test Protocols](wb-test-protocols/README.md) | 0.1.0 | Verhaltensorientierte Tests entwerfen, schwache Prüfkriterien hinterfragen und eingegrenzte Prüfaussagen mit reproduzierbaren Protokollen verbinden. |
| [wb Project Knowledge](wb-project-knowledge/README.md) | 0.1.0 | Projektwissen mit Inventar migrieren und ausdrücklich angeforderte Updates anhand der tatsächlichen Ausgangsbasis durchführen; portable Historie, Herkunft und zielseitige Konfliktentscheidungen erhalten. |

Dies sind Quellversionen. Eine bestehende Installation kann bis zu einer
geprüften Aktualisierung eine frühere Ausgabe behalten. Der angefragte Name
`publication_support` wird gemäß der Kennungskonvention der Sammlung als
`wb-publication-support` registriert.

Quelle 0.5.0 unterstützt einen ausdrücklich angeforderten Profilwechsel (Profile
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
(Linux/POSIX)**. Bei ausgewähltem `startup_summary` sieht Quelle 0.4.7 in einer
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
$wb-publication-support:publication-support Erstelle für ./my-package englische, deutsche und koreanische Dokumentation mit tatsächlichen Autor-/Modellangaben, gewählter Lizenz und Beispielen.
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
und verwendet Linux-Standardschriftpfade. wb Security Intake und wb Publication
Support sind deklarative Anleitungen, keine Scanner oder Zugriffskontrollen zur
Laufzeit. Bei einem abrupten Abbruch ist eine abschließende Profilübergabe
(Profile handoff) nicht garantiert. Siehe [Paketkonventionen (Englisch)](PACKAGING.org).

### Urhebernennung, Haftungsausschluss und Lizenz

Die obige Autorennennung bezeichnet das Projektkonzept und die Ablaufgestaltung.
Der Dokumentationstext ist KI-generiert. Diese Fassung wurde am 2026-11-13 mit
OpenAI Codex überarbeitet; das genaue Übersetzungsmodell ist nicht verifiziert.
Das früher für die englische Quelle dokumentierte Modell war `gpt-6.1-sol`;
dies ist keine bestätigte Modellangabe für diese Übersetzung. Diese Hinweise belegen keine menschliche
Prüfung. Die ursprünglichen Modelle älterer Dateien wurden nicht dateiweise
erfasst; siehe das [Herkunftsverzeichnis (Englisch)](DOCUMENTATION_PROVENANCE.json).
KI-Texte, Übersetzungen und Beispiele können Fehler oder Auslassungen enthalten;
sie müssen anhand des tatsächlichen Pakets und der jeweiligen Umgebung geprüft
werden. Sicherheit oder verlustfreier Betrieb werden nicht garantiert. Eine
Verbindung zu OpenAI oder eine Empfehlung durch OpenAI wird nicht behauptet.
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
