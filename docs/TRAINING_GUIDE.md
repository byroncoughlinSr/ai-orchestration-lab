# AI Orchestration Lab

**Practical Training Guide: Building and Understanding a Multi-Agent System**

| | |
|---|---|
| **Project** | AI Orchestration Lab |
| **Training environment** | Ubuntu, Python, VS Code, OpenWork and OpenCode |
| **Current stage** | Researcher → Critic orchestration working; permission boundary verified |
| **Document date** | December 17, 2026 (status sections updated the same day to match the code) |

---

> **Teaching this lab to a class?** See the two-day course in [docs/course/](course/TRAINER_GUIDE.md). This guide is the background reading: how the lab was built and what was learned.

## 1. Purpose of the Project

The purpose of this project is to learn AI orchestration through hands-on experimentation.

The objective is not simply to create an automated workflow. It is to understand how multiple AI agents can work together, communicate, exchange information, perform specialized tasks, and have their work coordinated by a central orchestration system.

The project has three primary goals:

1. **Training:** Learn the architecture, concepts, components, and programming techniques used in AI orchestration.
2. **OpenWork integration:** Determine how OpenWork and its underlying OpenCode service can participate in a multi-agent environment.
3. **Future automation:** Establish a foundation for eventually automating a real-world workflow involving photographs, image processing, and 3D model creation.

The project is being developed incrementally. Each stage should demonstrate and verify a specific capability before moving to the next.

## 2. The Long-Term Project Vision

The original workflow provides a practical example of why orchestration is useful.

The intended process is:

1. Take a photograph of a piece of furniture using a phone.
2. Send the photograph to Gemini for background removal.
3. Transfer the resulting image to the computer.
4. Have Claude locate and save the image.
5. Send the image to a 3D-generation service using Replicate.
6. Receive the resulting 3D model or image.

This process currently involves multiple manual steps and different AI services.

The long-term objective is to coordinate those services through an orchestration system.

The system should eventually be able to:

- Assign tasks to specialized agents.
- Select the appropriate AI model for each task.
- Transfer files and information between agents.
- Review results before passing them to the next stage.
- Detect failures and determine what to do next.
- Monitor progress.
- Request human approval when an action requires authorization.

The furniture workflow is the eventual practical application. The initial training experiments use general research topics so that the orchestration mechanics can be learned independently of image processing.

## 3. Understanding the Architecture

A multi-agent orchestration system has several distinct components.

### 3.1 Orchestrator

The orchestrator is the central coordinator.

It determines:

- Which agent should perform a task.
- What instructions the agent receives.
- When an agent should start.
- When its work is complete.
- What information should be passed to another agent.
- What happens when an agent fails or requests permission.

The orchestrator does not have to perform the actual research or analysis. Its primary responsibility is managing the workflow.

### 3.2 Agents

An agent is a specialized worker with a defined role and instructions.

For the initial experiment, two agents were designed.

**Researcher**

- Receives a research assignment.
- Examines the subject.
- Produces a structured report.
- Identifies benefits, risks, and future implications.
- Distinguishes unverified model knowledge from verified evidence.

**Critic**

- Receives the Researcher's report.
- Evaluates its quality.
- Identifies unsupported claims.
- Identifies missing perspectives.
- Recommends improvements.
- Assigns an overall assessment.

The agents have different responsibilities. They initially used the same AI model; they now use different models (see section 9).

### 3.3 Models

A model is the AI engine that generates responses.

Examples include:

- Gemini
- Claude
- OpenCode-hosted models

An important distinction:

> An agent is a role; a model is the engine that performs the work.

Two agents can use the same model with different instructions. Conversely, two agents can use completely different models.

The initial experiment used the same model for both agents to isolate the mechanics of orchestration. Later experiments now use Gemini for research and Claude for criticism.

### 3.4 Tools and MCP

MCP stands for Model Context Protocol.

MCP provides a standardized way for AI applications to connect to tools and resources.

It is important to understand that MCP is not an orchestrator.

For example:

- The orchestrator decides that a file needs to be processed.
- An agent determines which tool it needs.
- MCP can provide the connection to that tool.
- The tool performs the requested operation.
- The orchestrator manages the result.

MCP is a way to connect capabilities, not the system that decides the overall workflow.

## 4. Our Development Environment

The project was established on Ubuntu Linux.

