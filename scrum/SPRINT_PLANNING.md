# Roko's Tasks: Sprint Planning

This file records our Sprint 0 plan as it was first made, the re-plan at the start of Sprint 2 when the game's design changed, and what each sprint actually finished. The final backlog and plan tables are in the [README](../README.md#product-backlog).

---

## Product Goal

Roko's Tasks flips AI-assisted coding on its head: a smug AI Overlord does the prompting, and the human writes the code. The goal is to make practicing Python problem-solving under pressure fun, fair, and funny for CS students and hobbyist programmers.

The Overlord gives timed, incremental feature requests; the player builds a small Python program (ASCII Pong, a Minesweeper board, a vending machine) stage by stage. Pass a stage and the next request arrives; fail and you lose a life. Clear every stage to beat the Overlord and post your score on the leaderboard.

---

## Original User Stories (Sprint 0)

These are the 17 stories as written in Sprint 0; US1–US10 are required, and US11–US17 are optional.

| ID | Story | Summary | Type |
| --- | --- | --- | --- |
| US1 | Register | Create an account with a username and a hashed password. | Required |
| US2 | Log In and Log Out | Log in and out to play and score under my own account. | Required |
| US3 | Choose a Difficulty and Start a Run | Pick one of six tiers and start a campaign. | Required |
| US4 | View the Stage and Write Code | Read the Overlord's prompt and write code in an editor. | Required |
| US5 | Run Sample Tests | Run my code against the visible samples in the browser without losing a life. | Required |
| US6 | Submit and Get Graded | Submit my code and have it graded against hidden tests in the server sandbox. | Required |
| US7 | Lives, Checkpoints, and Stage Progression | Passing unlocks the next stage; failing costs a life. | Required |
| US8 | Stage Timer | A visible countdown per stage; at 00:00 the code is submitted. | Required |
| US9 | Scores and Leaderboard | Completed campaigns are scored and ranked. | Required |
| US10 | Overlord Reactions and Failure Feedback | The Overlord reacts to events and shows why I failed. | Required |
| US11 | AI-Generated Campaigns | The Overlord generates new, validated campaigns. | Optional |
| US12 | Animated Overlord Avatar | The Overlord's avatar changes mood with events. | Optional |
| US13 | Bonus Life | Earn a life back by clearing a stage fast on the first try. | Optional |
| US14 | Profile Statistics | See campaigns played, wins, and best score per tier. | Optional |
| US15 | How-to-Play Tutorial | A short, unscored tutorial for first-time players. | Optional |
| US16 | Contest a Verdict | Flag a test I think is wrong. | Optional |
| US17 | Playable Finale | Play the Pong or Snake game I just built. | Optional |

---

## Backlog Scoring & Prioritization (Sprint 0)

User value is scored as 3 = high, 2 = medium, and 1 = low, and story points are Fibonacci numbers. Priority score = user value ÷ story points.

| ID | Rank | User value | Story points | Priority score | Depends on | Type |
| --- | :---: | :---: | :---: | :---: | --- | --- |
| US1 | 1 | 3 | 2 | 1.50 | — | Required |
| US2 | 2 | 3 | 2 | 1.50 | US1 | Required |
| US3 | 3 | 3 | 3 | 1.00 | US2 | Required |
| US4 | 4 | 3 | 3 | 1.00 | US3 | Required |
| US5 | 5 | 3 | 5 | 0.60 | US4 | Required |
| US6 | 6 † | 3 | 8 | 0.38 | US4 | Required |
| US7 | 7 † | 3 | 5 | 0.60 | US6 | Required |
| US8 | 8 | 2 | 3 | 0.67 | US6 | Required |
| US10 | 9 | 2 | 3 | 0.67 | US6 | Required |
| US9 | 10 † | 2 | 3 | 0.67 | US7 | Required |
| US11 | 11 ‡ | 3 | 8 | 0.38 | US3, US6 | Optional |
| US13 | 12 ‡ | 1 | 2 | 0.50 | US7 | Optional |
| US12 | 13 | 2 | 3 | 0.67 | US10 | Optional |
| US15 | 14 | 2 | 3 | 0.67 | US5, US6 | Optional |
| US14 | 15 | 1 | 2 | 0.50 | US9 | Optional |
| US16 | 16 | 1 | 5 | 0.20 | US10 | Optional |
| US17 | 17 | 1 | 8 | 0.13 | US5, US7 | Optional |
| **Total** | | | **68** | | | 37 required, 31 optional |

**How we ranked:**

- **Required first:** Required stories rank above optional ones.
- **Priority score:** Within those, stories are ranked by priority score.
- **† Dependencies:** Ranked earlier because of dependencies: US6 is needed by US7–US10, and US7 is needed by US9.
- **‡ Team decision:** Ranked by team decision: US11 was the optional story the team wanted most, and US13 fit the space left in Sprint 3.
- **Final backlog:** The final backlog in the README is re-ranked strictly by priority score, moving stories only for dependencies.

---

## Team Capacity & Release Plan (Sprint 0)

```
Team capacity (story points per sprint): 16

Justification: five team members with full course loads. Sprint 1 is a short five-day sprint, and Thanksgiving falls in Sprint 2.
```

| Sprint | User stories (in order) | Planned | Remaining | Dependencies checked (Y/N) |
| --- | --- | :---: | :---: | :---: |
| Start | — | — | 68 | — |
| Sprint 1 (11/18–11/22) | US1, US2, US3, US4, US5 | 15 | 53 | Y |
| Sprint 2 (11/23–11/29) | US6, US7, US8 | 16 | 37 | Y |
| Sprint 3 (11/30–12/6) | US10, US9, US11 | 14 | 23 | Y |
| **Total** | 11 stories (all 10 required + US11) | 45 | — | — |

