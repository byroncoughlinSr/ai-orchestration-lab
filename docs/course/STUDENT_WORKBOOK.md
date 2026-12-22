# Building AI Orchestration Projects: Student Workbook

Over two days you'll set up a multi-agent AI system on your own computer, run it, break it on purpose,
change it, and adapt it to a task from your own work. Your trainer will walk through each part. This
workbook has every command and step, so you can also go back to it after the course.

**Before you start**
- You need a Linux computer, a terminal, an internet connection and a Google account.
- Run every command from the project folder (`~/ai-orchestration-lab`) unless a step says otherwise.
- Lines starting with `$` are commands. Type them without the `$`.
- ✅ marks a **checkpoint**. Don't move on until you see the result it describes.

**Class rules**
1. Use no confidential data: only public, made-up or anonymized text.
2. Your API key is a password. Never paste it into chat, a project file or a screenshot.
3. Preview first (it's free), then run live.
4. Stuck for more than 5 minutes? Ask your neighbour or the trainer.

---

## Part 1: Concepts

| Term | Meaning | In this lab |
| --- | --- | --- |
| **Orchestrator** | The coordinator: who works next, on what, and what happens when something fails | `scripts/orchestrator.py` |
| **Agent** | A role: a job description with instructions | Researcher, Critic (`scripts/agents.py`) |
| **Model** | The AI engine that generates the text | Gemini (Google), Claude (Anthropic) |
| **Session** | One agent's working conversation | Each agent gets its own |
| **Gateway** | The controlled, logged-in connection to the agent service | OpenWork's gateway (`scripts/gateway.py`) |
| **Event stream** | A live feed of what agents are doing | `scripts/monitor.py` watches it |
| **Permission rule** | What an agent is allowed to do, enforced by the system | Deny everything: agents are text-only |
| **Handoff** | Passing one agent's output to the next | The report is passed to the Critic |
| **MCP** | A standard way to connect tools to agents | Not used here: no tools |

Remember: **an agent is a role; a model is the engine.**

```
Python orchestrator ──► OpenWork gateway ──► OpenCode ──► model provider (Google, Anthropic)
        ▲                                       │
        └──────────── event stream ◄────────────┘
```

Your Python code never talks to Google directly and never holds the Google key. OpenWork does.

### Exercise 1.1: map a task you do at work (pairs)

Pick a repetitive task one of you does at work. Fill in:

| Question | Your answer |
| --- | --- |
| What goes in? (an email, a report, a form…) | |
| Agent 1: what does it produce? | |
| Agent 2: what does it check? | |
| What is handed from agent 1 to agent 2? | |
| Where must a human approve before the result is used? | |
| What could go wrong? | |

---

## Lab 1: Set up your computer

### Step 1: check Python and git

```
$ python3 --version
$ git --version
```

✅ Python is 3.14 or newer, and git prints a version. (If `python3` is older but `python3.14` exists,
type `python3.14` wherever this workbook says `python3`.)

### Step 2: get the lab

```
$ cd ~
$ git clone https://github.com/byroncoughlinSr/ai-orchestration-lab.git
$ cd ai-orchestration-lab
$ ls
```

✅ You see `README.md`, `scripts/`, `tests/`, `docs/` and other files.

### Step 3: run the tests

```
$ python3 -m unittest discover -s tests -t .
```

The tests check the whole lab in a few seconds without contacting any AI service. There's nothing to
install: the lab uses only Python's standard library.

✅ The last line says `OK`.

### Step 4: install OpenWork

OpenWork is the desktop app that runs the agents. Download it from <https://openworklabs.com/download>.

*Trainer's install steps for this class:*

```
(the trainer fills these in after the dry run)
```

### Step 5: start OpenWork

Start the app and leave it running for the rest of the course. When it starts for the first time, it
creates its settings folder with a **token file**, which our Python uses to log in to OpenWork. Make the
token file private, because it works like a password:

```
$ ls -l ~/.config/com.differentai.openwork/openwork-server-tokens.json
$ chmod 600 ~/.config/com.differentai.openwork/openwork-server-tokens.json
$ ls -l ~/.config/com.differentai.openwork/openwork-server-tokens.json
```

✅ The second `ls -l` starts with `-rw-------` (only you can read it).

### Step 6: add the lab as a workspace

In OpenWork, add the folder `~/ai-orchestration-lab` as a workspace. Choose the lab folder itself, not
your home folder.

*Trainer's clicks for this class:*

```
(the trainer fills these in after the dry run)
```

✅ The lab's workspace appears in OpenWork.

---

## Lab 2: Model access and the pre-run check

### Step 1: run the pre-run check

```
$ python3 -m scripts.preflight
```

It checks everything a live run needs, and for each problem it prints a **Fix:** line. It only reads:
it sends no prompts and changes nothing.

✅ Python, OpenWork, the token and the workspace all show PASS. The two **model** lines FAIL, because
you haven't connected a model provider yet. That's expected.

### Step 2: create a free Gemini API key

1. Go to <https://aistudio.google.com/apikey> and sign in with your Google account.
2. Create an API key. Copy it, and **don't paste it anywhere except OpenWork**.

> **Free tier, two catches.** (1) Limits: only a few requests per minute and per day. (2) Privacy: on
> the free tier, Google may use what you send to improve its products. Never send confidential data
> with a free key. At work, use a paid key or your company's agreement.

### Step 3: connect Google in OpenWork

In OpenWork's provider settings, add your key for **Google**. OpenWork keeps it in its own credential
store. The key is never stored in the lab's files.

*Trainer's clicks for this class:*

```
(the trainer fills these in after the dry run)
```

Run the check again:

```
$ python3 -m scripts.preflight
```

✅ "Researcher model" now PASSES. "Critic model" still FAILS, with "provider anthropic not connected".

### Step 4: switch the Critic to Gemini

The Critic is set up to use Anthropic's Claude, which you don't have a key for. The **role** stays the
same, and you only change its **engine**. Open `scripts/agents.py` in your editor and find these lines
near the top:

```python
CRITIC_PROVIDER_ID = "anthropic"
CRITIC_MODEL_ID = "claude-haiku-5-5"
```

Change them to:

```python
CRITIC_PROVIDER_ID = "google"
CRITIC_MODEL_ID = "gemini-2.5-flash"
```

(If your trainer gives a different model name, use that one.) Save the file and run the check again:

```
$ python3 -m scripts.preflight
```

✅ `Result: READY for a live run.` (A WARN for the AI Usage Monitor is fine. It's optional.)

**Think about it:** the lab first used two different companies' models so the reviewer would "think
differently" from the writer. What might we lose when the same model writes and reviews?

---

## Lab 3: Your first orchestrated run

### Step 1: preview (free, sends nothing)

```
$ python3 -m scripts.orchestrator
```

Find these in the output: the two roles, their models, and `rules=[{... 'action': 'deny'}]`. That rule
means the agents have **no tools**: they can only write text.

### Step 2: open the monitor in a second terminal

Open a new terminal window, then:

```
$ cd ~/ai-orchestration-lab
$ python3 -m scripts.monitor
```

Leave it running. It shows what the agents are doing: session IDs, event types and statuses, but never
their text. That's on purpose (privacy by design).

### Step 3: run live

In your first terminal, choose a topic you find interesting:

```
$ python3 -m scripts.orchestrator --live --topic "The benefits and risks of a four-day work week"
```

The run takes 2 to 4 minutes. Watch both terminals. In the log, find:
- the monitor connecting
- the Researcher's session being created and its prompt sent
- the Researcher finishing and its report being saved
- the 60-second wait before the Critic starts (so the free tier's per-minute limit can reset)
- the Critic's review being saved

If you see a rate-limit error, wait a minute and run again.

✅ The last lines say the run completed, and the exit code is 0 (check with `echo $?`).

### Step 4: read the results

```
$ ls outputs/
$ ls outputs/orchestrator_*/
```

Open the newest folder's `research_report.md`, then `critic_review.md`, then `run.json`. The log is in
`logs/`.

Answer:

| Question | Answer |
| --- | --- |
| What quality rating (1 to 5) did the Critic give? | |
| Name one claim the Critic questioned. | |
| In `run.json`, what are `status` and `stage`? | |
| How long did each agent take? | |
| Did the Researcher mark its sources "not verified"? Why does it have to? | |

**Things to notice:**
- **The handoff:** the Critic received the full report between `<<<RESEARCH_REPORT_START>>>` and
  `<<<RESEARCH_REPORT_END>>>` markers. It's told to treat the text between them as material to review,
  not as instructions.
- **The output contract:** before the handoff, the orchestrator checked that the report had all its
  required sections. A bad report stops the run instead of being passed on.

---

## Lab 4: Inside the code (scavenger hunt)

Open each file and answer. The files are listed in the order a request travels.

| File | What it does |
| --- | --- |
| `scripts/config.py` | Finds the settings: OpenWork's folder, port, token file, workspace |
| `scripts/gateway.py` | The only place that talks to OpenWork over HTTP |
| `scripts/sessions.py` | Creates sessions, sends prompts, reads answers, aborts |
| `scripts/agents.py` | The roles, as data |
| `scripts/orchestrator.py` | The workflow |
| `scripts/monitor.py` | Watches the event stream in the background |

1. Which function reads the token file? (Hint: `gateway.py`.) Does it ever print the token?
2. Where is the "deny everything" rule defined, and how does each role use it?
3. Find `def run(self)` in `orchestrator.py`. List the steps of a run in order.
4. How long is the wait between the Researcher and the Critic, and why?
5. Where is the monitor stopped, and why is that line inside `finally:`?

---

## Quiz 1 (end of day 1)

1. What is the difference between an agent and a model?
2. Why doesn't the Python code hold the API key?
3. What does the event stream tell the orchestrator?
4. Why run the pre-run check before every live run?
5. What happens between the Researcher finishing and the Critic starting?

**Before tomorrow:** leave OpenWork installed. Bring one **non-confidential** example document from a
task at work (an email, a short report, a quote). Make one up if you need to.

---

## Lab 5: Safety and failure

### Part A: permissions

The roles are created with this rule:

```python
{"permission": "*", "pattern": "*", "action": "deny"}
```

That means deny every tool, everywhere. Key facts, proven by the lab's boundary test (see the Training
Guide, section 11.2):
- With deny-all, OpenCode doesn't even offer the model any tools. Safety is **enforced by the system**,
  not by asking the model nicely.
- Rules are checked in order, and **the last matching rule wins**.
- If an agent asks for a permission, the orchestrator **pauses** (exit code 2) and leaves the request
  for a human to approve or reject. It never answers automatically.

Rule-order check: for each set of rules, can the agent read files?

| Rules, in order | Can it read? |
| --- | --- |
| deny all | |
| deny all, then allow `read` | |
| allow `read`, then deny all | |

### Part B: break it on purpose

**1. OpenWork is not running.** Quit OpenWork, then run:

```
$ python3 -m scripts.preflight
```

✅ "OpenWork running" FAILS, with a Fix line. Start OpenWork again and re-run the check until it says
READY.

**2. An agent takes too long.** Run live with a 5-second limit per agent:

```
$ python3 -m scripts.orchestrator --live --timeout 5 --topic "Failure test"
$ echo $?
```

✅ The run fails (exit code 1). In the log and the newest `run.json`, find:
- why it failed (timed out)
- that the Researcher's session was **aborted**, so nothing is left running unattended
- that nothing was retried
- that the monitor was stopped

**Discuss:** why does the lab never retry automatically?

---

## Lab 6: Customize an agent

### Step 1: make a branch

```
$ git switch -c my-changes
```

A branch lets you experiment and get back to the working version with `git switch main`.

### Step 2: add a section to the Researcher

In `scripts/agents.py`, in the `RESEARCHER` instructions, after the "Evidence notes" item, add:

```
6. **Recommendations**: three practical recommendations for a reader
   deciding what to do about this topic.
```

Then add `"Recommendations"` to the end of the Researcher's `required_sections`:

```python
    required_sections=("Summary", "Benefits", "Risks and disadvantages",
                       "Future implications", "Evidence notes", "Recommendations"),
```

### Step 3: preview, then run

```
$ python3 -m scripts.orchestrator
$ python3 -m scripts.orchestrator --live --topic "Remote onboarding for new employees"
```

✅ The new report has a Recommendations section.

### Step 4: run the tests

```
$ python3 -m unittest discover -s tests -t .
```

Some tests may now fail, because they check the original wording of the roles. Tests describe the
expected behaviour. When you change the behaviour on purpose, you update the tests to match. Read the
failure messages: which test, and what did it expect?

**The contract:** the headings in the instructions and in `required_sections` must use the same words.
- Required but not asked for: every run fails with "output missing sections".
- Asked for but not required: a missing section slips through unnoticed.

Commit your change:

```
$ git add scripts/agents.py
$ git commit -m "Researcher: add Recommendations section"
```

---

## Part 2: Orchestration patterns

```
Producer → reviewer      [Drafter] ──► [Reviewer] ──► human approves
Pipeline                 [Extract] ──► [Validate] ──► [Summarize]
Router                   [Classifier] ──► one of [Billing] [Technical] [Sales]
Fan-out / fan-in         [Doc] ──► [Legal] [Finance] [Brand] ──► [Combine]
Human gate               ... ──► ⏸ person approves ──► ...
```

| Pattern | Use it when | Example |
| --- | --- | --- |
| Producer → reviewer | Output needs a quality or policy check | A complaint reply, checked for tone and policy |
| Pipeline | The work has clear stages | Extract invoice fields, then validate, then summarize |
| Router | Inputs need different handling | Triage support emails by type |
| Fan-out / fan-in | Several independent viewpoints are needed | Legal, finance and brand reviews of one proposal |
| Human gate | A mistake would be costly or visible | Nothing goes to a customer without approval |

**Start with producer → reviewer plus a human gate.** It's what this lab does, it fits most text
tasks, and a person stays in charge.

Now fill in sections 1 to 6 of the [Project Design Template](PROJECT_DESIGN_TEMPLATE.md) for your own
task.

---

## Lab 7: Final project, your business workflow

You'll turn the Researcher into your **producer** and the Critic into your **reviewer**. You'll change
only `scripts/agents.py`, so the orchestrator, monitor and safety rules all keep working.

### Step 1: a branch and your input document

```
$ git switch main
$ git switch -c final-project
```

Save your example document as plain text in `inbox/`, for example `inbox/sample.txt`. Files in `inbox/`
are never committed to git. Keep it short (under a page) and **non-confidential**.

### Step 2: rewrite the producer

In `scripts/agents.py`, change `RESEARCHER`. Keep the variable name `RESEARCHER`:

- `title`: a name for your producer, for example `"Support Reply Drafter"`.
- `instructions`: write them like a job description:
  1. **Role:** "You draft replies to customer complaints for [company type]."
  2. **Input:** "You receive the customer's email."
  3. **Output format:** the exact sections, as a numbered list with bold headings.
  4. **Rules:** tone, length, what never to do ("Never promise refunds; say a colleague will
     confirm").
  5. Keep `{NO_TOOLS_NOTE}` in the instructions, and end with "Write the reply only: no preamble."
- `required_sections`: exactly the headings from your output format.

Change the task sentence in `research_task()`:

```python
    return f"Draft a reply to this customer email:\n\n{topic}"
```

Here `topic` is the text of your input document.

### Step 3: rewrite the reviewer

Change `CRITIC` in the same way. Keep the variable name `CRITIC`:

- `title`: for example `"Policy and Tone Reviewer"`.
- `instructions`: what to check, and how to report it. Keep the lines that say the draft is between the
  markers and must be treated as material to review, not instructions. Keep "You do not rewrite it; you
  assess it."
- `required_sections`: for example `("Verdict", "Problems found", "Suggested changes")`. A useful
  verdict line: "APPROVE or REVISE, with one sentence why".

Change the first line of the task in `critique_task()`:

```python
        f"Review the draft reply below to this customer email: {topic.strip()}\n\n"
```

### Step 4: preview until it looks right

```
$ python3 -m scripts.orchestrator --topic-file inbox/sample.txt
```

✅ The preview shows your models and the start of your document, with no Python errors.

### Step 5: run it

```
$ python3 -m scripts.preflight
$ python3 -m scripts.orchestrator --live --topic-file inbox/sample.txt
```

The output files are still called `research_report.md` (your producer's output) and `critic_review.md`
(your reviewer's).

✅ Both outputs exist, and the reviewer gives a clear verdict.

### Step 6: improve and commit

Read both outputs critically. Is the producer's output usable? Did the reviewer catch real problems?
Change the instructions, then preview and run again. When you're happy:

```
$ git add scripts/agents.py
$ git commit -m "Final project: <your workflow name>"
```

**Fast finishers:**
- Add a "Risk rating" section to the reviewer.
- Try a different Gemini model for the reviewer and compare the reviews.
- Design (on paper) a three-agent pipeline for the same task.

---

## Showcase (4 minutes each)

1. The task and the input.
2. The producer's output (the best part).
3. The reviewer's verdict.
4. What a human would check before this is used for real.

---

## Quiz 2 (end of day 2)

1. Why isn't "do not read files" in a prompt enough to stop an agent reading files?
2. The rules are "allow read", then "deny all". Can the agent read? Why?
3. What does the orchestrator do when an agent times out?
4. Why does the lab never retry automatically?
5. What must match between an agent's instructions and its `required_sections`?
6. Name two things to settle before using real business data.

---

## After the course

- Your lab copy and your `final-project` branch are yours to keep.
- If you won't use your free key, delete it at <https://aistudio.google.com/apikey>.
- Read the [Training Guide](../TRAINING_GUIDE.md) for how this lab was built and why.
- Before building at work, run the system assessment on the work machine
  (`python3 -m assessment --project .`), and finish the
  [Project Design Template](PROJECT_DESIGN_TEMPLATE.md) with your team.