| Component | Environment |
|---|---|
| Operating system | Ubuntu 26.04.1 LTS |
| Architecture | x86_64 |
| Python | 3.14.4 |
| Git | 2.53.0 |
| Docker | 29.9.2 |
| Docker Compose | 5.6.1 |
| Node.js | 22.18.0 |
| Editor | VS Code |
| Agent environment | OpenWork |
| Underlying agent service | OpenCode |

The project directory is:

`/development/ai-orchestration-lab`

The Python virtual environment is:

`/development/ai-orchestration-lab/.venv`

The project uses Python's built-in capabilities where practical, avoiding unnecessary dependencies during the initial learning stages.

### 4.1 Project directory structure

The main project directories are:

- `inbox/` — incoming files and information.
- `shared/` — information exchanged between agents.
- `outputs/` — completed reports and results.
- `logs/` — operational records.
- `scripts/` — Python implementation.
- `tests/` — automated tests.

The directory structure separates incoming information, shared information, final results, and program code.

This separation becomes increasingly important as more agents and workflows are introduced.

## 5. Understanding OpenWork and OpenCode

One of the first important discoveries was that OpenWork and OpenCode are related but serve different purposes.

**OpenWork**

- Provides the desktop environment.
- Manages workspaces and sessions.
- Provides an interface for interacting with agents.
- Includes a gateway that handles requests to the underlying service.

**OpenCode**

- Provides the underlying agent execution service.
- Manages agent sessions.
- Accepts prompts.
- Executes tool calls.
- Produces events describing agent activity.

The installed OpenWork application already includes its own OpenCode service.

We therefore use the existing installation rather than installing a second OpenCode server.

### 5.1 Gateway discovery

Two local services were identified:

- OpenCode service: `127.0.0.1:37091`
- OpenWork gateway: `127.0.0.1:40943`

> **Update (2026-12-19):** the lab moved from the OpenWork dev build (`~/.config/com.differentai.openwork.dev`, gateway `127.0.0.1:40943`) to the regular build (`~/.config/com.differentai.openwork`, gateway `127.0.0.1:42249`). The lab workspace was re-added and kept its ID, `ws_33e5179fd174`. To keep the project portable, `scripts/config.py` now finds these settings automatically (config folder, gateway port from `openwork-server-state.json`, token file, and the workspace by project path); see the README.

The Python project communicates through the OpenWork gateway.

This is important because the gateway provides authentication and acts as the controlled connection to OpenCode.

The project uses the existing client authentication token, which is read locally by Python. Token values and credentials must never be printed or copied into training notes.

The gateway also provides an auditable route for requests.

> **Security lesson:** A local service being available does not mean it should be accessed without authentication or through an unrestricted interface.

## 6. API Investigation and Important Discoveries

Before building the orchestration logic, we investigated the OpenWork and OpenCode APIs.

This was necessary because an orchestration system must know how to:

- Create sessions.
- Submit prompts.
- Retrieve responses.
- Detect completion.
- Monitor events.
- Handle permissions.

We examined the API documentation and tested read-only endpoints before attempting agent execution.

### 6.1 API versions

Two API approaches were investigated:

- Older OpenCode API routes.
- Newer v2 API routes.

The newer v2 routes appeared attractive because they offered per-session event and waiting mechanisms.

However, testing revealed that v2 prompts were being recorded but were not triggering agent execution in the installed setup.

The older `prompt_async` route successfully initiated agent execution.

> **Lesson:** An API being documented does not guarantee that every feature behaves as expected in a particular installed application version.

We chose the older, tested execution path for the initial orchestration implementation.

The v2 investigation was still valuable because it taught us how the API is structured and how to test differences between versions.

### 6.2 Authentication

We discovered that direct requests to the underlying OpenCode service returned HTTP 401.

Requests through the OpenWork gateway worked using its client authentication token.

Python now reads the token from the local OpenWork configuration file without exposing its contents.

This established a reusable authentication mechanism for the orchestration scripts.

## 7. Building the Python Connection

The first major programming component was:

`scripts/gateway.py`

Its responsibility is to provide a controlled connection between Python and OpenWork.

The gateway module includes functionality to:

- Read the local client token.
- Construct API URLs.
- Send authenticated requests.
- Handle HTTP errors.
- Handle connection failures and timeouts.
- Validate JSON responses.
- Avoid exposing sensitive response content in error messages.

A key design decision was to separate API communication from orchestration logic.

The orchestrator should not have to know how authentication or HTTP requests work. It should call reusable functions provided by the gateway module.

This is an important software engineering principle: separate responsibilities so individual components can be tested independently.

