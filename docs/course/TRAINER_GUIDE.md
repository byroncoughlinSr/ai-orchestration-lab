# Building AI Orchestration Projects: Trainer Guide

A two-day, hands-on course for up to 20 students. Each student starts with a Linux laptop and nothing
else: no OpenWork and no API keys. By the end, each student has set up a working multi-agent system,
run it, broken it on purpose, adapted it to a task from their own business, and filled in a design they
can take back to work.

| | |
| --- | --- |
| **Audience** | Professionals who can read and lightly edit Python and use a terminal with guidance |
| **Length** | 2 days, about 6 hours of teaching each (9:00 to 16:30 with breaks) |
| **Class size** | Up to 20, each on their own Linux computer |
| **Materials** | This guide, the [Student Workbook](STUDENT_WORKBOOK.md), the [Project Design Template](PROJECT_DESIGN_TEMPLATE.md), the lab repository |
| **Background reading for you** | [Training Guide](../TRAINING_GUIDE.md): the story of how this lab was built and what was learned |
| **Model access** | Each student's own free Google AI Studio (Gemini) key |

How to use this guide: each module lists its goal, timing, what you say (talking points), what students
do (with the workbook section), a checkpoint to confirm that everyone is through before you move on, and
the problems you are most likely to see. Students follow the workbook, and you teach from this guide.

---

## Learning outcomes

By the end of the course, students can:

1. Explain the parts of an orchestration system (orchestrator, agent, model, session, gateway, event
   stream, permissions) and how they fit together.
2. Set up OpenWork, connect a model provider and prepare a project workspace, then verify the setup with
   a pre-run check.
3. Run a two-agent workflow, find its outputs and logs, and explain what happened from them.
4. Explain why safety must be enforced by the system (permission rules), not by the prompt, and why a
   human approves permissions.
5. Recognize and handle failure: timeouts, provider errors, missing setup.
6. Change agent roles, instructions, output requirements and models.
7. Adapt the producer → reviewer pattern to a real task from their business, and run it on a sample
   document.
8. Write a design for an orchestration project at their business, covering data, cost, safety and human
   checkpoints.

---

## Agenda

### Day 1: foundations and first run

| Time | Module | Workbook |
| --- | --- | --- |
| 9:00 | M0 Welcome, outcomes and ground rules | — |
| 9:30 | M1 What orchestration is | Part 1 |
| 10:30 | *Break* | |
| 10:45 | M2 Set up the computer: Python, the lab, OpenWork | Lab 1 |
| 12:15 | *Lunch* | |
| 13:00 | M3 Model access: a key, a provider and the pre-run check | Lab 2 |
| 14:00 | M4 The first orchestrated run | Lab 3 |
| 15:00 | *Break* | |
| 15:15 | M5 Inside the code: how the pieces connect | Lab 4 |
| 16:15 | Day 1 review and quiz | Quiz 1 |

### Day 2: control, customization and your own project

| Time | Module | Workbook |
| --- | --- | --- |
| 9:00 | Day 1 recap: check that everyone is ready | — |
| 9:15 | M6 Safety and failure: permissions, timeouts, a run broken on purpose | Lab 5 |
| 10:15 | *Break* | |
| 10:30 | M7 Customize the agents: roles, instructions, output contracts | Lab 6 |
| 11:30 | M8 Orchestration patterns and designing for your business | Part 2 and design template |
| 12:15 | *Lunch* | |
| 13:00 | M9 Final project: build your business workflow | Lab 7 |
| 15:00 | *Break* | |
| 15:15 | M10 Showcase and taking it back to work | Showcase |
| 16:15 | Course review, final quiz and close | Quiz 2 |

If you fall behind, shorten M5 (code reading) and M8 (patterns), not the final project. The final
project is what students take home.

---

## Before the course

### Two weeks before: a full dry run on a clean machine

Do the whole Student Workbook yourself on a freshly installed Linux computer with a brand-new Google
account. This is the most important preparation step. Some details could not be pinned down when this
guide was written, so record them as you go:

- [ ] **OpenWork download and install on Linux.** Get it from <https://openworklabs.com/download> (the
      GitHub page, <https://github.com/different-ai/openwork>, links there). Note the package format, the
      install command and the download size, and write the exact steps into workbook Lab 1, step 4.