- **Capacity and releases:** No sprint exceeds capacity. Each sprint ends with a tagged release on `main` (v1, v2, v3).
- **Schedule:** Sprint 3 has a feature freeze on Thursday 12/3, leaving 12/4–12/5 for balancing, testing, and docs. The project is due 12/6.
- **Dependency check:** Sprint 1 stories each depend on the one before. In Sprint 2, US7 and US8 depend on US6, which comes first. In Sprint 3, US9 depends on US7 (Sprint 2), and US11 depends on US3 and US6 (Sprints 1–2).
- **Not planned (23 points):** US13, US12, US15, US14, US16, and US17, pulled in that order if a sprint finishes early.
- **Fallback plan:** If Sprint 3 runs short, cut US11 and protect US9 and US10.

---

## Sprint 0 Planning

- **Date:** Tuesday, Nov 17, 2026 (in-person meeting)
- **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron
- **Goal:** Product vision, user stories, story points and backlog ranking, UML diagrams, repository and development environment. No feature code.
- **Tasks:**
  - Write the 17 user stories with acceptance criteria
  - Score and rank the backlog
  - Build the release plan
  - Create UML use case, class, and US6 sequence diagrams
  - Write the roadmap and UI design rules (`docs/design.md`)
  - Set up agent rules, CI, and docs (PR #1)

---

## Sprint 1 Planning

- **Date:** Tuesday, Nov 17, 2026 (same meeting as Sprint 0)
- **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron
- **Goal:** A player can register, log in, start a run, see a stage, and run sample tests in the browser.
- **Stories:**
  - #2 US1: Register
  - #3 US2: Log In and Log Out
  - #4 US3: Choose a Difficulty and Start a Run
  - #5 US4: View the Stage and Write Code
  - #6 US5: Run Sample Tests (15 points total)

---

## Sprint 2 Planning (Re-plan)

- **Date:** Monday, Nov 24, 2026 (Meeting 2)
- **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron
- **Goal:** The player can play their own program in the browser, and the Overlord plays it to grade each stage; passing advances, failing costs a life.

In Sprint 1 the team changed how the game grades code, which changed the size of several stories (#13, #25).

**What changed:**

| Story | Sprint 0 plan | After the re-plan |
| --- | --- | --- |
| US5 | Run Sample Tests (5 points) | Play My Program (8 points): run and play your own program in the browser, including a finished game like Pong |
| US6 | Submit and Get Graded against hidden tests (8 points) | The Overlord Plays My Program (13 points): check scripts play the program instead of comparing its output |
| US11 | AI-Generated Campaigns, optional (8 points) | Required (13 points): the game depends on generated campaigns, and they also need generated check scripts |
| US16 | Contest a Verdict, optional | Removed: failure feedback and campaign validation handle wrong checks |
| US17 | Playable Finale, optional | Merged into US5 |

- **Backlog & capacity:** The backlog is still 68 points (58 required, 10 optional: US12–US15). Capacity was reset to 18 points per sprint. US4 (PR still in review) and US5 carried over from Sprint 1.
- **Stories:**
  - #6 US5: Play My Program (8, carried over)
  - #19 US6: The Overlord Plays My Program (13)
  - #27 US7: Lives, Checkpoints, and Stage Progression (5)
  - Planned: 26 points (8 over capacity because of the carried-over work).
- **Tasks:**
  - Issues created for the remaining stories (#27–#35) and their tasks (#37–#54)
  - #36 US6.5: Make check scripts the only grading data

---

## Sprint 3 Planning

- **Date:** Monday, Nov 30, 2026 (Meeting 3)
- **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron
- **Goal:** The timer runs, scores reach the leaderboard, the Overlord reacts and explains failures, and the Overlord writes new campaigns.
- **Stories (in order):**
  - #28 US8: Stage Timer (3)
  - #29 US9: Scores and Leaderboard (3)
  - #30 US10: Overlord Reactions and Failure Feedback (3)
  - #31 US11: AI-Generated Campaigns (13)
  - Planned: 22 points (4 over capacity: the 58 required points cannot fit in three sprints of 18, so the overflow went into the last sprint).
- **Schedule:** Feature freeze Thursday 12/3; v3 tagged by 12/5.

---

## Planned vs. Actual

A story counts in the sprint its pull request merged into `dev` (MST).

| Sprint | Finished stories (PRs) | Points |
| --- | --- | :---: |
| Sprint 1 | US1, US2, US3 (#7, 11/21) | 7 |
| Sprint 2 | US4 (#8, 11/24), US6 (#18, #20, #21, #22, #58, 11/24–11/25), US7 (#68, 11/28), US5 (#69, 11/29) | 29 |
| Sprint 3 | US8 (#71, 12/1), US9 (#75, 12/3), US10 (#78, 12/5), US11 (#73, 12/6) | 22 |

| Sprint | Remaining (Sprint 0 plan) | Remaining (actual) |
| --- | :---: | :---: |
| Start | 68 | 68 |
| Sprint 1 | 53 | 61 |
| Sprint 2 | 37 | 32 |
| Sprint 3 | 23 | 10 |

### Carried Over

- **US4 → Sprint 2:** PR opened 11/19, still in review when Sprint 1 ended, merged Monday 11/24.
- **US5 → Sprint 2:** Not finished in Sprint 1; merged 11/29.

### Not Done

- **Optional stories (10 points):** US12, US13, US14, US15.

### Why Planned and Actual Differ

Sprint 1 finished 7 of 15 planned points because US4 waited on review and US5 carried over. The re-plan made US5, US6, and US11 bigger and made US11 required, so the remaining work grew even though the backlog stayed at 68 points. Sprint 2 caught up with 29 points, and every required story was finished by the end of Sprint 3.
