# spec-driven-dev-lab

This is a personal, public repository for experimenting with **Spec-Driven Development (SDD)**.

I use this repo to try different tools, workflows, and implementation styles while keeping the same SDD mindset: write or refine the spec first, then build from it.
The current focus is a single project: `governance`.

## Purpose

- Experiment with multiple tools for SDD.
- Validate ideas through one focused project.
- Compare what works best for clarity, speed, and maintainability.

## Scope

This is an experiment lab, not a polished production codebase.

You may see:

- quick prototypes
- small end-to-end demos
- evolving specs and implementation iterations

## Repository Conventions

- `governance/` is the active project workspace.
- Speckit infrastructure is centralized at repository root (`.specify/` and `.github/`).
- Only a root-level `.github/` is treated as repository-level GitHub config (workflows, templates, CODEOWNERS).
- Feature specs are kept under the root `specs/` directory.

Windows note:

```powershell
$env:PYTHONUTF8='1'
```

Set this in the current terminal before running `specify` if the terminal encoding causes Unicode output errors.

## Current Work

- `governance/`: PR Governance Radar and related SDD artifacts