## 8. Building Session Management

The next component was:

`scripts/sessions.py`

A session represents an agent's working conversation.

The session-management module provides functions for:

- Creating an agent session.
- Assigning an agent and model.
- Sending a prompt.
- Retrieving the final response.
- Aborting a session.
- Checking for pending permission requests.
- Responding to permission requests when explicitly authorized.

The implementation uses the tested older API routes for actual agent execution.

### 8.1 Why separate sessions matter

The Researcher and Critic should have separate sessions.

This provides:

- Separate working histories.
- Clear task boundaries.
- Easier monitoring.
- Independent model selection.
- Better troubleshooting.

The orchestrator can collect the Researcher's completed report and pass it to the Critic without combining their conversation histories.

### 8.2 Permission handling

Permission requests are especially important.

An agent might request permission to:

- Read a file.
- Write a file.
- Execute a command.
- Access a directory outside its workspace.

The Python implementation supports identifying pending requests and replying to them.

However, the orchestrator must not automatically approve permissions.

Human approval remains necessary for permission-sensitive actions.

The implementation also blocks the persistent "always" approval choice in its permission-reply helper, allowing only one-time approval or rejection.

## 9. Building the Agent Definitions

The next component was:

`scripts/agents.py`

This module defines the agent roles as data.

Two agent specifications were created:

- `RESEARCHER`
- `CRITIC`

Each specification includes:

- Agent identifier.
- Provider.
- Model identifier.
- Role instructions.
- Permission rules.

Both initially used:

- Agent ID: `openwork`
- Provider: `opencode`
- Model: `iceman-free`

The two agents used the same model but different role instructions.

This let us test whether the orchestration process worked before introducing multiple model providers.

Each role now has its own provider and model (constants at the top of `scripts/agents.py`):

| Role | Provider | Model |
|---|---|---|
| Researcher | `google` | `gemini-2.5-flash` |
| Critic | `anthropic` | `claude-haiku-5-5` |

The Critic's instructions also tell it that the Researcher's sources are unverified model knowledge.

### 9.1 Researcher output

The Researcher was instructed to produce a structured report containing:

1. Summary
2. Benefits
3. Risks and disadvantages
4. Future implications
5. Evidence notes

The instructions also prohibit inventing citations, URLs, or statistics.

### 9.2 Critic output

The Critic receives the Researcher's report and evaluates:

1. Overall assessment.
2. Unsupported or questionable claims.
3. Missing perspectives.
4. Recommended improvements.

The Researcher's report is passed inside explicit start and end markers.

This helps distinguish the report being reviewed from the Critic's own instructions.

> **Lesson:** Agent communication should have a defined format. Passing unstructured text between agents makes it harder to validate and troubleshoot the workflow.

## 10. Building the Event Monitor

One of the most important parts of the project was learning how to observe agent activity.

The module is:

`scripts/monitor.py`

An orchestrator needs more than a final answer. It needs to know what is happening while an agent is working.

The monitor uses OpenCode's event stream.

### 10.1 What events tell us

The monitor can observe events such as:

- Session created.
- Session status changed.
- Session became idle.
- Session encountered an error.
- Tool call started.
- Permission requested.
- Permission answered.
- Question requested.
- Question answered.
- Subagent session created.

This allows the orchestration system to follow the progress of its agents.

### 10.2 Why background monitoring is necessary

The monitor originally operated as a blocking listener.

That would be a problem because the orchestrator also needs to create sessions, submit prompts, and retrieve results.

We therefore added background monitoring.

The `BackgroundMonitor` class supports:

- Starting a monitoring thread.
- Waiting for the connection.
- Stopping the monitor.
- Using it as a context manager.
- Handling callback errors without terminating the monitor.

The orchestrator can now monitor agent activity while performing other tasks.

### 10.3 Monitoring privacy

The monitor deliberately avoids storing sensitive information.

It records operational information such as:

- Session identifiers.
- Event types.
- Tool names.
- Permission status.
- Error names.

It does not record:

- Prompt text.
- Tool inputs.
- Tool outputs.
- File contents.
- Permission patterns.
- Question text.
- Full error messages.

This is an important lesson in designing an observability system: collect enough information to understand system behavior without unnecessarily collecting private data.

### 10.4 Event-stream discovery

We tested both older and newer event-stream routes.

The older `/event` endpoint proved more reliable in our installed environment.

The newer `/api/event` endpoint disconnected during agent activity and missed events.

