# Feature Specification: PR Governance Radar

**Feature Branch**: `1-pr-governance-radar`  
**Created**: 2026-02-21  
**Status**: Draft  
**Input**: User description: "PR Governance Radar - automated governance layer that continuously evaluates pull request activity, detects invariant violations, and provides structured feedback."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Bot-First PR Governance Feedback (Priority: P1)

When a pull request violates governance invariants, a GitHub bot posts or updates one neutral, structured PR comment containing severity-grouped signals and evidence.

**Why this priority**: Governance should be self-correcting at PR level without making leads the enforcer.

**Independent Test**: Trigger a deterministic high-severity rule and verify one bot comment appears with evidence and update-in-place behavior on re-run.

**Acceptance Scenarios**:

1. **Given** a PR with an approval after a requested-changes review and no new commit, **When** evaluation runs, **Then** a bot comment is posted with that high-severity signal and exact evidence references.
2. **Given** a PR that is re-evaluated with the same active signals, **When** evaluation runs again, **Then** the existing bot comment is updated instead of creating a new comment.
3. **Given** a PR with informational trend-only signals, **When** evaluation runs, **Then** the bot comment still includes informational signals in a distinct section.

---

### User Story 2 - Passive Governance Dashboard (Priority: P2)

Engineers and authorized observers can view passive repository and organization trend summaries without outbound lead alerts.

**Why this priority**: Governance visibility is needed, but intervention should stay system-driven and non-personal.

**Independent Test**: Seed multiple PRs with mixed severities and verify trend summaries expose severity distribution and signal distribution with no notification workflow.

**Acceptance Scenarios**:

1. **Given** multiple evaluated PRs, **When** users open repository and organization trend views, **Then** they see grouped severity and signal distributions.
2. **Given** dashboard access in v1, **When** the system runs periodic evaluations, **Then** no lead digests or alert notifications are generated.

---

### User Story 3 - Investigation View (Priority: P3)

An authorized organization member opens a flagged PR investigation view and sees a transparent timeline and evidence trail for triggered invariants.

**Why this priority**: Transparency avoids subjective disputes and supports consistent governance.

**Independent Test**: For a flagged PR, compare investigation timeline and evidence against source PR/review/check events and confirm exact match.

**Acceptance Scenarios**:

1. **Given** a flagged PR, **When** the investigation view is opened, **Then** it shows commits, review actions, comments, status transitions, evaluation runs, and evidence references.

---

### Edge Cases

- Bot-only review activity is identified as a high-severity process-breakage signal.
- Missing, failed, or non-green CI state at approval or merge triggers high severity.
- Duplicate or out-of-order webhook deliveries must not create non-deterministic signal output.
- Forked repositories with partial visibility are marked with evidence limitations.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST evaluate pull requests on GitHub events for PR opened/updated/merged, review submitted, issue comments, and CI status updates.
- **FR-002**: The system MUST apply deterministic, timestamp-based rules and emit named signals with exact evidence references (timestamps, event IDs, actor IDs).
- **FR-003**: The system MUST compute an aggregate risk score and severity grouping for each evaluation run.
- **FR-004**: The system MUST post or update one structured GitHub bot comment per PR for all severities (High, Medium, Informational), grouped by severity and evidence.
- **FR-005**: The system MUST NOT send lead digests or outbound lead alerts in v1, and MUST provide passive dashboard visibility instead.
- **FR-006**: The system MUST provide an investigation view for flagged PRs containing timelines of commits, review events, comments, status transitions, and raw evidence for each signal.
- **FR-007**: The system MUST store evidence and evaluation outputs for each run for auditability with traceable timeline references.
- **FR-008**: The system MUST avoid public shaming by keeping feedback neutral and factual; pattern summaries are observational and non-accusatory.
- **FR-009**: The system MUST enforce update-in-place bot comment behavior using a deterministic marker contract to avoid duplicate comments.
- **FR-010**: The system MUST support the following High severity signals: approval-after-cr-without-new-commit, ci-not-green-at-approval-or-merge, large-pr-zero-human-review, bot-only-review.
- **FR-011**: The system MUST support the following Medium severity signals: suspiciously-fast-approval, high-commit-count, reviewer-author-bias-loop, high-churn-low-comment-density.
- **FR-012**: The system MUST support the following Informational signals: chronic-cr-rate, review-depth-trends, commit-fragmentation-pattern.

### Key Entities *(include if feature involves data)*

- **PullRequest**: id, title, author, repository, branches, changed files, changed lines, commits, timestamps.
- **NormalizedEvent**: providerEventId, repository, prNumber, actor, kind, occurredAt, evidence payload reference.
- **RiskSignal**: name, severity, triggeredAt, evidence references, details.
- **EvaluationRun**: runId, repository, prNumber, score, topSeverity, triggered signals, generatedAt.
- **BotCommentState**: commentId, marker, current body, revision history.
- **InvestigationRecord**: repository, prNumber, timeline events, evaluation runs, bot comment revisions.
- **DashboardTrend**: scope (repo/org), severity distribution, signal distribution, PR count.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 90% of evaluated PR events produce bot feedback updates within 15 minutes of triggering event receipt.
- **SC-002**: 100% of evaluated PRs maintain exactly one governance bot comment thread via update-in-place behavior.
- **SC-003**: 99% of repeated processing attempts for duplicate webhook deliveries do not create duplicate evaluations or comments.
- **SC-004**: Reduce approvals with zero human review interaction by 50% within 3 months after rollout in participating repositories.
- **SC-005**: Increase comment density on high-churn PRs by 40% within 3 months.
- **SC-006**: Investigation evidence completeness reaches 99% timeline-to-source-event match rate for sampled flagged PRs.

## Assumptions

- v1 scope is GitHub only.
- v1 governance interventions are PR-thread bot comments; no lead alerting channel exists.
- Passive dashboard and investigation view are available to authorized organization members.
- Severity thresholds and rule parameters are configurable with conservative defaults.
- Evidence retention is indefinite by default unless policy is changed later.

## Notes

- This spec describes required behavior and user outcomes; implementation details are captured in technical artifacts.
