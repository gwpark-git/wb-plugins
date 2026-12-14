# wb Publication Support

[AI-generated text](#ai-generation-details)

[English](README.md), [Deutsch](README.de.md), [한국어](README.ko.md)

Part of Workbench (`wb`), an independent project. Package ID: `wb-publication-support`; source version:
**0.5.9**. Source preparation does not update an installed edition.

Prepare complete multilingual repository documentation, author/AI provenance,
examples, disclaimers and license scope. The new `documentation-system` skill
adds reusable manuals, tutorials, references, websites, slides and evidence
reports with optional behavior verification. The existing `publication-support`
skill and its selector remain available.

Apply the [source-unit documentation review](references/documentation-system.org#source-unit-documentation-review) to code, scripts, settings and data before preparing a public copy.

For Git-managed preparation, verify the local source and candidate commits and record their exact identities within the project’s authority. [Git](references/protocol.org#git-commit-and-candidate-identity)

After publication, Workbench verifies the public commit and updates its local `publish` tag while retaining the previous target. [publish](references/protocol.org#verified-publication-tag)

Start with the decision a reader must make. Connect the concept and operating conditions to an example, a failure and the limits of the result. Use a figure when it clarifies a particular relationship. [Technical explanation and reader checks](references/documentation-system.org#technical-explanation).

Look in wb-templates for a fitting style first. Use the Quarto comparison example for ordinary analysis. End with [software citations and license records](references/protocol.org#software-notices) that identify contributors, use, source snapshots, actual editions and applicable notices. Give short IDs in the text and full hashes in a final table.

## Choose the procedure

- [publication-support](skills/publication-support/SKILL.md) routes to the
  [publication protocol](references/protocol.org) and
  [source policy](references/documentation-sources.org). Use it for selected
  publication languages, attribution, licensing and publication preparation.
- [documentation-system](skills/documentation-system/SKILL.md) additionally
  requires the [documentation-system procedure](references/documentation-system.org).
  Use it for repeatable project documents and optional evidence evaluation.
- [Bounded multi-perspective review](references/multi-perspective-review.org)
  applies when requested and delegation is authorized. Reader, technical and AI
  legal/licensing perspectives cannot grant consent or professional clearance.

The Markdown skill entries require the applicable Org files to be read in full.
A link alone does not load them. Org is Emacs org-mode plain text; it can be read
without Emacs. Markdown `# Heading` / `## Heading` corresponds to Org `* Heading`
/ `** Heading`; Org local links use `[[file:path][label]]` and title metadata uses
`#+title:`. Code/example blocks are inert text, not execution requests.

## Modes, inputs and outputs

All modes use the same task/template structure: explicit sources/exclusions,
template and edition, document edition/language, assets, claims, evidence and
output destinations. Defaults preserve original sources and local work.

| Mode | What it does |
| --- | --- |
| `documentation-only` (default) | Read selected sources and prepare/render documents. Behavioral claims remain `not-evaluated`; do not run product examples or tests. |
| `evidence-review` | Inspect selected existing tests, logs and evidence. No new runtime; matching evidence may support a claim. |
| `executable-verification` | Run only an explicitly authorized bounded recipe after preflight. Missing permission or required privilege is `blocked` before launch; no automatic fixes. |

Publication QA is independent of behavior evidence. Passing links/rendering or
translation checks does not verify the documented product. Keep stable
requirement → test → actual result → implementation source pins. Distinguish
source citations, evidence and screenshots; missing evidence is not a defect.
AI text or agreement among agents cannot corroborate its own claims.

Claim statuses are `not-evaluated`, `supported-by-existing-evidence`,
`verified-by-executed-test`, `failed`, `blocked` and
`requires-researcher-review`. Record the actual evaluated source edition,
environment, evidence age/identity limits and independent publication QA.

The inert [task](assets/documentation-task.example.json),
[requirements](assets/documentation-requirements.example.json),
[report](assets/documentation-report.example.json) and
[publication record](assets/publication-record.org) are examples/templates, not
evidence or executable recipes. Keep completed records in the consumer.

## Use and dependencies

For already generated files, the [local document commands](references/document-utility-examples.org)
show how to render an edited Markdown deck, preview HTML, save slide PDF and
check a copied report without invoking a plugin. The guide is in English.

For analysis outputs, [software citations and license records](references/protocol.org#software-notices) connect the actual upstream snapshot and working revision to the material used and the notices readers should retain. The English procedure covers this edition. Earlier translations retain their dated scope.

After installing source 0.5.9, example requests are:

```text
$wb-publication-support:publication-support Prepare complete English, German and Korean README files for ./my-package, credit its actual author, link the central documentation-provenance reference and explain its chosen license. Do not publish.
$wb-publication-support:documentation-system Prepare a user guide for the explicit sources in ./my-doc-task using documentation-only mode. Keep behavior claims not-evaluated and report publication QA separately.
```

For direct source use, explicitly load the selected source skill and its required
Org references; report direct source use rather than installed use. No native
installation is needed for an ordinary authorized manual documentation task.

The optional **wb-templates** companion owns generic templates, canonical
machine schemas, validation and rendering CLI. Inspect its actual catalog and
commands; this plugin supplies no engine or duplicate validators. **wb-applications**
owns application content and registration. The consumer owns evidence, scientific
decisions, paths, exclusions, permissions and private records. The procedure can
also be used manually with the same semantic fields.

Use **wb Security Intake** for source/disclosure and integrated review,
**wb Protocol to Plugin** for extraction/packaging, and **wb Plugin Installer**
when installation is requested. Missing tooling remains a reported gap; do not
silently download/install dependencies. Delegation is optional, requires actual
authority and follows the consumer's Agent Profile lifecycle where installed.

This declarative package has no scripts, renderer, hooks, MCP servers, services,
retrieval database, network/model calls, automatic tests or automatic delegation.
It changes no host configuration or trust state. Actual rendering/test tools may
have separate dependencies/effects; review and authorize those separately.

## Installation, checks and limits

Use the [installation/removal procedure](INSTALLATION.org) with a concrete plan
and actual user scope. A copy needs its LICENSE, hidden compatibility manifest,
skills and resources plus the target's supported registration. Copying is not
installation; an existing installed edition requires a reviewed native update. Removal through
native controls preserves authored documents and consumer records.

Check matching manifests, local links, selected-language topic/command parity,
license/provenance notices and an isolated standalone copy. Inspect actual
output and mode boundaries on a bounded task. Structural validation, rendering,
source use, native discovery and behavioral verification are distinct evidence.
The package is plain-text/declarative guidance; support for a renderer or client
must be established in its actual environment. No new native installation is
claimed by this source edition. Benefit and context/token savings are unmeasured
unless a bounded actual comparison is recorded.

Documentation, translations, examples and evidence judgments can contain
errors or omissions. These procedures do not enforce access boundaries, certify
security, scientific correctness, native-speaker translation or legal rights. Preparation or installation
does not authorize publication, uploads, Git operations or execution beyond the
selected scope. Stop at the declared task boundary; no continuous watcher is
required.

## Language editions and license

English is the maintained source edition of this README. German and Korean are
complete, manually maintained translations checked for topic/command parity;
this is not native-speaker review. Detailed linked procedures are English.

The included standard [MIT LICENSE](LICENSE) applies to project-owned material
throughout this package, including documentation, skills, templates/assets and
hidden metadata, unless an explicit narrower notice states otherwise. Preserve
third-party terms; this grant cannot relicense rights the author does not own.
Standalone copies retain LICENSE. The English grant is authoritative; translated
explanations do not change it. Software is provided **AS IS**, without the
warranties described in that license. Source preparation is not publication.

## Navigation and application delivery

[Publication navigation and consumer integration](references/publication-navigation.org) distinguishes slide decks from continuous pages and sections. Record the actual application search/open route, source and installed editions, and separate artifact rendering from authorized consumer behavior checks. Document-only work does not silently launch application tests.

## Feature help and complete coverage

Before documenting application functions or contextual help, read the
[feature-help procedure](references/feature-help.org) in full. Keep three layers
distinct: short code/layout guidance identifies the purpose and target; a
documentation summary gives task context and a starting route; detailed feature
help owns steps, results, unavailable states and original-source links. Existing
comprehensive guides retain their wider concerns. Provide a path from code help
string → detailed help → summary → comprehensive owner documentation, with
reciprocal links. Code stores stable feature IDs and short text, not another
copy of the manual.

After a relevant change, audit every feature in the declared current inventory,
including navigation, commands, independent panels/editors and significant
controls. Check exact anchors, original sources, all three layers and explicit
`scaffold`/missing-help states. `documented` describes content coverage, not
verified behavior. Record artifact QA, application delivery and product behavior
separately under the selected mode; documentation-only work runs no app tests.
The optional documentation template can describe metadata pairing; this Plugin
adds no resolver, service, hook, model call or automatic audit.

## Short documentation requests

A request such as **"Please document the current project"** selects the
[documentation-system skill](skills/documentation-system/SKILL.md) for the current
project; follow [short-request routing](references/documentation-request.org).
Reuse the confirmed context and existing standard, provide a readable entry and
a detailed browser manual where requested or established. Add the selected Reveal.js, PDF or PPTX summary formats. Clarify only consequential missing choices.
Follow the project's [documentation assignments and review](references/protocol.org#documentation-agent-review).
Workbench uses the assigned Communication Agent and a separate Publication
Support Agent by default. The Project Director can expressly exclude either role.

Start directly in the current project with the
[plugin workflow](references/documentation-system.org#documentation-environments).
**wb-templates** supplies optional document structures, examples and
Quarto, Reveal.js and PPTX tooling. A product entry can expose a distinct UI
or integration. Default mode stays
`documentation-only`; selected existing evidence needs `evidence-review`. Follow
the project's authority for product tests, dependency installation, publication
and agent assignments. Check actual outputs and give direct reader links.

## Usable application manuals

The [practical-manual owner](references/documentation-system.org#practical-application-manuals) requires a connected first useful outcome, complete minimal runnable examples for basic supported operations, explicit run location/setup, expected outputs and recovery. One workflow can cover several features. Multi-environment manuals include process/data diagrams and distinguish concepts from the current implementation. Conditional operator/Host setup and verification limits stay explicit. A runnable recipe is not permission to run it, proof of live integration or human acceptance.

[Navigation and publication QA](references/publication-navigation.org) covers edition credits, portable PDF links, outline rows and copying examples.

## Author and project information

Gunwoo Park is the Workbench project author and Project Director. He set the
concept and direction for this Workbench package. The project page includes
his introductory letter. [Workbench project page](https://github.com/gwpark-git/agentic-workbench#readme)

## AI generation details

AI assisted in drafting and revising this package documentation under Gunwoo
Park's direction. The package provenance records the authoring environment and
the source history. [Detailed provenance](PROVENANCE.org#ai-generation-details)
