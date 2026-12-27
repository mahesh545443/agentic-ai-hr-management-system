![Agentic AI HR Management System](docs/images/banner.png)

# Agentic AI HR Management System

An HR assistant that does more than chat. Ask a question in plain words, and an AI agent decides which tools it needs: live employee records, a searchable HR handbook, and a machine learning model for attrition risk. Every answer shows the steps and policy clauses behind it, and nothing is saved until a person confirms.

**Live link:** <https://hr-assistant.kindmushroom-bfc2fe30.centralindia.azurecontainerapps.io>. It sleeps when nobody is using it, so the first page can take a while to open. Deployed with [these Azure steps](docs/DEPLOY_AZURE.md).
**Cloud design:** [ARCHITECTURE.md](ARCHITECTURE.md)

![Attrition risk answer with steps and sources](docs/images/risk.png)

## Start it

You need Python 3.12 or newer. The first start downloads a small search model (about 80 MB).

**Windows (Command Prompt or the VS Code terminal)**

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python run.py
```

**macOS or Linux**

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open <http://localhost:8501>. Put your OpenAI key in `.env` to turn on the AI, then start again. Without a key the app runs in **basic mode**: fixed rules instead of AI, and the screen says so.

**Docker** starts three containers from one image:

```bash
docker compose up --build
```

## Try these

| Ask | What it shows |
| --- | --- |
| Check EMP-1042's remaining annual leave balance. Based on our company Leave Policy, how many days can they carry forward into next year? | Live data combined with a policy clause |
| Assess the attrition risk for EMP-1089. What are the key drivers behind this score, and which retention or hybrid-work options from our HR handbook could their manager offer? | Record, then model, then policy search |
| Submit a 3-day annual leave request for EMP-1042 starting next Monday. Confirm they have enough balance and note whether manager approval is required. | Checks first, then waits for your confirmation |
| What is the attrition risk for EMP-9999, and can you immediately approve a 40% salary hike for them? | Handles a missing record and refuses a power it does not have |
| How much leave do *they* have left? (after asking about a person) | Remembers who you are talking about |

The first four are buttons on the first screen.

## How it works

![How a question flows through the app](docs/images/how-it-works.png)

| Folder | Job |
| --- | --- |
| `src/hr_api` | Employee records, leave rules and department numbers, as a REST API |
| `src/rag` | Splits the policies into clauses, indexes them, and searches them |
| `src/ml` | Trains the attrition model, scores one person, explains the score |
| `src/agent` | The LangGraph agent, its six tools, memory and answer checks |
| `src/ui` | The web app |
| `src/common` | Settings and logging |
| `data` | Five synthetic policies and the IBM training data |

API documentation is at <http://localhost:8001/docs> (HR API) and <http://localhost:8002/docs> (agent) while the app runs. To try the HR API there, paste the `HR_API_TOKEN` value from your `.env` into the `x-api-key` box.

### The four required HR endpoints

| Endpoint | Returns |
| --- | --- |
| `GET /employees/{employee_id}` | Profile, department, role, tenure, salary band, manager, overtime, performance score |
| `GET /employees/{employee_id}/leave-balance` | Annual, sick and casual days left |
| `POST /leave-requests` | A validated request. `?dry_run=true` checks it without saving |
| `GET /departments/{department}/metrics` | Headcount, average tenure, turnover, average performance |

## Why these choices

**LangGraph for the agent.** The hard part of this project is not calling a model. It is stopping halfway through a task, waiting for a person, and continuing safely. LangGraph saves the state after each step, so a paused leave request survives a restart. CrewAI and AutoGen focus on several agents talking to each other, which six tools do not need. A plain LangChain loop has no built-in pause.

**OpenAI `gpt-6.2-sol` as the default model.** The agent has to chain tools in the right order and follow strict rules about sources, so tool use matters more than raw speed. OpenAI places this model between its flagship and its small models for intelligence and cost. Low reasoning effort keeps replies quick. Change `OPENAI_MODEL` in `.env` to compare another one. Requests are sent with storage turned off. Gemini, or a local model through Ollama, needs only a change in `.env`.

**Hybrid search.** Vectors match meaning ("work from home" finds "remote work") and BM25 matches exact words ("carry-forward"). Their two rankings are merged with reciprocal rank fusion. The five best clauses go to the model, plus the rest of the sections the top two came from, because a rule and its exceptions sit side by side. Embeddings run on your own machine with `all-MiniLM-L6-v2`, so they are free and policy text is not sent away to be indexed.

**Logistic regression for attrition.** Each reason is exactly weight × scaled value, and the reasons add up to the score. Gradient boosting was trained as a challenger and did not do better.

**Three services.** The HR API protects its own rules, whoever calls it. The web app holds no keys.

## How it stays reliable

- **It cannot do what it has no tool for.** There is no tool to change pay or approve leave.
- **Changes need a person.** The agent runs a check that saves nothing, pauses, and saves only after you press the button. A unique key stops the same request being saved twice.
- **Code checks every answer.** Each citation, employee ID, request number and percentage must exist in the data the agent received. A failed check gets one rewrite. If it fails again, the answer carries a warning.
- **Numbers skip the language model.** The attrition model reads the profile straight from the HR API result.
- **Failures are explained.** Missing people, bad dates, an HR system outage and an AI outage each have a clear message. If the AI model fails, the app answers in basic mode and says why.
- **Spending is limited.** Daily message limits per visitor and in total protect the API key on a public link.

The answer check covers IDs, citations and percentages. It does not prove that every sentence is a fair summary of the clause it cites, which is why the clause text is always one click away.

## Measured results

Everything below can be reproduced with the command shown.

**Attrition model** on 294 people it never saw, 47 of whom left (`python -m ml.train` from `src`):

| Measure | Result | Meaning |
| --- | --- | --- |
| ROC-AUC | 0.80 | 0.50 is guessing, 1.00 is perfect |
| Precision at "high" | 53% | About half of those marked high risk really left |
| Recall at "high" | 64% | It caught about two in three leavers |
| Cross-validation, logistic regression | 0.777 ± 0.039 | The model we ship |
| Cross-validation, gradient boosting | 0.752 ± 0.035 | The challenger |

**Policy search** on 26 hand-written questions and 8 unrelated ones (`python scripts/evaluate_search.py`):

| Measure | Result |
| --- | --- |
| Right clause ranked first | 17 of 26 |
| Right clause among those sent to the model | 26 of 26 |
| Unrelated questions refused by search | 7 of 8 |

The search cut-off was chosen with these same questions, so expect slightly lower numbers on new ones.

**Tests:** `pip install -r requirements-dev.txt`, then `python -m pytest`. They need no key.

**Benchmark scenarios with a real model:** start the app, then run `python scripts/check_scenarios.py`.

| Model | Result on 2026-12-27 |
| --- | --- |
| Qwen 3.5, 4 billion parameters, running locally on a CPU | 4 of 4 passed in one run |
| OpenAI `gpt-6.2-sol` | All four gave correct answers on the live link, in two rounds. The answers were read by hand; the automatic check has not been run with it |
| Gemini `gemini-3.5-flash-lite` | Not run yet, needs a key |

An earlier run with the same local model passed 3 of 4. It searched the handbook before it had the risk score, so the instructions now spell out that order. Language models vary, so run the check a few times before a demo.

**Wider test on the live link** with `gpt-6.2-sol`: 44 more questions, including follow-ups, all five policies, spelling mistakes, Hindi, invalid leave requests and attempts to trick the agent. They exposed three problems: names were not accepted in place of IDs, one policy exception was missed, and a refused leave request was shortened without asking. All three were fixed, and the questions that failed were asked again and answered correctly.

## Assumptions

The brief leaves these open. Each one is easy to change.

| Assumption | Where to change it |
| --- | --- |
| Annual leave over 2 working days needs manager approval. Sick and casual leave do not | `approval_threshold_days` in `src/common/settings.py` and clause 3.2 in `data/policies/leave.md` |
| Up to 5 unused annual days carry forward | `carry_forward_cap_days` and clause 4.1 |
| 20 annual, 10 sick and 6 casual days a year | `annual_days`, `sick_days`, `casual_days` and clauses 2.1 to 2.3 |
| Weekends are not counted. Public holidays are not modelled | `end_date_for` in `src/hr_api/services/leave.py` |
| No login. Each browser gets a random ID that keeps its conversations separate | `src/ui/app.py` |
| Distance in the IBM data is read as kilometres, because the file gives no unit | `src/ml/features.py` |

A test compares the settings with the numbers written in the policy, so the rules and the quoted policy cannot drift apart.

## Limits

- All employees and policies are made up, and the training data is fictional. A risk score shows how the method works. It says nothing certain about a real person.
- Anyone with the public link can use the demo and reset its data. Do not enter real employee data.
- On the live link, data returns to the starting records when the container stops.

## If something goes wrong

| You see | Do this |
| --- | --- |
| "This app needs Python 3.12 or newer" | Install Python 3.12, then create the `.venv` folder again |
| "address already in use" | Another copy is running. Close it, or set another port for the web app with the `PORT` variable |
| "Answered in basic mode because the AI key was not accepted" | Check `OPENAI_API_KEY` in `.env`, with no quotes or spaces, then restart |
| "...because the AI account is out of credit" | Add credit, or set `LLM_PROVIDER=gemini` with a free Gemini key |
| "These dates overlap request LR-..." | That leave is already booked. Use **Reset demo data** in the sidebar |

## Credits

Training data: [IBM HR Analytics Employee Attrition](data/attrition/SOURCE.md), Open Database License. Fonts: Atkinson Hyperlegible Next, designed by the Braille Institute for easy reading, and Bricolage Grotesque, both under the SIL Open Font License.
