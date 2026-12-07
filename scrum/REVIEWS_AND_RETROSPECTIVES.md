# Roko's Tasks: Sprint Reviews & Retrospectives

Riley and Tyler shared the Scrum Master role this project, so their meeting notes are combined here.

---

# Sprint 1 (Accounts, Starting a Run & Game Screen)

## Sprint 1 Review
* **Date:** Monday, Nov 24, 2026
* **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron
* **Goal:** A player can register, log in, start a run, see a stage, and play their own program in the browser (US1–US5).

### Completed Work & Demos
* **Setup:**
  * PR #1 (11/20): agent rules, CI, docs restructure, and the Sprint 1 issue drafts.
* **User Stories Merged:**
  * PR #7 (11/21) — US1: Register, US2: Log In and Log Out, US3: Choose a Difficulty and Start a Run.
    * Players register with a unique username and a hashed password, then log in and out.
    * A logged-in player picks one of six difficulty tiers and starts a run on a validated campaign.
* **Carried to Sprint 2:**
  * US4 (View the Stage and Write Code): PR #8 opened 11/19 but was still waiting on review when the sprint ended.
  * US5 (Play My Program): not finished.

---

## Sprint 1 Retrospective (Meeting 2)
* **Date:** Monday, Nov 24, 2026
* **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron

### What Worked
* Creative design is going well: the neon look, the shared design rules in `docs/design.md`, and Riley's story notes all landed early.

### What Didn't Work
* The agentic workflow had issues. The agent rules were unclear in places, so agents produced work that had to be redone.
* PR reviews were confusing: it wasn't always clear what to check or how to test a PR.
* Tickets were confusing.
* We didn't get much work done: 7 of 18 planned points merged. US4 waited on review over the weekend, and US5 carried over.
* Capacity wasn't weighed when we planned the sprint.

### Action Items for Sprint 2
* Clarify and fix the agentic coding workflow.
* Write down what each label means, including the P-system for priority (P0 is the highest).
* Make a GitHub Projects board instead of tracking work only in issues and Discord.
* Make sure capacity ratings are considered when planning.

### Discussion Notes From Meeting
* **Change in priorities:** the Overlord now grades a stage by playing the player's program, and AI-generated campaigns (US11) became a required story (#13).
* **LLM logic:** the Overlord builds the finished program first, then prompts the player to build it stage by stage. We also weighed a hybrid approach to AI-generated levels, which would be more work.
* Issues don't close automatically when their PR merges.
* Keep working on the UI layout. That night the team chose text bubbles for the Overlord over a fixed text bar (see [CREATIVE_SECTION.md](CREATIVE_SECTION.md)).

---

# Sprint 2 (Grading, Lives & Playing Your Program)

## Sprint 2 Review
* **Date:** Monday, Nov 30, 2026
* **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron
* **Goal:** The player can play their own program in the browser (US5, carried over), and the Overlord plays it to grade each stage. Passing advances; failing costs a life.

### Completed Work & Demos
* **User Stories Merged:**
  * PR #8 (11/24) — US4: View the Stage and Write Code (carried over from Sprint 1).
    * The Overlord's prompt is the first message in its feed, beside an empty Python editor. In-progress code survives a refresh, and starting a new run asks before abandoning the current one.
  * PRs #18, #20, #21, #22 (11/24) and #58 (11/25) — US6: The Overlord Plays My Program.
    * Player code runs in its own sandboxed runner container.
    * Check scripts play the program to grade it; the ASCII Pong seed campaign ships with them.
    * Submit shows the Overlord's verdict. Check scripts are now the only grading data, and the runner is hardened.
  * PR #68 (11/28) — US7: Lives, Checkpoints, and Stage Progression.
    * A pass saves a checkpoint and opens the next stage with the code preloaded. A fail costs a life, and the victory and game-over screens show the score breakdown.
  * PR #69 (11/29) — US5: Play My Program (carried over from Sprint 1).
    * Run plays the program in the browser like `python main.py`, with typed input or live keys, so a Pong program is playable.
* **Fixes & Docs:**
  * PR #57 (11/24): `make dev` runs in Compose, so it starts the database and can grade.
  * PR #26 (11/25): consolidated the grading docs and agent rules. US16 (Contest a Verdict) was removed, and US17 (Playable Finale) was merged into US5.
  * PRs #61, #62 (11/26): `make down` removes `web-dev`; runner docs updated.
