---
name: technical-design
description: Draft, review, or break down a technical design before implementation. Use when clarifying requirements, designing system architecture, reviewing an existing design doc, or turning an agreed design into implementation tasks.
---

# Technical Design

Align on the problem, architecture, trade-offs, and implementation plan before writing code, without burying decisions in boilerplate.

## General Approach

- Write for skimmers: frontload the core problem, decision, or conclusion in each section, and focus on architectural decisions rather than implementation code.
- Work collaboratively instead of dumping a monolithic spec all at once. Align on the problem, key trade-offs, and open questions before fleshing out details.
- Include a simple Mermaid diagram whenever component relationships or data flow benefit from visualization.

## Design Doc Structure

Use this structure as a starting point and skip sections that do not apply:

- Context & Problem: what problem we are solving, who is affected, and the current state.
- Goals & Non-Goals: primary outcomes, measurable success criteria, and what is explicitly out of scope.
- Constraints & Assumptions: technical, business, or timeline limits and key assumptions.
- Architecture Overview: high-level system structure (with a Mermaid diagram), main components, and technology choices with rationale.
- Data Models: core entities, schemas, relationships, and data flow.
- API / Interface Contracts: external APIs, internal interfaces, request/response formats, and auth.
- Design Decisions & Trade-offs: key architectural choices, alternatives considered, and why this approach wins.
- Non-Functional Requirements & Risks: performance, scalability, security, reliability, and rollout or migration risks.
- Open Questions: unresolved items needing stakeholder input or research.

## Reviewing a Design

- Check for completeness, risks, inconsistencies with requirements, and unstated assumptions.
- Do not just list issues. Ask specific clarifying questions and brainstorm concrete alternatives with trade-offs. Iterate with the user until key decisions converge.

## Breaking Down Tasks

- When the design is agreed and ready for planning, order implementation phases top-down: start from the user-facing entry point, define the contracts it needs, and stub lower layers so the entry point compiles and can be tested early before implementing downward.
- Call out real dependencies, parallelizable work, and technical risks.
