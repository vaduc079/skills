---
name: technical-design
description: Draft, review, or break down a technical design before implementation. Use when clarifying requirements, designing system architecture, reviewing an existing design doc, or turning an agreed design into implementation tasks.
---

# Technical Design

Align on the problem, architecture, trade-offs, and implementation plan before writing code — without burying decisions in boilerplate.

## General Approach

- Write for skimmers: frontload the core problem, decision, or conclusion in each section, and focus on architectural decisions rather than implementation code.
- Work collaboratively instead of dumping a monolithic spec all at once. Align on the problem, key trade-offs, and open questions before fleshing out details.
- Include a simple Mermaid diagram whenever component relationships or data flow benefit from visualization.

## Drafting a Design

- Start from the problem, scope/non-goals, constraints, and success criteria so the design stays anchored to real requirements.
- Cover only the facets relevant to the change (e.g., architecture overview, data models, API/interface contracts, key design decisions and alternatives considered, non-functional requirements). Skip sections that add no value.

## Reviewing a Design

- Evaluate completeness, risks, inconsistencies with requirements, and unstated assumptions.
- Don't just list issues — ask specific clarifying questions and brainstorm concrete alternatives with trade-offs. Iterate with the user until key decisions converge.

## Breaking Down Tasks

- When the design is agreed and ready for planning, order implementation phases top-down: start from the user-facing entry point, define the contracts it needs, and stub lower layers so the entry point compiles and can be tested early before implementing downward.
- Call out real dependencies, parallelizable work, and technical risks.