* **Release:** v1 (PR #65, 11/25).

---

## Sprint 2 Retrospective (Meeting 3)
* **Date:** Monday, Nov 30, 2026
* **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron

### Previous Action Items Status (from Sprint 1 Retro)
* **Fix the agentic workflow:** Carried out. The agent rules and grading docs were consolidated (PR #26).
* **Write down label meanings:** Carried out. Labels, the P0–P2 priorities, and issue start steps are documented (PR #12).
* **GitHub Projects board:** Not yet. Richard took on weekly boards at this meeting.
* **Consider capacity:** Partially. Sprint 2 finished 29 points against a capacity of 18 while catching up on carried-over work.

### What Worked
* Last week went well, especially considering Thanksgiving: US4, US5, US6, and US7 all merged.
* Good communication.

### What Didn't Work
* Issues don't close automatically when a PR merges (the msu-denver org doesn't auto-close into `dev`), so finished stories stayed open.

### Action Items for Sprint 3
* Close the issue by hand when its PR merges.
* Lock in on the last required stories (US8–US11).
* Prioritize the remaining required stories and docs, then try to pick up a couple of optional ones.

### Discussion Notes From Meeting
* **Timer:** a depleting bar rather than a numeric timer.
* **Roles for the end of the project:**
  * **Tyler:** daily standups, meeting notes, and retrospectives.
  * **Riley:** with Cameron.
  * **Stephanie:** testing chart.
  * **Richard:** weekly boards and repo cleanup.

---

# Sprint 3 (Timer, Scores, Overlord Reactions & AI Campaigns)

## Sprint 3 Review
* **Date:** Saturday, Dec 5, 2026
* **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron
* **Goal:** The Overlord writes new campaigns, the timer runs, the Overlord reacts and explains failures, and scores reach the leaderboard (US11, US8, US10, US9).

### Completed Work & Demos
* **User Stories Merged:**
  * PR #71 (12/1) — US8: Stage Timer.
    * Each stage has a countdown that survives a refresh. At 00:00 the code is submitted automatically, and the server enforces the deadline.
  * PR #75 (12/3) — US9: Scores and Leaderboard.
    * Won campaigns are scored (stage points plus a survival bonus), and the leaderboard shows the top 20 overall and for each difficulty.
  * PR #78 (12/5) — US10: Overlord Reactions and Failure Feedback.
    * The Overlord reacts to game events in its feed, failed stages show the broken rule and the program's last screen, and the tone escalates as the timer runs down.
  * PR #73 — US11: AI-Generated Campaigns.
    * A background job generates campaigns when a tier's pool runs low. Only campaigns that pass validation join the pool, and every live LLM call counts against a budget cap.
* **Fixes & Docs:**
  * PR #67 (11/30): documented the plain-script stage contract.
  * PR #74 (12/5): README cleanup.
  * PR #77 (12/5): Submit can stop a program that is waiting for input.
* **Release:** v2 (PR #70, 11/30).
* **Not Done:** optional stories US12–US15.

---

## Sprint 3 Retrospective (Meeting 4)
* **Date:** Saturday, Dec 5, 2026
* **Attendees:** Tyler, Richard, Riley, Stephanie, Cameron

### Previous Action Items Status (from Sprint 2 Retro)
* **Close issues on merge:** Carried out. Story issues were closed within a day or two of their PRs merging.
* **Lock in on the last required stories:** Carried out. US8, US9, and US10 merged, and US11 is in review.
* **Pick up optional stories:** Not carried out. The required stories and docs took the whole sprint.

### What Worked
* Great work: we got things done early.
* For how busy everyone was, we got a lot done.

### What Didn't Work
* Windows build issues are still not resolved.
* We didn't post in the daily standups consistently.

### Action Items for Final Steps
* Compile the documents for the assignment.
* Fix the Windows build issue during repo cleanup.
* Finish the open reviews.
* Richard cleans up the repo and turns it in.
* Tyler deploys to production.
* Everyone playtests production and posts review notes in Discord.

### Discussion Notes From Meeting
* We may drop some Overlord dialogue to focus on tests.
