# PRD: SpendBreaker

## Problem

Automated bidding reads reported conversions and changes budgets many times a day. When tracking breaks, it acts on wrong numbers with full confidence. Missing data at least looks like a problem. Duplicated data looks like success, so nobody checks.

## Users

| User | What they need |
|---|---|
| **Performance marketer** running automated campaigns | Sleep at night without watching budgets, and know *why* a change was stopped |
| **Growth lead** who owns the monthly budget | A cap that holds, whoever or whatever is spending |
| **AI agent** | A clear answer it can act on: approved, trimmed or held, with a reason |

*These needs are my starting assumptions. The first step before building for real is 8 to 10 interviews with people who have lived through a tracking failure.*

## Goals and non-goals

**Goal:** money is never scaled on numbers that don't match real orders.

**Not in v1:** choosing bids, judging creatives, fixing the tracking, or connecting to a specific ad platform.

## Requirements

| # | Requirement | Priority |
|---|---|---|
| 1 | Every budget change gets one of three answers, with a plain reason | Must |
| 2 | A budget can rise at most 20% in 24 hours, however many small requests are made | Must |
| 3 | Projected spend can't pass the monthly cap | Must |
| 4 | If platform conversions stop matching real orders, hold changes and return to the last trusted budget | Must |
| 5 | A person can override, with a name and a reason in the log. An agent can't | Must |
| 6 | If real orders collapse, alert the owner | Must |
| 7 | If real orders collapse, move money automatically | **Not at launch.** Built and tested; no clear benefit |

## Metrics

- **North star:** share of ad spend that ran on trusted numbers.
- **Success:** hours from tracking failure to budget hold. Simulated median: 19 hours.
- **Guardrails:** false alarms per account per month (simulated: 0.3); share of holds overridden by a person; profit in months when nothing breaks.

## Launch plan

1. **Watch only, 4 weeks.** Log what it *would* have done. Move on if false alarms stay under 1 per account per month.
2. **Caps on**, for a random half of accounts. Check that profit in normal months does not fall.
3. **Tracking breaker on**, for the same half. Failures are rare, so also inject test failures in a sandbox instead of waiting for real ones.
4. **Landing-page alerts.** Automatic moves only if the data later supports them.

**Stop and rethink if** people override more than 1 in 3 holds. That would mean the product is crying wolf.