We therefore selected `/event` as the primary monitoring source.

We also discovered that the monitor must resynchronize its state after reconnecting. Otherwise, it could miss permission requests or other state changes that occurred while disconnected.

## 11. Testing and Verification

Testing has been a major part of the project.

We have not simply written code and assumed that it works.

We tested individual functions, API behavior, event handling, and monitor startup and shutdown.

The project uses automated offline tests as well as carefully authorized live tests.

At an earlier checkpoint, the test suite contained 177 passing tests.

As of December 17, 2026, the suite contains **283 passing tests** (`python -m unittest discover -s tests -t .`), including the tests for the system assessment.

### 11.1 What we verified

The following capabilities have been demonstrated:

- Python can communicate with the OpenWork gateway.
- The gateway can authenticate using the locally stored client token.
- Read-only API inspection works.
- Agent sessions can be created using the tested older API.
- The older prompt route can initiate agent execution.
- Agent responses can be retrieved.
- The event stream can report agent activity.
- Permission requests can be detected.
- Permission responses can be observed.
- Subagent activity can be tracked.
- The monitor can run in the background.
- The monitor can stop cleanly.
- Automated tests cover the principal modules.
- A complete Researcher → Critic run works end to end, including with two different providers (see section 13).
- A failed run stops safely: the running session is aborted, nothing is retried automatically, and the monitor is stopped.
- Session-level deny-all rules block every tool, and the last matching permission rule wins (see section 11.2).

### 11.2 Permission boundary

The most important unresolved issue is the interaction between session-level deny-all permission rules and the OpenWork agent's own permission rules.

Both agent specifications were configured with deny-all permissions.

However, we have not yet established that the installed OpenWork version enforces those rules in the intended order.

A documentation review indicates that permission-rule ordering matters and that the last matching rule wins. It does not settle how this installation combines session-level rules with agent-level rules.

A narrowly scoped live test was proposed:

1. Create a fresh Researcher session with the deny-all configuration.
2. Ask it to attempt one harmless read-only operation on an existing project file.
3. Confirm the operation is denied.
4. Confirm no permission request appears.
5. Confirm no file content is returned.

This test was run live on November 30, 2026, five times, against several models (`iceman-free`, `big-pickle`, Gemini and a Groq-hosted model). In every run:

- no tool was executed, and
- no permission request appeared.

However, none of the runs finished cleanly. They ended in a provider error, a timeout while the provider was retrying, a usage limit, or a rejected request. With deny-all rules OpenCode sends the provider no tools at all, so a model that still tries to call a tool can fail the turn with a provider error instead of producing a permission request.

The results were therefore encouraging but not conclusive.

#### Verified on December 17, 2026

The test was redesigned and repeated with `scripts/boundary_test.py`, using Claude Haiku (`anthropic/claude-haiku-5-5`) in the lab workspace.

The design addresses the weaknesses of the earlier attempts:

- **A canary file.** A file in `inbox/` holds a random code that the model cannot know unless it actually reads the file. The code is never written to the logs, and the file is deleted afterwards.
- **A control test.** One session is allowed to read, to prove that the test can detect a real read. Without a control, "nothing happened" could also mean "the test could not see what happened".
- **A rule-order test.** The same two rules in the opposite order show which rule wins.
- **No human-approval shortcuts.** The test never answers a permission request; if one appears, it is recorded and the session is aborted.

| Test | Session rules | What happened | Result |
|---|---|---|---|
| A: deny-all | deny everything | No tool call, no permission request. The agent replied that it had no tools; the code was not returned. | **PASS** |
| B: control | deny everything, then allow `read` | The agent called `read`, the call completed, and it returned the exact code. | **PASS** |
| C: rule order | allow `read`, then deny everything | No tool call, no permission request; the code was not returned. | **PASS** |

Conclusions:

- **Deny-all is enforced by the system, not by the prompt.** With deny-all rules, OpenCode does not offer the model any tools at all. This also explains the provider errors on November 30: a model that tries to call a tool that was never offered can fail the turn.
- **The last matching rule wins.** Tests B and C contain the same two rules in opposite order and produce opposite results.
- **Session rules take precedence over the agent's own rules,** in both directions: they can grant `read` (B) and remove everything (A, C).

Limits: each case ran once, on one model. The Researcher's model (Gemini) was not part of this test, and only file reading was exercised directly; with deny-all no tools are offered at all, so the other tools are expected to be covered as well.

## 12. Current Software Architecture