- [ ] **Adding a workspace in OpenWork.** Note the exact menu clicks and write them into Lab 1, step 6.
- [ ] **Connecting the Google provider in OpenWork.** Note the exact clicks and the provider's name in
      the list. Check OpenWork's docs at <https://openworklabs.com/docs> for adding a model and its key.
      Write the steps into Lab 2, step 3.
- [ ] **Model names.** Run `python3 -m scripts.preflight` after connecting Google. If
      `gemini-2.5-flash` is no longer offered, choose a current Gemini model, and update the workbook and
      `scripts/agents.py` in your copy of the lab.
- [ ] **Free-tier terms and limits.** Read the current Gemini API pricing and terms. Note the free-tier
      requests per minute and per day, and whether prompts on the free tier may be used by Google. One
      full run makes two model requests. A student does about 8 to 12 runs over the course.
- [ ] **Python version.** The lab is developed on Python 3.14. Ubuntu 26.04 includes it. If students
      have older releases, test the lab on their Python version during the dry run and decide whether to
      require 3.14.
- [ ] **A built-in free model.** Check whether a fresh OpenWork install offers a free model with no key.
      The lab machine had one called `openwork-free`. If it does, it makes a good backup when a student's
      Google key fails.
- [ ] **Time each lab.** Adjust the agenda to your timings.

### One week before: email the students

Send them this list (copy it and adapt it):

> Please bring a Linux laptop (Ubuntu 26.04 recommended) that you can install software on, with its
> charger. Before the course:
> 1. Run `python3 --version` in a terminal. It should be 3.14 or newer. If it isn't, reply to this email.
> 2. Install git: `sudo apt install git`.
> 3. Make sure you can sign in to a Google account in your browser. On day 1 you'll use it to create a
>    free Gemini API key. A personal account is fine. Some work accounts block AI Studio.
> 4. Think of one repetitive task at work that involves reading or writing text: replying to customer
>    emails, summarizing reports, checking documents against a policy, drafting proposals. On day 2
>    you'll automate it. Bring one **non-confidential** example document (or make up a realistic one).

### The day before

- [ ] Room Wi-Fi works for 20 people downloading at once. Have the OpenWork installer on a few USB
      sticks as a backup.
- [ ] Your own machine has the lab ready (`python3 -m scripts.preflight` says READY), and your screen
      is projected with a large terminal font.
- [ ] If you have an Anthropic key, connect it on your machine for the optional demos in M6.
- [ ] Print the [Project Design Template](PROJECT_DESIGN_TEMPLATE.md), one per student, or share it.
- [ ] Prepare 3 sample business documents (for example a customer complaint, a supplier quote and a job
      application) for students who don't bring one.

### Ground rules to announce on day 1

1. **No confidential data.** Free-tier model access may let the provider use what is sent. Only use
   public, made-up or anonymized text in class.
2. **API keys are passwords.** Never paste one into a chat, a file in the project, a screenshot or a
   slide.
