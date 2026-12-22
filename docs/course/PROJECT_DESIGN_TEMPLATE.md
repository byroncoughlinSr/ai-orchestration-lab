# Orchestration Project Design

Use this template to plan an AI orchestration project at your business. Fill in sections 1 to 6 in
class, then finish 7 to 10 with your team before building anything for real use. Short answers are
fine. Each answer should be specific enough that a colleague could build from it.

| | |
| --- | --- |
| **Project name** | |
| **Author** | |
| **Team or department** | |
| **Date** | |

---

## 1. The task

| Question | Answer |
| --- | --- |
| What task does this automate or assist? | |
| Who does it today, and how often? | |
| How long does it take each time? | |
| What does a good result look like? | |
| What does a bad result cost (money, reputation, customer trust)? | |

## 2. Inputs and outputs

| Question | Answer |
| --- | --- |
| What goes in? (type, typical length, where it comes from) | |
| Does it contain personal, customer, financial or confidential data? | |
| What comes out? (type, format, who receives it) | |
| Where are the outputs stored, and for how long? | |

## 3. Pattern

Choose one, and say why: producer → reviewer, pipeline, router, fan-out / fan-in. Add a human gate
wherever a mistake would be costly.

| Question | Answer |
| --- | --- |
| Pattern | |
| Why this pattern | |

Sketch the flow (boxes and arrows):

```



```

## 4. Agents

One row for each agent. Remember: an agent is a role; a model is the engine.

| Agent (role) | Receives | Produces (exact sections) | Must never | Model |
| --- | --- | --- | --- | --- |
| | | | | |
| | | | | |
| | | | | |

## 5. Handoffs and output contracts

| From → to | What is passed | How it's marked (for example between markers) | Checked before passing (required sections, length, format) |
| --- | --- | --- | --- |
| | | | |
| | | | |

## 6. Tools and permissions

Start text-only (deny all). Add a tool only when it's clearly needed, with the narrowest rule that
works.

| Agent | Tools needed (none / read / write / web / commands / MCP) | Allow rule, as narrow as possible | How you'll test the boundary (with a control) |
| --- | --- | --- | --- |
| | | | |
| | | | |

## 7. Human control

| Question | Answer |
| --- | --- |
| Which outputs must a person approve before they are used or sent? | |
| Who approves, and how quickly is an answer needed? | |
| Who answers permission requests (approve once or reject; never "always")? | |
| How does someone stop the workflow? | |

## 8. Failure handling

| What can fail | How it's detected | What happens (stop, abort, alert, retry by a human) |
| --- | --- | --- |
| Model or provider error, rate limit | | |
| Agent takes too long | | |
| Output is missing required sections | | |
| Output is wrong but well-formed | | |
| Gateway or network down | | |

## 9. Data, keys and cost

| Question | Answer |
| --- | --- |
| Which provider and plan? (Paid or enterprise for confidential data.) | |
| What may the provider retain or use? (Check the terms.) | |
| Where are API keys stored, and who can access them? (Never in code or files.) | |
| Estimated tokens per run × runs per day × price = cost per month | |
| Where are logs kept? (No sensitive text in logs.) | |
| Who must approve this? (IT, security, legal, data protection) | |

## 10. Pilot and success measures

| Question | Answer |
| --- | --- |
| Pilot scope (one team, one task, for how long) | |
| How you'll measure success (time saved, error rate, user satisfaction) | |
| Baseline today | |
| What result means "expand", and what means "stop"? | |
| First three build steps | 1. Run the system assessment on the target machine. 2. 3. |

---

## Checklist before going live

- [ ] Real data runs only on a provider plan whose data terms are approved.
- [ ] No API key or token in code, files, logs or screenshots.
- [ ] Every agent starts with deny-all permissions, and each allowed tool is tested with a control.
- [ ] A human approves outputs before they leave the team or reach a customer.
- [ ] Each agent's output is checked against its required sections before the handoff.
- [ ] Failures stop safely: nothing is left running, nothing is retried automatically, and the reason
      is recorded.
- [ ] Runs are logged without sensitive text, and usage and cost are tracked.
- [ ] The pre-run check and the system assessment pass on the production machine.