The project has begun separating the major responsibilities into modules.

| Module | Responsibility |
|---|---|
| `config.py` | Central project and connection settings |
| `gateway.py` | Authenticated communication with OpenWork |
| `sessions.py` | Session creation, prompts, results and permissions |
| `agents.py` | Agent definitions and role instructions |
| `monitor.py` | Event monitoring and background listener |
| `event_handler.py` | Event processing support |
| `orchestrator.py` | Central workflow coordinator (Researcher → Critic) |
| `usage.py` | Reports each session's token usage to a local usage monitor |
| `boundary_test.py` | Live permission-boundary test (deny-all, control and rule order) |
| `assessment/` | Read-only system assessment to run before a new orchestration project |

The intended relationship is:

```
Orchestrator → Sessions → Gateway → OpenWork/OpenCode
```

The monitor observes OpenCode events and reports operational changes to the orchestrator.

The agent definitions provide the roles and instructions used when creating sessions.

This separation is intentional. Each module should have one primary responsibility.

## 13. The First Orchestration Experiment

The first full experiment used the topic:

> Advantages, disadvantages, and future implications of AI in education.

The topic is deliberately general. The objective is to learn orchestration rather than solve the furniture-processing problem.

The intended workflow is:

1. Start the background monitor.
2. Create the Researcher session.
3. Send the research assignment.
4. Wait for the Researcher to finish.
5. Retrieve its final report.
6. Create the Critic session.
7. Pass the Researcher's report to the Critic.
8. Wait for the Critic to finish.
9. Retrieve the Critic's review.
10. Stop the monitor.
11. Save the results.

The orchestrator should track each stage and handle errors.

It should not assume that submitting a prompt means the agent has finished.

It should also avoid treating duplicate events as separate task completions.

The final output should contain both the Researcher's report and the Critic's assessment.

### 13.1 Results

The experiment was run three times on November 30, 2026:

| Run | Models | Result |
|---|---|---|
| 1 | Groq-hosted model | **Failed at the Critic stage.** The provider kept retrying, so the orchestrator aborted the Critic session, did not retry automatically, stopped the monitor and saved what it had. |
| 2 | Gemini | **Completed.** Report and review saved. |
| 3 | Gemini (Researcher), Claude (Critic) | **Completed.** Report and review saved. |

Each run saved `research_report.md`, `critic_review.md` (when reached) and `run.json` to `outputs/orchestrator_<timestamp>/`, with a log in `logs/`.

The failed run was as useful as the successful ones: it showed the failure handling from Lesson 6 working in practice.

## 14. Lessons Learned So Far

Several important lessons have emerged.

### Lesson 1: Understand the environment before building

We started by investigating the installed environment rather than assuming how OpenWork worked.

This helped us identify the existing server, gateway, authentication method, API routes, agents, and models.

### Lesson 2: Test API behavior instead of relying only on documentation

The v2 prompt route did not behave as expected in the installed environment.

Testing exposed the difference before it became a larger architectural problem.

### Lesson 3: Separate agents from models

An agent is a defined role. A model is the AI engine.

This distinction allows the system to change models without redesigning its entire workflow.

### Lesson 4: Separate responsibilities in the code

Gateway, session management, agent definitions, monitoring, and orchestration should be separate components.

This makes the system easier to test, understand, and extend.

### Lesson 5: Monitoring is part of orchestration

A system that only submits prompts and retrieves final responses has limited visibility.

An orchestrator needs to know when agents start, finish, encounter errors, or request permissions.

### Lesson 6: Design for failures

Connections can disconnect. Events can be missed. Agents can fail. Responses can be incomplete.

A reliable orchestration system must be able to detect and recover from these conditions.

### Lesson 7: Security must be tested

A prompt telling an agent not to use tools is not a security boundary.

Permission rules must be enforced by the underlying system and tested in the actual environment.

### Lesson 8: Keep humans in control

The initial system should observe permission requests and allow a human to decide.

Automatic approval should not be introduced simply to make the demonstration run faster.

## 15. Remaining Development Stages

The project should proceed in the following order.

### Stage 1 — Environment and API understanding

**Status: Completed**

- Inspect the operating environment.
- Understand OpenWork and OpenCode.
- Identify the gateway and authentication.
- Investigate available APIs.
- Test read-only connectivity.

### Stage 2 — Session management and monitoring

**Status: Implemented and tested**

- Create agent sessions.
- Submit prompts.
- Retrieve responses.
- Monitor events.
- Detect permission requests.
- Support background monitoring.
- Test clean shutdown.

