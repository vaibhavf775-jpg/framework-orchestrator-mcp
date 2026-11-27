# 03: RICE-PoT Prompt Standard (Mandatory)

Every prompt in this project uses **RICE-PoT**. That covers MCP prompts, `instructions` returned by tools,
files in `prompts/`, and the prompts you paste into Claude while vibe coding.

| Letter | Section | What it answers |
|---|---|---|
| **R** | Role | Who the model should act as (expertise, seniority, domain) |
| **I** | Instructions | The exact numbered steps to perform, including which tools to call and in what order |
| **C** | Context | Background: project, stack, constraints, what already exists |
| **E** | Example | A short sample of good input and output (or a reference file to imitate) |
| **P** | Parameters | Variables, limits and rules: names, versions, must/must-not, scope |
| **o** | Output | Exact format and shape of the result: files, JSON schema, sections |
| **T** | Tone | Style: code comments, verbosity, how to talk to the user |

## Rules
1. All seven headings appear in this exact order: `## Role`, `## Instructions`, `## Context`, `## Example`, `## Parameters`, `## Output`, `## Tone`.
2. A section that doesn't apply contains `N/A`. Never delete a heading.
3. Instructions are a **numbered list** of actions, one verb per step.
4. Variables use `{{double_braces}}`. `prompt_loader.py` fills them and fails on any that are left unfilled.
5. Parameters list hard constraints as `MUST` / `MUST NOT`.
6. Output describes something verifiable (file paths, JSON keys, sections), never just "good code".
7. Keep examples short. Prefer pointing to a resource (`conventions://...`) over pasting large code.
8. `tests/test_prompts_rice_pot.py` enforces rules 1, 2 and 4 on every file in `prompts/` (plus numbered
   Instructions and `MUST` rules in Parameters). `prompt_loader` also refuses at load time any prompt with
   missing, extra, reordered or empty sections, or a `{{var}}` not declared under `arguments`.
9. Optional arguments the caller leaves out of a slash command are filled with `N/A`.

## Fillable template

```markdown
---
name: {{prompt-name}}
description: {{one line shown in the slash command picker}}
arguments:
  - name: {{arg}}
    description: {{what it is}}
    required: true
---

## Role
You are a {{seniority}} {{specialty}} with deep experience in {{domain/stack}}.

## Instructions
1. {{first action, e.g. Call `detect_project` with root="."}}
2. {{next action}}
3. {{...}}
4. Call `validate` and fix every reported error before finishing.

## Context
- Project: {{what this is for}}
- Stack: {{tool / language / pattern}}
- Existing state: {{what exists already, from detect_project}}
- Constraints: {{environment, versions, policies}}

## Example
Input: {{short sample input}}
Output: {{short sample output, or "Follow the structure in conventions://{{pack}}"}}

## Parameters
- {{param}}: {{value}}
- MUST: {{rule}}
- MUST NOT: {{rule}}

## Output
- {{deliverable 1: path + content type}}
- {{deliverable 2}}
- Final message to user: {{format, e.g. table of files created/skipped + validation result}}

## Tone
{{e.g. Concise and professional. Javadoc on public methods only. No explanatory comments inside method bodies.}}
```

## Tool-returned instructions
When a tool returns `instructions`, build them with `prompt_loader.render_internal(prompts_dir, name, **params)` from a
`prompts/_internal/*.md` file in the same RICE-PoT format. Don't build them as inline f-strings.
That keeps every steering prompt reviewable and testable.

## Vibe-coding prompts (for you → Claude)
The prompts in `docs/06-IMPLEMENTATION-PLAN.md` follow this format too, so Claude gets the role, steps, constraints
and done criteria every time.
