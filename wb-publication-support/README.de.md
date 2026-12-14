# wb Publication Support

[KI-generierter Text (AI-generated text)](#details-zur-ki-erstellung)

[English (Englisch)](README.md), [Deutsch](README.de.md), [한국어 (Koreanisch)](README.ko.md)

Teil von Workbench (`wb`), einem unabhängigen Projekt. Paket-ID: `wb-publication-support`;
Quellversion: **0.5.9**. Die Vorbereitung des Quellpakets aktualisiert keine
installierte Ausgabe.

Erstellt vollständige mehrsprachige Repository-Dokumentation mit Autor- und
KI-Herkunft, Beispielen, Haftungshinweisen und Lizenzumfang. Der neue Skill
`documentation-system` ergänzt wiederverwendbare Handbücher, Tutorials,
Referenzen, Websites, Folien und Evidenzberichte mit optionaler Verhaltensprüfung.
Der vorhandene Skill `publication-support` und sein Selektor bleiben verfügbar.

Die [Quellprüfung (Englisch)](references/documentation-system.org#source-unit-documentation-review) umfasst Code, Skripte, Konfiguration und Daten vor der öffentlichen Bereitstellung.

Bei Git-verwalteter Vorbereitung die lokalen Quell- und Kandidaten-Commits prüfen und ihre genauen Kennungen im Rahmen der Projektbefugnis festhalten. [Git](references/protocol.org#git-commit-and-candidate-identity)

Nach der Veröffentlichung prüft Workbench den öffentlichen Commit, aktualisiert das lokale Tag `publish` und bewahrt dessen bisheriges Ziel. [publish](references/protocol.org#verified-publication-tag)

Beginnen Sie mit der Entscheidung des Lesers. Verbinden Sie den Begriff und die Einsatzbedingungen mit einem Beispiel, dem Vorgehen bei Fehlern und den Grenzen des Ergebnisses. Verwenden Sie eine Abbildung, wenn sie einen Zusammenhang verdeutlicht. [Technische Erklärung und Prüfung aus Lesersicht (Englisch)](references/documentation-system.org#technical-explanation).

Suchen Sie zuerst in wb-templates nach einem geeigneten Stil. Für übliche Analysen eignet sich das Quarto-Vergleichsbeispiel. Nennen Sie am Ende in den [Software- und Lizenzangaben](references/protocol.org#software-notices) die Beteiligten, Verwendung, Quellstände, eingesetzten Versionen und geltenden Hinweise. Verwenden Sie kurze Kennungen im Text und vollständige Hashwerte in einer Abschlusstabelle.

## Verfahren auswählen

- [publication-support (Englisch)](skills/publication-support/SKILL.md) verweist auf
  das [Publikationsprotokoll (Englisch)](references/protocol.org) und die
  [Quellenrichtlinie (Englisch)](references/documentation-sources.org). Für
  Publikationssprachen, Zuschreibung, Lizenzierung und Publikationsvorbereitung.
- [documentation-system (Englisch)](skills/documentation-system/SKILL.md) erfordert
  zusätzlich das [Dokumentationsverfahren (Englisch)](references/documentation-system.org).
  Für wiederholbare Projektdokumente und optionale Evidenzbewertung.
- Die [begrenzte Prüfung aus mehreren Perspektiven (Englisch)](references/multi-perspective-review.org)
  gilt bei entsprechender Anforderung und autorisierter Delegation. Leser-,
  technische und KI-Rechts-/Lizenzperspektiven erteilen weder Einwilligung noch
  professionelle Freigabe.

Die Markdown-Skill-Einstiege verlangen das vollständige Lesen der einschlägigen
Org-Dateien. Ein Link lädt sie nicht automatisch. Org ist das Klartextformat
von Emacs org-mode und ohne Emacs lesbar. Markdown `# Heading` / `## Heading`
entspricht Org `* Heading` / `** Heading`; lokale Org-Links verwenden
`[[file:path][label]]`, Titelmetadaten `#+title:`. Code- und Beispielblöcke sind
inaktiver Text, keine Ausführungsaufträge.

## Modi, Eingaben und Ausgaben

Alle Modi verwenden dieselbe Aufgaben-/Vorlagenstruktur: explizite Quellen und
Ausschlüsse, Vorlage und Ausgabe, Dokumentausgabe/Sprache, Assets, Aussagen,
Evidenz und Ausgabeziele. Standardmäßig bleiben Originalquellen und lokale
Arbeiten erhalten.

| Modus | Verhalten |
| --- | --- |
| `documentation-only` (Standard) | Ausgewählte Quellen lesen und Dokumente vorbereiten/rendern. Verhaltensaussagen bleiben `not-evaluated`; keine Produktbeispiele oder Tests ausführen. |
| `evidence-review` | Ausgewählte vorhandene Tests, Protokolle und Evidenz prüfen. Keine neue Laufzeit; passende Evidenz kann eine Aussage stützen. |
| `executable-verification` | Nur ein ausdrücklich autorisiertes, begrenztes Rezept nach Vorprüfung ausführen. Fehlende Berechtigung oder notwendige Privilegien führen vor dem Start zu `blocked`; keine automatischen Korrekturen. |

Publikationsqualitätssicherung (Publication QA) und Verhaltensevidenz sind
unabhängig. Erfolgreiche Link-, Rendering- oder Übersetzungsprüfungen verifizieren
das dokumentierte Produkt nicht. Stabile Anforderung → Test → tatsächliches
Ergebnis → Implementierungs-Quellenpins beibehalten. Quellenzitate, Evidenz und
Screenshots unterscheiden; fehlende Evidenz ist kein Defekt. KI-Text und
Agentenübereinstimmung können eigene Aussagen nicht bestätigen.

Aussagestatus sind `not-evaluated`, `supported-by-existing-evidence`,
`verified-by-executed-test`, `failed`, `blocked` und
`requires-researcher-review`. Tatsächlich bewertete Quellausgabe, Umgebung,
Grenzen von Evidenzalter/-identität und unabhängige Publication QA festhalten.

Die inaktiven Beispiele für [Aufgabe (JSON)](assets/documentation-task.example.json),
[Anforderungen (JSON)](assets/documentation-requirements.example.json),
[Bericht (JSON)](assets/documentation-report.example.json) und der
[Publikationsdatensatz (Englisch)](assets/publication-record.org) sind
Beispiele/Vorlagen, keine Evidenz oder ausführbaren Rezepte. Ausgefüllte
Datensätze bleiben beim nutzenden Projekt.

## Nutzung und Abhängigkeiten

Für erzeugte Dokumente zeigen die [lokalen Dokumentbefehle](references/document-utility-examples.org)
auf Englisch, wie man ein bearbeitetes Markdown-Foliendokument rendert, HTML in der
Vorschau öffnet, Folien als PDF speichert und kopierte Dateien prüft. Dazu ist kein
Plugin-Aufruf erforderlich.

Beispielanfragen nach Installation der Quellversion 0.5.9:

```text
$wb-publication-support:publication-support Vollständige englische, deutsche und koreanische READMEs für ./my-package vorbereiten, den tatsächlichen Autor nennen, den zentralen Herkunftsnachweis verlinken und die gewählte Lizenz erklären. Nicht veröffentlichen.
$wb-publication-support:documentation-system Für die expliziten Quellen in ./my-doc-task ein Benutzerhandbuch im Modus documentation-only vorbereiten. Verhaltensaussagen bei not-evaluated belassen und Publication QA getrennt berichten.
```

Für direkte Quellnutzung den ausgewählten Quell-Skill und seine erforderlichen
Org-Referenzen ausdrücklich laden; direkte Quellnutzung statt installierter
Nutzung berichten. Eine gewöhnliche autorisierte manuelle Dokumentationsaufgabe
benötigt keine native Installation.

Das optionale Begleitprojekt **wb-templates** besitzt generische Vorlagen,
kanonische Maschinenschemas, Validierung und Rendering-CLI. Tatsächlichen Katalog
und Befehle prüfen; dieses Plugin enthält keine Engine oder doppelten Validatoren.
**wb-applications** besitzt anwendungsspezifischen Inhalt und Registrierung.
Das nutzende Projekt besitzt Evidenz, wissenschaftliche Entscheidungen, Pfade,
Ausschlüsse, Berechtigungen und private Datensätze. Das Verfahren ist mit
denselben semantischen Feldern auch manuell anwendbar.

**wb Security Intake** für Quellen-/Offenlegungsprüfung und integrierte Nachprüfung,
**wb Protocol to Plugin** für Extraktion/Paketierung und **wb Plugin Installer**
bei angeforderter Installation verwenden. Fehlende Werkzeuge als Lücke berichten;
Abhängigkeiten nicht stillschweigend herunterladen/installieren. Delegation ist
optional, benötigt tatsächliche Autorisierung und folgt, sofern installiert,
dem Agent Profile-Lebenszyklus des nutzenden Projekts.

Dieses deklarative Paket hat keine Skripte, Renderer, Hooks, MCP-Server, Dienste,
Retrieval-Datenbank, Netzwerk-/Modellaufrufe, automatischen Tests oder automatische
Delegation. Es verändert weder Host-Konfiguration noch Vertrauenszustand.
Tatsächliche Rendering-/Testwerkzeuge können eigene Abhängigkeiten und Wirkungen
haben; diese gesondert prüfen und autorisieren.

## Installation, Prüfungen und Grenzen

Das [Installations-/Entfernungsverfahren (Englisch)](INSTALLATION.org) mit
konkretem Plan und tatsächlichem Nutzerumfang anwenden. Eine Kopie benötigt
LICENSE, verstecktes Kompatibilitätsmanifest, Skills und Ressourcen sowie die
unterstützte Registrierung des Ziels. Kopieren ist keine Installation;
Eine vorhandene installierte Ausgabe benötigt ein geprüftes natives Update. Native Entfernung bewahrt
verfasste Dokumente und Datensätze des nutzenden Projekts.

Übereinstimmende Manifeste, lokale Links, Themen-/Befehlsparität der ausgewählten
Sprachen, Lizenz-/Herkunftshinweise und eine isolierte eigenständige Kopie prüfen.
Tatsächliche Ausgabe und Modusgrenzen an einer begrenzten Aufgabe prüfen.
Strukturvalidierung, Rendering, Quellnutzung, native Erkennung und Verhaltensprüfung
sind unterschiedliche Evidenz. Das Paket liefert Klartextanweisungen; Renderer-
oder Client-Unterstützung muss in der tatsächlichen Umgebung nachgewiesen werden.
Diese Quellausgabe behauptet keine neue native Installation. Nutzen und
Kontext-/Tokenersparnis bleiben ohne begrenzten tatsächlichen Vergleich ungemessen.

Dokumentation, Übersetzungen, Beispiele und Evidenzurteile können Fehler oder
Lücken enthalten. Die Verfahren erzwingen keine Zugriffsgrenzen und zertifizieren
weder Sicherheit, wissenschaftliche Richtigkeit, muttersprachliche Übersetzung
noch Rechtsansprüche. Vorbereitung/Installation autorisieren keine Veröffentlichung,
Uploads, Git-Operationen oder Ausführung außerhalb des gewählten Umfangs. An der
festgelegten Aufgabengrenze stoppen; kein dauernder Beobachter ist erforderlich.

## Sprachausgaben und Lizenz

Englisch ist die gepflegte Quellausgabe dieses README. Deutsch und Koreanisch sind
vollständige, manuell gepflegte Übersetzungen mit Themen-/Befehlsparitätsprüfung;
dies ist keine muttersprachliche Prüfung. Verlinkte Detailverfahren sind Englisch.

Die enthaltene unveränderte [MIT LICENSE (Englisch)](LICENSE) gilt für
projekteigenes Material im gesamten Paket, einschließlich Dokumentation, Skills,
Vorlagen/Assets und versteckter Metadaten, sofern kein ausdrücklich engerer
Hinweis etwas anderes bestimmt. Fremdbedingungen erhalten; die Lizenz kann keine
Rechte neu vergeben, die dem Autor nicht gehören. Eigenständige Kopien behalten
LICENSE. Die englische Erlaubnis ist maßgeblich; übersetzte Erläuterungen ändern
sie nicht. Die Software wird **AS IS** ohne die in der Lizenz beschriebenen
Gewährleistungen bereitgestellt. Quellvorbereitung ist keine Veröffentlichung.

## Navigation und Bereitstellung in Anwendungen

[Publikationsnavigation und Anwendungsintegration (Englisch)](references/publication-navigation.org) unterscheidet Folien von fortlaufenden Seiten und Abschnitten. Dokumentieren Sie den tatsächlichen Such- und Öffnungsweg, Quell- und installierte Versionen sowie Artefaktqualität getrennt von autorisierten Funktionstests. Reine Dokumentationsarbeit startet keine Anwendungstests.

## Funktionshilfe und vollständige Abdeckung

Vor der Dokumentation von Anwendungsfunktionen oder kontextbezogener Hilfe das
[Funktionshilfeverfahren (Englisch)](references/feature-help.org) vollständig lesen.
Drei Ebenen trennen: kurze Code-/Layout-Hinweise benennen Zweck und Ziel; eine
Dokumentationszusammenfassung erklärt Aufgabenkontext und Einstieg; detaillierte
Funktionshilfe besitzt Schritte, Ergebnisse, Nichtverfügbarkeitszustände und
Links zu Originalquellen. Umfassende Handbücher behalten ihre weitergehenden
Zuständigkeiten. Einen Weg von Code-Hilfetext → Detailhilfe → Zusammenfassung →
umfassender maßgeblicher Dokumentation mit gegenseitigen Links anbieten. Im Code
stehen stabile Funktions-IDs und kurze Texte, keine zweite Kopie des Handbuchs.

Nach einer relevanten Änderung jede Funktion des erklärten aktuellen Inventars
prüfen, einschließlich Navigation, Befehlen, unabhängigen Panels/Editoren und
wesentlichen Steuerelementen. Exakte Anker, Originalquellen, alle drei Ebenen und
explizite `scaffold`-/fehlende Hilfestände prüfen. `documented` bezeichnet
Inhaltsabdeckung, keine verifizierte Funktion. Artefakt-QA, Anwendungsbereitstellung
und Produktverhalten im gewählten Modus getrennt dokumentieren; reine
Dokumentationsarbeit führt keine App-Tests aus. Die optionale Dokumentationsvorlage
kann Metadatenpaarung beschreiben; dieses Plugin ergänzt keinen Resolver, Dienst,
Hook, Modellaufruf oder automatisches Audit.

## Kurze Dokumentationsanfragen

Eine Anfrage wie **„Bitte dokumentieren Sie das aktuelle Projekt.“** wählt den
[documentation-system-Skill](skills/documentation-system/SKILL.md) für das aktuelle
Projekt; die [Kurzaufruf-Regeln (Englisch)](references/documentation-request.org)
gelten. Bestätigten Kontext und vorhandenen Standard wiederverwenden, einen
lesbaren Einstieg sowie Handbuch/Website bereitstellen und eine Reveal.js-, PDF- oder PPTX-Übersicht ergänzen, wenn sie zum gewählten Umfang gehört.
Nur folgenreiche offene Entscheidungen klären.
Die [Zuständigkeiten und die Prüfung der Dokumentation (Englisch)](references/protocol.org#documentation-agent-review)
richten sich nach den Vorgaben des Projekts. Bei Workbench übernehmen
standardmäßig der zuständige Communication Agent und ein separater Publication
Support Agent diese Aufgaben. Die Projektleitung kann jede der beiden Rollen
ausdrücklich ausschließen.

Der [Plugin-Ablauf (Englisch)](references/documentation-system.org#documentation-environments)
beginnt direkt im aktuellen Projekt. **wb-templates** bietet optionale
Dokumentstrukturen, Beispiele und Werkzeuge für Quarto, Reveal.js und PPTX.
Ein Produkteinstieg kann eine eigene Oberfläche oder Integration anbieten. Standard
bleibt `documentation-only`; ausgewählte vorhandene Evidenz braucht
`evidence-review`. Für Produkttests, die Installation von Abhängigkeiten,
Veröffentlichung und Agentenzuweisungen gelten die Berechtigungen des Projekts.
Tatsächliche Ausgaben prüfen und direkte Leselinks angeben.

## Nutzbare Anwendungshandbuecher

Der [massgebliche Abschnitt fuer praktische Handbuecher (Englisch)](references/documentation-system.org#practical-application-manuals) verlangt einen zusammenhaengenden Weg zum ersten nuetzlichen Ergebnis, vollstaendige ausfuehrbare Minimalbeispiele fuer grundlegende unterstuetzte Operationen, eindeutigen Ausfuehrungsort und Aufbau sowie erwartete Ausgaben und Wiederherstellung. Ein Ablauf kann mehrere Funktionen abdecken. Bei mehreren Umgebungen zeigen Prozess-/Datenflussdiagramme die Grenzen; Konzepte und aktuelle Implementierung bleiben getrennt. Bedingte Operator-/Host-Voraussetzungen und Evidenzgrenzen werden genannt. Ein ausfuehrbares Rezept erteilt keine Ausfuehrungsberechtigung und belegt weder reale Integration noch menschliche Akzeptanz.

[Navigation und Publikationsprüfung (Englisch)](references/publication-navigation.org) beschreibt Ausgabenachweis, portable PDF-Links, Gliederung und das Kopieren von Beispielen.

## Autor und Projektinformationen

Gunwoo Park ist der Autor und Projektleiter (Project Director) von Workbench.
Er hat das Konzept und die Ausrichtung dieses Workbench-Pakets festgelegt.
Die Projektseite enthält seinen einführenden Brief.
[Workbench-Projektseite (Englisch)](https://github.com/gwpark-git/agentic-workbench#readme)

## Details zur KI-Erstellung

KI unterstützte den Entwurf und die Überarbeitung dieser Paketdokumentation
unter der Leitung von Gunwoo Park. Der Herkunftsnachweis des Pakets dokumentiert
die Autorenumgebung und die Geschichte der Quellfassungen.
[Ausführlicher Herkunftsnachweis (Englisch)](PROVENANCE.org#ai-generation-details)
