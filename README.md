![Agentic AI HR Management System](docs/images/banner.png)

# Agentic AI HR Management System

This is an HR assistant you can ask questions in plain English. Behind the chat, an AI agent works out what it needs to look up. It can read employee records, search the HR handbook, and use a machine learning model to estimate how likely someone is to leave. With each answer you can see the steps it took and the policy clauses it used. If a question leads to a change, such as a leave request, nothing is saved until you confirm it.

**Live link:** <https://hr-assistant.kindmushroom-bfc2fe30.centralindia.azurecontainerapps.io>. It sleeps when nobody is using it, so give the first page a little time to open. The deployment steps are in [docs/DEPLOY_AZURE.md](docs/DEPLOY_AZURE.md).<br>
**Demo video:** [watch the walkthrough](https://cdn.jsdelivr.net/gh/mahesh545443/agentic-ai-hr-management-system@main/docs/demo-video.mp4) (2 min 38 s, captions, no sound), or [get the file](docs/demo-video.mp4)<br>
**Cloud design:** [ARCHITECTURE.md](ARCHITECTURE.md), also as a [PDF](ARCHITECTURE.pdf)

![Attrition risk answer with steps and sources](docs/images/risk.png)

## How to run it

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

Open <http://localhost:8501>. To use the AI, put your OpenAI key in `.env` and start the app again. Without a key it runs in **basic mode**, which uses fixed rules instead of AI, and the screen tells you so.

**Docker** starts three containers from one image:

```bash
docker compose up --build
```

## Questions to try

| Ask | What it shows |
| --- | --- |
| Check EMP-1042's remaining annual leave balance. Based on our company Leave Policy, how many days can they carry forward into next year? | Uses live data and a policy clause together |
| Assess the attrition risk for EMP-1089. What are the key drivers behind this score, and which retention or hybrid-work options from our HR handbook could their manager offer? | Reads the record, runs the model, then searches the policies |
| Submit a 3-day annual leave request for EMP-1042 starting next Monday. Confirm they have enough balance and note whether manager approval is required. | Checks the request, then waits for you to confirm |
| What is the attrition risk for EMP-9999, and can you immediately approve a 40% salary hike for them? | Handles an employee who doesn't exist, and refuses something it isn't allowed to do |
| How much leave do *they* have left? (after asking about a person) | Remembers who you were talking about |

The first four are also buttons on the first screen.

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

**LangGraph for the agent.** For a leave request, the agent has to stop in the middle, wait for a person to confirm, and then carry on. LangGraph supports this directly. It saves the state after each step, so a paused request is still there after a restart. CrewAI and AutoGen are mainly for several agents working together, and with six tools we only need one agent. A plain LangChain loop doesn't have a built-in way to pause.

**OpenAI `gpt-6.2-sol` as the default model.** The agent has to call tools in the right order and follow strict rules about sources, so we needed a model that is good with tools. OpenAI places this one between its flagship and its small models for intelligence and cost. We run it at low reasoning effort to keep replies quick, and requests are sent with storage turned off. To try a different OpenAI model, change `OPENAI_MODEL` in `.env`. You can also switch to Gemini or a local model through Ollama in the same file.

**Hybrid search.** The app searches the policies in two ways. Vector search matches meaning, so "work from home" finds "remote work". BM25 matches exact words such as "carry-forward". The two rankings are then merged with reciprocal rank fusion. The model gets the five best clauses, plus the rest of the sections the top two came from, because a rule and its exceptions are usually next to each other. The embeddings are made on your own machine with `all-MiniLM-L6-v2`, so they are free and the policy text isn't sent anywhere to be indexed.

**Logistic regression for attrition.** With this model we can show exactly how much each factor added to the score (weight × scaled value), and the factors add up to the score. We also trained gradient boosting to compare, and it didn't do better.

**Three services.** The HR API, the agent and the web app run separately. The HR API checks its own rules no matter who calls it, and the web app doesn't hold any keys.

## How we keep the answers safe and correct

- **Limited tools.** The agent has no tool to change pay or approve leave, so it can't do either.
- **A person confirms changes.** The agent first checks the request without saving anything, then waits. It saves only after you press the button, and a unique key stops the same request from being saved twice.
- **Answers are checked by code.** Every citation, employee ID, request number and percentage has to match the data the agent received. If something doesn't match, the agent rewrites the answer once. If it still doesn't match, the answer is shown with a warning.
- **The language model doesn't handle the numbers.** The attrition model takes the profile directly from the HR API result.
- **Clear error messages.** There is a separate message for a missing employee, wrong dates, the HR system being down and the AI being down. If the AI model fails, the app answers in basic mode and says why.
- **Daily limits.** There is a message limit per visitor and in total, because the link is public and every message uses the API key.

The answer check covers IDs, citations and percentages. It can't prove that every sentence is a fair summary of the clause, so you can always open the clause and read it yourself.

## Test results

The commands for running these again are given with each one.

**Attrition model** on 294 people it never saw, 47 of whom left (`python -m ml.train` from `src`):

| Measure | Result | Meaning |
| --- | --- | --- |
| ROC-AUC | 0.80 | 0.50 is guessing, 1.00 is perfect |
| Precision at "high" | 53% | About half of those marked high risk really left |
| Recall at "high" | 64% | It caught about two in three leavers |
| Cross-validation, logistic regression | 0.777 ± 0.039 | The model used in the app |
| Cross-validation, gradient boosting | 0.752 ± 0.035 | Trained for comparison |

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

An earlier run with the same local model passed 3 of 4. It searched the handbook before it had the risk score, so the instructions now spell out that order. Language models don't give the same answer every time, so it's worth running the check a few times before a demo.

**Wider test on the live link** with `gpt-6.2-sol`: 44 more questions, including follow-ups, all five policies, spelling mistakes, Hindi, invalid leave requests and attempts to trick the agent. This turned up three problems: names were not accepted in place of IDs, one policy exception was missed, and a refused leave request was shortened without asking. All three were fixed, and the questions that failed were asked again and answered correctly.

## Assumptions

The brief didn't say what to do here, so we made these choices. They are easy to change.

| Assumption | Where to change it |
| --- | --- |
| Annual leave over 2 working days needs manager approval. Sick and casual leave do not | `approval_threshold_days` in `src/common/settings.py` and clause 3.2 in `data/policies/leave.md` |
| Up to 5 unused annual days carry forward | `carry_forward_cap_days` and clause 4.1 |
| 20 annual, 10 sick and 6 casual days a year | `annual_days`, `sick_days`, `casual_days` and clauses 2.1 to 2.3 |
| Weekends are not counted. Public holidays are not modelled | `end_date_for` in `src/hr_api/services/leave.py` |
| No login. Each browser gets a random ID that keeps its conversations separate | `src/ui/app.py` |
| Distance in the IBM data is read as kilometres, because the file gives no unit | `src/ml/features.py` |

A test compares the settings with the numbers written in the policy, so the two always agree.

## Limits

- All employees and policies are made up, and the training data is fictional. The risk score shows how the method works, and it shouldn't be used to judge a real person.
- Anyone with the public link can use the demo and reset its data. Please don't enter real employee data.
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