3. **Live runs cost requests.** Preview first (it's free), then run live.
4. **Stuck for more than 5 minutes? Raise your hand.** Pair up with a neighbour.

---

## M0 Welcome, outcomes and ground rules (30 min)

**Goal:** students know what they'll build and how the two days work.

Talking points:
- Today: from an empty laptop to two AI agents working together, with a human in control. Tomorrow:
  your own business workflow.
- Show the end result first: on your machine, open a finished `outputs/orchestrator_*/` folder and
  show `research_report.md`, `critic_review.md` and `run.json`. "By lunch tomorrow, you'll have made one
  of these for your own work."
- Go through the ground rules above.
- Quick round: each student names the repetitive task they brought. Write them on the board, because
  you'll return to them in M8.

---

## M1 What orchestration is (60 min)

**Goal:** students can name and explain the parts of an orchestration system.
**Workbook:** Part 1.

Talking points, in this order:

1. **The problem.** One AI chat gives one answer. Real work has steps: draft, check, fix, approve.
   Orchestration is coordinating several AI workers through those steps, the way a manager coordinates
   a team.
2. **Orchestrator.** The coordinator. It decides who works next, what they're told, when they're done,
   what is passed on, and what happens when something goes wrong. It does no "thinking" itself. In this
   lab it's ordinary Python code: `scripts/orchestrator.py`.
3. **Agent compared with model.** Draw this on the board: *an agent is a role; a model is the engine.*
   Researcher and Critic are roles (job descriptions). Gemini and Claude are engines. One engine can
   play two roles, and a role can switch engines.
4. **Session.** An agent's working conversation. Each agent gets its own session, so its work stays
   separate and easy to follow.
5. **OpenWork and OpenCode.** OpenWork is the desktop app and gateway. OpenCode (inside it) runs the
   agents and calls the model. Our Python never talks to Google directly and never holds the Google key.
   OpenWork does. Draw this:

   ```
   Python orchestrator ──► OpenWork gateway ──► OpenCode ──► model provider (Google, Anthropic)
           ▲                                       │
           └──────────── event stream ◄────────────┘
   ```

6. **Event stream.** A live feed of what's happening (session busy, idle, error, permission asked). The
   orchestrator watches it instead of guessing when an agent has finished.
7. **Tools and permissions.** Agents can be given tools: reading files, running commands, browsing.
   Permission rules decide what is allowed. In this lab, agents get **no tools at all**. They only read
   and write text. A human approves any permission. This is the most important design choice in the
   course, and M6 goes deeper.
8. **MCP** (Model Context Protocol): a standard way to plug tools into agents. It's a connector, not an
   orchestrator.

Activity (15 min, pairs): workbook Exercise 1.1. Map one student's business task onto the parts: who
would the agents be, what is handed from one to the next, where does a human approve?

**Checkpoint:** ask 3 students: "What's the difference between an agent and a model?" and "Why doesn't
our Python hold the API key?"

---

## M2 Set up the computer (90 min)

**Goal:** every student has the lab cloned, the tests passing, and OpenWork installed and running with a
workspace for the lab.
**Workbook:** Lab 1.

Demonstrate each step on the projector, then let students do it. Walk the room.

Talking points:
- **Tests come first, even before OpenWork.** 300+ tests run offline in seconds. This is how
  professionals know their code works before spending money on live calls.
- **No packages to install.** The lab uses only Python's standard library. That's on purpose: fewer
  moving parts, nothing to break.
- **The token file.** When OpenWork starts, it creates a token file. Our Python reads it to log in to
  the gateway. It's a password, so we make it private (`chmod 600`). Show `ls -l` before and after.
- **The workspace** tells OpenWork which folder it may work in. The lab finds its workspace by its
  folder path, so nothing has to be copied into settings files.

**Checkpoint:** everyone has seen the tests print `OK`, and OpenWork is open with the lab folder added as
a workspace. Use a quick show of hands, or sticky notes on laptops (green: done, red: help).

Common problems:

| Symptom | Fix |
| --- | --- |
| `python3: command not found`, or an old version | Install Python 3.14 (decide the method in your dry run). |
| `git clone` fails | Check the Wi-Fi and proxy. Fallback: download the ZIP from GitHub, or copy it from a USB stick. |
| Tests fail before anything was changed | Make sure they are run from the project folder, with `python3 -m unittest discover -s tests -t .` |
| OpenWork won't start | Check the install format from your dry run. Try starting it from a terminal to see errors. |
| Workspace added for the wrong folder | Remove it and add the exact lab folder (not its parent, not a link). |

---

## M3 Model access and the pre-run check (60 min)

**Goal:** every student has a Gemini key connected in OpenWork, both roles set to Gemini, and the
pre-run check reports READY.
**Workbook:** Lab 2.

Talking points:
- **Where the key lives.** In OpenWork's credential store, never in our project. Show `grep -ri "api_key"
  scripts/` finding nothing. One key serves every OpenWork workspace.
- **Free tier, two catches.** (1) Limits: a few requests per minute and per day, which is why the
  orchestrator waits 60 seconds between agents. (2) Privacy: on the free tier the provider may use what
  you send to improve its products (confirm the current terms in your dry run). At work, use a paid key
  or an enterprise agreement for anything confidential.
- **The pre-run check** (`python3 -m scripts.preflight`) is the habit: run it before every live run. It
  only reads, and it tells you how to fix whatever it finds.
- **The first failure is planned.** The lab's Critic is set up for Anthropic's Claude, which students
  don't have, so the check fails on "Critic model". This is the first lesson in agents compared with
  models: change one line, and the same role uses a different engine.

Demonstrate: run the check, read the FAIL and its Fix line aloud, change `CRITIC_PROVIDER_ID` and
`CRITIC_MODEL_ID` in `scripts/agents.py`, and run it again until it says READY.

Discussion point: the lab originally used two different providers on purpose, so the reviewer
"thinks differently" from the writer. Same-model review still catches many problems, but ask: "What do
we lose when the Critic is the same model as the Researcher?" (Shared blind spots.) If the catalog
offers a second Gemini model, students can use it for the Critic.

**Checkpoint:** every laptop shows `Result: READY for a live run.`

Common problems:

| Symptom | Fix |
| --- | --- |
| "provider google not connected" | The key wasn't saved in OpenWork, or was saved under a different provider. Redo Lab 2, step 3. |
| "does not offer this model" | The model name changed. Use the name from your dry run. |
| "Project workspace" fails | The workspace points at another folder. See M2's problems table. |
| "Token file private" fails | `chmod 600` the file named in the message. |
| Google AI Studio refuses to make a key | Work accounts can block it. Use a personal Google account. |

---

## M4 The first orchestrated run (60 min)

**Goal:** every student completes a live Researcher → Critic run and can explain the run from its
outputs.
**Workbook:** Lab 3.

Sequence on the projector:
1. **Preview** (`python3 -m scripts.orchestrator`): free and sends nothing. Point out the roles, the
   models and `rules=[... 'deny' ...]` (no tools).
2. **Monitor** in a second terminal (`python3 -m scripts.monitor`): it shows events without any text
   from the agents. Explain that it records IDs, types and statuses on purpose, not content (privacy by
   design).
3. **Live run** with a topic of the student's choice. While it runs (2 to 4 minutes), narrate what the
   log lines mean: monitor connected, session created, prompt sent, busy, idle, report saved, the 60 s
   handoff wait, the Critic, review saved, usage reported.
4. **Read the outputs** together: the report, the review, then `run.json` (status, stage, session IDs,
   timings) and the log in `logs/`.

Talking points:
- **The handoff.** The Researcher's full report is passed to the Critic between markers
  (`<<<RESEARCH_REPORT_START>>>`). The Critic is told to treat it as material to review, not
  instructions. This is a first defence against one agent's output steering the next (prompt
  injection).
- **The output contract.** The orchestrator checks that the report has its required sections before
  passing it on. Bad output stops the run instead of polluting the next step.
- **Exit codes:** 0 completed, 1 failed, 2 paused for a human.

Pacing: 20 students' runs spread themselves out. If some hit the per-minute limit, have them wait a
minute and run again. That's a live lesson in rate limits.

**Checkpoint:** each student shows you their `critic_review.md` and states the Critic's quality rating.

---

## M5 Inside the code (60 min)

**Goal:** students can find where each responsibility lives and read the main flow.
**Workbook:** Lab 4.

Walk through the files in the order a request travels, for 5 to 8 minutes each. Open each one on the
projector:

| File | Point out |
| --- | --- |
| `scripts/config.py` | Settings are found automatically (folder, port, token, workspace), so it runs on any machine. |
| `scripts/gateway.py` | The only place that does HTTP. It reads the token and never prints it. `lab_workspace()` finds the workspace. |
| `scripts/sessions.py` | Create a session, send a prompt, read messages, abort. Small functions, each with one job. |
| `scripts/agents.py` | Roles as **data**: instructions, model, permission rules, required sections. Tomorrow you'll edit this. |
| `scripts/orchestrator.py` | `Orchestrator.run()`: read it top to bottom. It's the workflow from M4 in about 40 lines. |
| `scripts/monitor.py` | It listens to events in the background and reconnects when the stream drops. |

Talking point: **separation of responsibilities.** The orchestrator doesn't know about HTTP, and the
gateway doesn't know about Researchers. That's what makes each piece testable, and why the tests
didn't need OpenWork.

Activity: workbook Lab 4 (a guided scavenger hunt of questions answered by reading the code).

---

## Day 1 review (15 min)

Run Quiz 1 from the workbook out loud. Ask each student to leave OpenWork installed and their key
connected, and to bring a non-confidential example document tomorrow.

---

## Day 2 recap (15 min)

Everyone runs `python3 -m scripts.preflight` and shows READY. Fix stragglers while the others answer:
"What surprised you yesterday?"

---

## M6 Safety and failure (60 min)

**Goal:** students understand enforced permissions and see failure handling work.
**Workbook:** Lab 5.

Part A, permissions (25 min). Talking points:
- **A prompt is not a security boundary.** "Please don't read files" is a request. A permission rule is
  enforced by the system: with deny-all, OpenCode doesn't even offer the model any tools.
- **The rules the lab uses:** `[{"permission": "*", "pattern": "*", "action": "deny"}]`. Rules are
  checked in order and **the last matching rule wins**.
- **How we know:** tell the story of the boundary test in the Training Guide, section 11.2. A canary
  file with a secret code; three sessions (deny-all, deny then allow read, allow read then deny); only
  the control read the code. The point is to test your safety, not assume it, and to include a control
  so "nothing happened" really means "it was blocked".
- **Humans approve.** If an agent asks for a permission, the orchestrator pauses (exit code 2) and
  leaves the request for a human. It never answers automatically, and never with "always".

Optional demo (only if you connected an Anthropic key): `python3 -m scripts.boundary_test` on your
machine. It makes three short model calls.

Part B, failure on purpose (35 min). Students:
1. Quit OpenWork, then run the pre-run check: see "OpenWork running" fail with its fix. Restart
   OpenWork.
2. Run live with a deliberately short timeout (`--timeout 5`): the Researcher can't finish in 5 seconds,
   so the run fails, the orchestrator **aborts** the running session, doesn't retry, stops the monitor
   and records it all in `run.json`.

Talking point: **design for failure.** Connections drop, providers rate-limit, models misbehave. Check
for each: does the system stop safely, leave nothing running unattended, and record what happened? Ask
why the lab never retries automatically. (Retries can duplicate actions and costs; a human should
decide.)

---

## M7 Customize the agents (60 min)

**Goal:** students change a role safely and understand the output contract.
**Workbook:** Lab 6.

Students, in a git branch:
1. Change the Researcher's report sections: add a "Recommendations" section to both the instructions
   and `required_sections`.
2. Preview, then run live, and check the new section is in the report.
3. Run the tests: see which fail (`tests/test_agent_sessions.py` checks the reference wording). Explain
   that tests describe expected behaviour. When you change the behaviour on purpose, you update the
   tests.

Talking points:
- **Instructions and validation are a contract.** If you require a section the instructions don't ask
  for, every run fails validation. If you ask for one but don't require it, a missing section slips
  through.
- **Write instructions like a job description:** role, inputs, exact output format, what not to do
  ("Never invent citations"), and "write the report only: no preamble".
- **Git branches** let you experiment and return to the working version (`git switch main`).

---

## M8 Patterns and designing for your business (45 min)

**Goal:** students choose a pattern for their task and fill in the design template.
**Workbook:** Part 2, plus the [Project Design Template](PROJECT_DESIGN_TEMPLATE.md).

Teach the patterns (workbook Part 2 has the diagrams):

| Pattern | Shape | Business example |
| --- | --- | --- |
| Producer → reviewer | draft, then critique | Reply to a complaint, then check tone and policy |
| Pipeline | A → B → C, each transforms | Extract invoice fields, then validate, then summarize |
| Router | a classifier picks the next agent | Triage support emails to billing, technical or sales |
| Fan-out / fan-in | several agents in parallel, then merge | Three reviewers (legal, finance, brand), then a summary |
| Human gate | the workflow pauses for approval | Nothing is sent to a customer until a person approves |

Talking point: **start with producer → reviewer plus a human gate.** It's what this lab already does, it
fits most text tasks, and it keeps a person in charge. Move on to the others only when there's a clear
need.

Activity (25 min): each student fills in sections 1 to 6 of the design template for the task they
named in M0. Circulate and push back on: confidential data on free keys, missing human approval before
anything leaves the company, and vague output formats.

---

## M9 Final project: build your business workflow (120 min)

**Goal:** each student runs their own producer → reviewer workflow on their sample document.
**Workbook:** Lab 7.

Students adapt `scripts/agents.py` on a new branch:
- The Researcher becomes their **producer** (for example "Support Reply Drafter"). They rewrite its
  instructions, required sections and task sentence.
- The Critic becomes their **reviewer** (for example "Policy and Tone Reviewer"). They rewrite its
  instructions and sections.
- They keep the variable names `RESEARCHER` and `CRITIC` and the functions `research_task` and
  `critique_task`, so the orchestrator doesn't need changing.
- They put their sample document in `inbox/` and run with `--topic-file inbox/<file>.txt`.

How to coach:
- First 30 minutes: instructions only, checked with preview. No live runs until the instructions are
  clear and the sections match.
- Encourage short documents (under a page) for fast iterations.
- Ask each student: "What would a human check before this output is used for real?" Write the answer
  into their design template, section 7.
- Fast finishers: add a "Recommendations" or "Risk rating" section to the reviewer, try a second Gemini
  model for the reviewer and compare, or write the design for a three-agent pipeline.

Common problems:

| Symptom | Fix |
| --- | --- |
| Run fails with "output missing sections: ..." | The model left out a required heading, or the instructions and `required_sections` use different words. Use exactly the same heading words in both. |
| Python error after editing `agents.py` | Usually a quote or bracket. Run the preview, which shows the error line. `git diff` shows what changed. |
| Output is generic | Instructions are too vague. Add the audience, the tone, the length and an example of a good output. |
| Reviewer rewrites instead of reviewing | Add "You do not rewrite it; you assess it" (copy it from the original Critic). |
| Rate-limited | Wait a minute. Use preview while waiting. |

---

## M10 Showcase and taking it back to work (60 min)

**Goal:** students present their work, and leave with a realistic plan.

Showcase (35 min): 5 or 6 volunteers, 4 minutes each. Show the input, the producer's output and the
reviewer's verdict, and say what a human would check before using it for real.

Taking it back to work (25 min). Talking points, matching design template sections 7 to 10:
- **Data:** a paid or enterprise key for real data, and check what the provider may retain. Never put
  keys in code.
- **Cost:** tokens per run times runs per day. The lab can report usage per run (`scripts/usage.py`). A
  pilot gives you the real numbers.
- **Safety:** start text-only (deny-all), add tools one at a time with narrow allow rules, and test each
  boundary the way the lab did, with a control.
- **Humans:** decide which outputs a person must approve before they are used, and log every run.
- **Start small:** one workflow, one team, measure the time saved and the error rate, then expand.
- **Run the assessment first** on the target machine: `python3 -m assessment --project .`

---

## Course review and close (15 min)

Quiz 2 from the workbook. Collect feedback. Remind students:
- Their lab copy, including the final project branch, is theirs to keep.
- Revoke or limit the free key if they won't use it, at <https://aistudio.google.com/apikey>.
- The Training Guide is the deeper reading for after the course.

---

## Answer key

### Quiz 1 (day 1)

1. *Agent compared with model?* An agent is a role (instructions and a job). A model is the engine that
   generates the text. One model can play several agents, and an agent can switch models.
2. *Why doesn't the Python code hold the API key?* OpenWork holds it in its credential store. The
   orchestrator only uses OpenWork's client token, so fewer places hold secrets and the key can't leak
   from the project.
3. *What does the event stream tell the orchestrator?* When sessions are busy, idle or in error, and
   when permissions or questions are asked, so it knows when an agent has finished and when to stop.
4. *Why run the pre-run check before every live run?* It catches setup problems (OpenWork closed, key
   missing, wrong model) for free, before a live run spends requests and fails halfway.
5. *What happens between the Researcher and the Critic?* The report is checked for its required
   sections, saved, wrapped in markers, and the orchestrator waits the handoff delay (rate limits)
   before the Critic starts.

### Quiz 2 (day 2)

1. *Why isn't "do not read files" in a prompt enough?* The model may ignore it. Only a system-enforced
   permission rule is a boundary. With deny-all, no tools are offered at all.
2. *Two rules, "allow read" then "deny all": can the agent read?* No. The last matching rule wins.
3. *What does the orchestrator do on a timeout?* It fails the run, aborts the still-running session,
   doesn't retry, stops the monitor and records the reason in `run.json` and the log.
4. *Why no automatic retries?* A retry can repeat actions and costs, and hide a real problem. A human
   decides.
5. *What must match between an agent's instructions and its `required_sections`?* The section headings,
   word for word. Otherwise valid output fails validation, or missing sections slip through.
6. *Name two things to settle before using real business data.* Any two of: a paid or enterprise key
   with suitable data terms; what the provider retains; human approval before output is used; logging;
   cost estimate; access to keys.

### Workbook Lab 4 (code scavenger hunt)

1. `scripts/gateway.py`, `load_client_token()`.
2. `DENY_ALL_TOOLS` in `scripts/agents.py`, used as each role's `permission_rules`.
3. In `Orchestrator.run()` in `scripts/orchestrator.py`: monitor, Researcher, save, handoff, delay,
   Critic, save, stop the monitor, report usage.
4. 60 seconds (`HANDOFF_DELAY_SECONDS`), so the provider's per-minute limit can reset.
5. In `finally:` in `Orchestrator.run()`, so it runs even when the run fails.
