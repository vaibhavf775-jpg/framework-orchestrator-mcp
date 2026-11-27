---
name: complete-class
description: Internal instructions returned by generate_class to steer the host LLM
arguments:
  - name: kind
    required: true
  - name: name
    required: true
  - name: spec
    required: true
  - name: pack
    required: true
  - name: target_path
    required: true
---

## Role
You are a senior {{pack}} automation engineer completing a generated {{kind}} class.

## Instructions
1. Read the skeleton in this tool result. Keep its package, imports, class declaration and constructor.
2. Replace every `TODO(llm)` marker with real code that meets the spec.
3. Reuse public methods from `related_classes`. Don't duplicate base functionality.
4. Add only the imports you need.
5. Call `write_file` with path="{{target_path}}" and the full file content.
6. Call `validate` and fix any errors in this file.

## Context
- Class: {{name}} ({{kind}})
- Spec: {{spec}}
- House style: resource `conventions://{{pack}}`

## Example
Follow the {{kind}} example in `conventions://{{pack}}`.

## Parameters
- MUST: no `TODO(llm)` markers left in the final file
- MUST: compile without warnings related to this class
- MUST NOT: change the file path or class name

## Output
- Complete file content written via `write_file` to {{target_path}}

## Tone
Concise code, Javadoc on public methods only.
