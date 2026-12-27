# BridgeNH documentation and sanitization standards

Consult this reference when authoring, translating, reviewing or releasing BridgeNH documentation and packaged guides.

## Documentation language

- Packaged operating guides are read in Chinese through `mcb_help` or the MCP guide resources (`guides/*_zh.md`). The English `guides/*.md` files are companions for human reading and review.
- Use English for other repository documentation. Read the companion edition only to translate, maintain or review it. Reply in the user's preferred language.
- Keep English base filenames, Chinese `_zh.md` filenames, aligned section structure and equivalent explanations in both editions. Keep `AGENTS.md` and this file English only.

## Style and scope

- Use concise, formal written language in both versions. State conditions, actions and outcomes precisely; avoid colloquialisms, conversational asides, informal metaphors and ambiguous shorthand. Use consistent technical terminology and standard punctuation for each language.
- Confirm a capability before documenting it as supported. Describe its use and limits directly in release documentation. Keep test results and fixture measurements in task records. Include runtime checks that callers need to interpret an action.
- Explain concrete behavior, prerequisites, usage, recovery and verification limits. Omit broad assurances, obvious defaults and unrelated exclusions that do not help the reader use or maintain BridgeNH. Do not introduce permissions, approval steps or obligations beyond the relevant implementation and established requirements.
- Keep installation guidance focused on required downloads and prerequisite mods. Use client terminology and public modpack names and versions; explain launcher behavior only where needed to configure BridgeNH.
- Maintain a single reference location for common rules; elsewhere use links or brief task-critical reminders. Keep guide introductions short and reusable startup templates self-contained. Preserve operation-specific prerequisites, recovery rules and verification limits when shortening prose.

## Translations and executable examples

- Apply language and style edits to explanatory prose. Do not translate or reformat executable commands, actual calls, tool names, schemas, protocol fields, enums, compatibility identifiers or localized fixture payloads as part of a prose edit.
- Keep executable JSON examples and CLI commands identical across translations. Exact item names may retain their original language. Retain public author attribution and required third-party namespaces.
- Keep editorial rules about redaction, examples and private notes in repository standards, not as standalone notes in feature documentation. Feature documentation should retain actual data-handling behavior and fixture provenance.

## Sanitization

- Sanitize all content written into the BridgeNH (MCB) project, including documents, examples, fixtures, logs and task records.
- Replace private player names, UUIDs, account paths, drive/LAN paths, instance names, host chat IDs and private knowledge-base paths with placeholders; omit credentials and private chat text.
- Use reusable examples that do not depend on a private test client or one person's setup. Preserve relationships and regression behavior in sanitized fixtures and document their provenance.

## Tool catalog and packaged guide checks

- Keep the public capability index (`guides/capabilities.md` and `guides/capabilities_zh.md`) complete and update relevant bilingual guides when capabilities change. Document tool discovery, usage and maintenance boundaries so available features can be found without inspecting implementation source.
- Keep player permission groups and operation policies documented as separate concepts in player-facing material.
- Lead with default `MCB_TOOL_MODE=compact` entrypoints; identify `MCB_TOOL_MODE=legacy` direct tool names explicitly where compatibility documentation requires them.
- Before committing documentation or guide edits, verify UTF-8 encoding, local Markdown links and anchors, identical executable JSON/CLI examples, EN/ZH heading-structure parity, offline `mcb_help` reads, sanitization, and the 32 KiB raw and serialized response ceiling for both Chinese and English packaged guides (including Windows CRLF serialization).
