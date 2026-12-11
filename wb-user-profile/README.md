# wb User Profile

[AI-generated text](#ai-assistance)

Use one stable User ID for a human participant across workbench tools. Record
the initial Admin explicitly and attach Project Director responsibilities by
project. Preserve the human's reserved annotation prefix when editing or
reconciling their work.

For a new workspace, have its initiating human confirm the proposed account
and authority. Apply the template with the bootstrap command and inspect
the resulting profile. In an existing workspace the same command confirms
an identical record or refuses a different assignment.

- [Installation and initial human confirmation](INSTALLATION.org)
- [Identity, authorship and governance](references/protocol.org)
- [Inert User Profile template](assets/initial-profile.example.json)

The logical protocol is runtime-independent. The optional bootstrap helper
requires Python 3.10+ and POSIX file locking with hard-link and directory
sync support in its destination. The consumer stores the actual profile,
its confirmation and its review records. The plugin assigns workbench
governance metadata. Identity authentication and permission enforcement
belong to their respective systems.

## Author and project information

Gunwoo Park directs Agentic Workbench (wb). The [MIT license](LICENSE)
covers this package under the collection's existing license scope.

### AI assistance

OpenAI Codex assisted with protocol design, implementation and documentation.
The exact authoring model edition is unverified.
