# Multi-Agent Workflow System

Give a goal to a small team of AI agents. They plan the work, use tools, remember earlier runs,
check each other, and stop to ask you when they are not sure.

```mermaid
flowchart LR
    goal([Goal]) --> recall[Recall similar runs]
    recall --> plan[Planner]
    plan --> work[Researcher, analyst or writer]
    work --> review[Supervisor]
    review -- revise --> work
    review -- next step --> work
    review -- all steps accepted --> save[Save to memory]
    save --> answer([Answer])
    plan -. unclear goal .-> human{{You}}
    work -. low confidence .-> human
    review -. needs a decision .-> human
    human -. answer, approve or stop .-> work
```

![A run waiting for a human answer](docs/handoff.png)

## When it asks a human

A run pauses and shows you the question, with the work so far, when:

- the planner can't plan without knowing more
- an agent asks a question, or its confidence is below 60%
- the supervisor says only a person can decide, or rejects the same step three times
- the model refuses, or an agent runs out of attempts

You can answer, approve the work as it is, or stop the run. The state is saved after every stage,
so a run can wait for days, survive a restart, and carry on from the stage it had reached.

Confidence is the agent's own estimate and can be wrong. That is why the supervisor also checks
every step, using separate instructions.

## Try it on Windows

You need Git and [Python 3.13](https://www.python.org/downloads/) (64-bit). Versions 3.11 to 3.14
work too. **Python 3.15 does not work yet**, because Chroma can't be installed on it. You can keep
other versions of Python next to 3.13.

In the VS Code terminal (PowerShell), from the project folder:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env
.venv\Scripts\python -m agentflow add samples\remote-work-policy.md samples\travel-policy.pdf
.venv\Scripts\python -m streamlit run app.py
```

On macOS or Linux, use `python3 -m venv .venv`, `.venv/bin/python` and `cp`.

It starts in **demo mode**, with scripted replies instead of an AI, so you can see the whole flow
without an API key. For real answers, see [Free AI on your own PC](#free-ai-on-your-own-pc). Try these goals:

- `What is the remote work budget?` finds a sample document and finishes on its own.
- `What is the hotel limit in Mumbai?` finds its answer on page 2 of a sample PDF.
- `Explain quantum chips` finds nothing, so the researcher asks you.

The first search downloads a small embedding model (about 80 MB) that runs on your computer.

You can also press F5 in VS Code, or stay in the terminal with
`.venv\Scripts\python -m agentflow run "your goal"`.

## Add your own documents

Open **Documents** in the sidebar and add text, Markdown or PDF files, or use
`agentflow add file.pdf` in the terminal. Agents search them before any outside source, and name
the file and PDF page each fact came from. Adding a file again replaces the old version.

Scanned PDFs are only pictures of text, so they can't be read. PDFs that need a password can't be
read either.

## Save a report

Open a finished run and press **Download report** to get a Markdown file with the answer, the plan,
the tools used, the supervisor's checks and your own replies. In the terminal, add
`--save report.md` to the `run` command.

### If setup fails

| Message | What to do |
| --- | --- |
| `requires a different Python` or `with-dependency-conflicts` | `.venv` was made with the wrong Python. Delete the `.venv` folder and start again from `py -3.13 -m venv .venv`. |
| `No module named 'chromadb'` | The install step stopped before it finished. Run it again and read its last lines. |
| `py -3.13` finds no Python | Install it with `winget install Python.Python.3.13`, then open a new terminal. |

## Free AI on your own PC

[Ollama](https://ollama.com) runs an AI model on your computer. It needs no key and no account, and
your goals and documents don't leave the PC (Wikipedia searches do go online). In PowerShell:

```powershell
winget install Ollama.Ollama
```

Open a new terminal, then download the model once (about 3.4 GB) and check that it answers:

```powershell
ollama pull qwen3.5:4b
ollama run qwen3.5:4b "Say hello"
```

Then change one line in `.env` and restart the app:

```ini
LLM_PROVIDER=ollama
```

The model needs about 4 GB of free memory, so close heavy apps on a PC with 8 GB. On a laptop
without a graphics card, a question takes about 2 to 5 minutes.

A small model makes more mistakes than a paid one, and its supervisor can miss a wrong sum or a
missing part, so check answers that matter. If you have 16 GB of memory, a bigger model such as
`LLM_MODEL=qwen3.5:9b` should do better. Download it first, with `ollama pull qwen3.5:9b`.

## Use a paid model

Set these in `.env` and restart the app. API calls cost money, and one run makes several.

```ini
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your-key
```

For OpenAI, use `LLM_PROVIDER=openai` and `OPENAI_API_KEY`. Set `LLM_MODEL` to use a cheaper or
different model. `.env` is in `.gitignore`, so your key is not committed.

## Run the full stack

On a laptop the project uses SQLite and local files. With
[Docker Desktop](https://www.docker.com/products/docker-desktop/) you get the real servers:

```
docker compose up --build
```

Then open http://localhost:8501.

| Part | Laptop | Docker |
| --- | --- | --- |
| Runs, history and paused state | SQLite | PostgreSQL |
| Documents and long-term memory | Chroma, local files | Chroma server |
| Queue | A thread in the app | Redis and Celery |

To run a Celery worker directly on Windows, add `--pool=solo`, because its default pool does not
support Windows: `celery -A agentflow.worker worker --pool=solo`.

To look inside PostgreSQL, use pgAdmin or the PostgreSQL extension for VS Code, with user, password
and database all set to `agentflow`. SQL Server Management Studio only opens SQL Server.

## Find your way around

| File | What it does |
| --- | --- |
| `agentflow/graph.py` | How the team works together. Start here. |
| `agentflow/agents.py` | The planner, specialists and supervisor, with their prompts |
| `agentflow/tools.py` | Document search, Wikipedia, calculator and date |
| `agentflow/memory.py` | Long-term memory and documents in Chroma |
| `agentflow/documents.py` | Reads text, Markdown and PDF files |
| `agentflow/store.py` | Runs and history in the database |
| `agentflow/service.py` | Starts, resumes and retries runs |
| `agentflow/report.py` | Turns a run into a Markdown report |
| `agentflow/worker.py` | The Celery worker |
| `agentflow/llm.py` | Connects to Ollama, Anthropic or OpenAI |
| `agentflow/demo.py` | The scripted model for demo mode |
| `app.py` | The Streamlit app |

Run the tests with `.venv\Scripts\python -m pytest`. They need no API key.

## Limits

- There is no sign-in. Anyone who can open the app sees every run, so keep it on your computer.
- If a worker dies in the middle of a run, "Try again" appears after ten minutes.
- A retried stage starts again from its beginning, so its model calls are paid for twice.

## Next steps

- [x] Upload PDF files
- [ ] Show the tokens and cost of each run
- [ ] Add a web search tool
- [ ] Let people edit the plan before work starts
- [ ] Run independent steps at the same time
- [ ] Score answers against a set of example goals
- [ ] Add sign-in, so each person sees only their own runs