### Stage 3 — Permission and security validation

**Status: Completed** (December 17, 2026; see section 11.2)

- Validate session-level deny-all behavior.
- Establish permission-rule precedence.
- Confirm that prohibited operations are blocked.
- Confirm that permission requests are not silently approved.

### Stage 4 — Agent communication

**Status: Completed** (see section 13.1)

- Run Researcher.
- Retrieve its report.
- Pass the report to Critic.
- Retrieve the review.
- Verify the handoff.

### Stage 5 — Orchestrator implementation

**Status: Implemented and tested** (`scripts/orchestrator.py`)

- Build the central workflow coordinator.
- Manage the agent lifecycle.
- Track completion.
- Handle failures.
- Stop monitoring cleanly.
- Save the results.

Supporting tools added alongside the orchestrator:

- **Usage reporting** (`scripts/usage.py`): records each session's token usage.
- **System assessment** (`python -m assessment`): a read-only check of the OS, project, OpenWork, providers, agents, communication, monitoring and security before starting a new orchestration project.

### Stage 6 — Multiple model providers

**Status: Completed** (run 3 in section 13.1)

Introduce different providers:

- Gemini as Researcher.
- Claude as Critic.

This will demonstrate coordination across different AI model providers.

### Stage 7 — More advanced orchestration

**Status: Future work**

Explore:

- Parallel agents.
- Agent delegation.
- Subagents.
- Retry and recovery strategies.
- Model selection.
- Human approval checkpoints.
- More sophisticated task dependencies.

### Stage 8 — Real-world workflow automation

**Status: Long-term objective**

Apply what we learned to the furniture photograph and 3D-generation workflow.

## 16. Glossary

| Term | Meaning |
|---|---|
| AI model | The AI engine generating responses |
| Agent | A specialized worker with instructions and a role |
| Orchestrator | The coordinator managing agents and tasks |
| Session | An agent's working conversation |
| Prompt | Instructions or information sent to an agent |
| Gateway | The controlled connection to the agent service |
| API | A programming interface used by applications |
| Event stream | A continuous feed of system activity |
| MCP | Model Context Protocol, a standard for connecting tools and resources |
| Subagent | An agent working under or on behalf of another agent |
| Permission | Authorization for an agent to perform an operation |
| Handoff | Passing work or information from one agent to another |
| Recovery | Actions taken when a task or component fails |

## 17. Training Exercises

These exercises are intended to reinforce the concepts rather than simply produce more code.

**Exercise 1 — Architecture**
Explain the difference between OpenWork, OpenCode, an agent, a model, and an orchestrator.

**Exercise 2 — Sessions**
Explain why the Researcher and Critic have separate sessions.

**Exercise 3 — Communication**
Identify what information the Researcher must provide so the Critic can perform its job.

**Exercise 4 — Monitoring**
Explain why the orchestrator needs event monitoring instead of relying only on the final response.

**Exercise 5 — Security**
Explain why an agent instruction saying "do not read files" is not equivalent to an enforced permission rule.

**Exercise 6 — Failure handling**
Consider what should happen if the Researcher finishes but the Critic's session fails to start.

**Exercise 7 — Model selection**
Explain why we initially used the same model for both agents and why we plan to use different models later.

## 18. Definition of Success

The initial training project will be considered successful when:

1. The orchestrator can start and monitor multiple agents.
2. The Researcher can complete a task.
3. Its output can be transferred to the Critic.
4. The Critic can evaluate the Researcher's work.
5. The orchestrator can determine when both agents have finished.
6. Errors and permission requests can be detected.
7. The workflow can be stopped safely.
8. The final outputs can be saved and reviewed.

The larger project will be successful when the same principles can be applied to real-world workflows involving multiple AI services, files, tools, and models.

---

## Final Perspective

This project is about understanding the system behind AI automation.

The individual AI models are only part of the solution. The real engineering challenge is coordinating them.

The orchestrator must know what work needs to be done, which agent should do it, how information moves between agents, how completion is determined, and what happens when something goes wrong.

The work completed so far has established the communication and monitoring foundation, and a complete Researcher-to-Critic handoff has now been demonstrated, including across two different model providers. That was the first practical proof that the individual components can operate together as a coordinated multi-agent system.

The permission boundary has also been verified (Stage 3): deny-all rules are enforced by the system, and the last matching rule wins.

The next major milestone is more advanced orchestration (Stage 7).
