# Multi-Agent Workflow System

Give a goal to a small group of AI agents. They plan the work, use tools, remember earlier runs,
check each other, and stop to ask you when they are not sure.

It is made for company teams. People sign in, see who else is there, share runs and documents, and
anyone in the team can answer when the agents get stuck. It works just as well for one person.

**Live app:** https://utkarshsingh.tail5784c2.ts.net (it runs on my own PC, so it is online only
while the PC is on)

![A team's workspace, with its runs and who is there](docs/team.png)

```mermaid
flowchart LR
    goal([Goal]) --> recall[Recall similar runs]
    recall --> plan[Planner]
    plan -. if you asked to see it .-> check{{Check the plan}}
    check -.-> work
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
.venv\Scripts\python -m agentflow serve
```

Open http://localhost:8000 and create an account. The first account gets any runs and documents that
were added before, so make your own first.

On macOS or Linux, use `python3 -m venv .venv`, `.venv/bin/python` and `cp`.

It starts in **demo mode**, with scripted replies instead of an AI, so you can see the whole flow
without an API key. For real answers, see [Free AI on your own PC](#free-ai-on-your-own-pc). Try these goals:

- `What is the remote work budget?` finds a sample document and finishes on its own.
- `What is the hotel limit in Mumbai?` finds its answer on page 2 of a sample PDF.
- `Explain quantum chips` finds nothing, so the researcher asks you.

The first search downloads a small embedding model (about 80 MB) that runs on your computer.

## Work as a team

1. Open the workspace menu at the top left and choose **Create a team**.
2. On the **Team** page, copy the invite link and send it to your colleagues.
3. They open the link, create an account, and are in.

Everyone in a team sees the same runs and documents, who is online, who started what, and who
answered the agents. Each team has its own documents and memory, so the agents never use one team's
files for another. Everybody also has a personal workspace that nobody else can see.

Teammates can discuss a run in its comments. The agents don't read those.

Owners can invite and remove people, choose other owners and rename the team. After removing
somebody, make a new invite link so that the old one stops working.

If somebody forgets their password, run this on the computer that runs the app:
`.venv\Scripts\python -m agentflow reset-password name@company.com`

### Let other computers connect

The app only answers your own computer until you say otherwise. For colleagues **on the same
network**, such as the office Wi-Fi:

```powershell
.venv\Scripts\python -m agentflow serve --host 0.0.0.0
```

1. If Windows asks about the firewall, allow Python on private networks.
2. Run `ipconfig` and find your **IPv4 Address**, for example `192.168.1.20`.
3. Open `http://192.168.1.20:8000` yourself, and copy the invite link from there.

Your computer has to stay on. This connection is not encrypted, so use it only on a network you
trust. Set `OPEN_SIGNUP=false` in `.env` to allow new accounts only through an invite link.

For colleagues **somewhere else**, [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel)
gives the app on your PC a public https address, free of charge:

1. Set `OPEN_SIGNUP=false` in `.env`, so that strangers can't create an account, and restart the app.
2. Run `winget install Tailscale.Tailscale`, then open Tailscale and sign in.
3. Keep the app running. In a new terminal, run `tailscale funnel --bg 8000`. The first time, it
   opens a page where you allow this. Then it prints your address, which can take ten minutes to
   start working.
4. Open that address yourself, and copy the invite link from there.

Colleagues don't need Tailscale. The address works while your PC and the app are running. To take
it offline, run `tailscale funnel reset`. For one that never sleeps, run the [full stack](#run-the-full-stack) on a server, behind a
web server that adds https, such as [Caddy](https://caddyserver.com). Set `FORWARDED_ALLOW_IPS` to
that web server's address, so the app knows the connection is encrypted. Change the database
password in `docker-compose.yml` first.

## Use it from the terminal

You can also press F5 in VS Code, or stay in the terminal with
`.venv\Scripts\python -m agentflow run "your goal"`. It uses your personal workspace. When several
people have an account, add `--email you@company.com`.

## Add your own documents

Open **Documents** and add text, Markdown or PDF files, or use
`agentflow add file.pdf` in the terminal. Agents search them before any outside source, and name
the file and PDF page each fact came from. Adding a file again replaces the old version.

Scanned PDFs are only pictures of text, so they can't be read. PDFs that need a password can't be
read either.

## Check the plan first

Tick **Show me the plan first** before you start a run. It then waits until you or a teammate have
looked at the plan. You can reword steps, move them, give them to another agent, add or remove them.

Steps that don't need each other's results, such as looking up three cities, are worked on at the
same time, up to three at once. A free model on your own PC still does them one by one, because it
can only answer one question at a time.

## Search the web

The researcher looks in your documents first, then on the web and Wikipedia, and names the address
each fact came from. Web search uses [Tavily](https://tavily.com). It works without a key, but only
for a few searches, so get a free key there (1,000 searches a month, no card needed) and set
`TAVILY_API_KEY` in `.env`.

The search words an agent writes are sent to Tavily. Agents are told to leave private details out,
but can make mistakes, so set `WEB_SEARCH=false` if you work with sensitive documents.

## See what a run costs

Under the answer, **AI use** shows how many tokens a run has used, in how many AI calls, and about
what it cost. It is also in the report and in the terminal. Models on your own computer are free,
and demo mode uses no AI, so it shows nothing.

Prices are listed in `agentflow/costs.py`, as they were on 29 December 2026. For another paid model,
set `LLM_INPUT_PRICE` and `LLM_OUTPUT_PRICE` in `.env`, in US dollars for a million tokens. The
provider's bill is what counts: calls that fail before the reply arrives are not in this number.

## Score the answers

Changing the model or a prompt can make answers better or worse. To find out, run the example goals:

```powershell
.venv\Scripts\python -m agentflow score samples\goals.json
```

It shows which goals passed, how long each took, and what was wrong with the others. Demo mode
understands nothing, so two goals fail there. Your own list can check that an answer contains
certain texts, or that the agents ask instead of guessing. The goals run in a temporary workspace
that is deleted afterwards. With a paid model, this costs money like any other run.

## Save a report

Open a finished run and press **Download report** to get a Markdown file with the answer, the plan,
the tools used, the supervisor's checks, your own replies and the cost. In the terminal, add
`--save report.md` to the `run` command.

### If setup fails

| Message | What to do |
| --- | --- |
| `requires a different Python` or `with-dependency-conflicts` | `.venv` was made with the wrong Python. Delete the `.venv` folder and start again from `py -3.13 -m venv .venv`. |
| `No module named 'chromadb'` | The install step stopped before it finished. Run it again and read its last lines. |
| `py -3.13` finds no Python | Install it with `winget install Python.Python.3.13`, then open a new terminal. |

## Free AI on your own PC

[Ollama](https://ollama.com) runs an AI model on your computer. It needs no key and no account, and
your goals and documents don't leave the PC. Only [web](#search-the-web) and Wikipedia searches go
online. In PowerShell:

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

## Free AI from Google

If your PC is too slow for its own model, Google's Gemini has a free key that needs no bank card:

1. Make a key at [Google AI Studio](https://aistudio.google.com/apikey).
2. Run `.venv\Scripts\python -m pip install -e ".[dev]"` once, to add what Gemini needs.
3. Set these in `.env` and restart the app:

```ini
LLM_PROVIDER=gemini
GEMINI_API_KEY=your-key
LLM_INPUT_PRICE=0
LLM_OUTPUT_PRICE=0
```

A free key allows a limited number of calls a minute and a day, and Google may use what you send to
improve its products. Don't use it with private documents.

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

Then open http://localhost:8000.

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
| `agentflow/tools.py` | Document, web and Wikipedia search, and the calculator |
| `agentflow/memory.py` | Long-term memory and documents in Chroma |
| `agentflow/documents.py` | Reads text, Markdown and PDF files |
| `agentflow/api.py` | The web server, and who may see what |
| `agentflow/accounts.py` | People, passwords, teams and invites |
| `agentflow/database.py` | The database tables, and upgrades from older versions |
| `agentflow/store.py` | Runs and history in the database |
| `agentflow/service.py` | Starts, resumes and retries runs |
| `agentflow/report.py` | Turns a run into a Markdown report |
| `agentflow/worker.py` | The Celery worker |
| `agentflow/llm.py` | Connects to Ollama, Gemini, Anthropic or OpenAI |
| `agentflow/costs.py` | Counts tokens and works out the cost |
| `agentflow/scoring.py` | Checks answers to example goals |
| `agentflow/demo.py` | The scripted model for demo mode |
| `web/src/` | The React app that people see |
| `agentflow/web/` | The same app, built. Don't edit it by hand. |

Run the tests with `.venv\Scripts\python -m pytest`. They need no API key.

You need [Node.js](https://nodejs.org) 22 only to change the web app. Keep `agentflow serve` running,
and in a second terminal:

```powershell
cd web
npm install
npm run dev
```

Vite prints the address to open. Run `npm run build` before you commit, which updates
`agentflow/web`.

## Limits

- There are no emails yet. You send invite links yourself, and email addresses are not checked.
- Everybody in a team can delete its documents.
- If a worker dies in the middle of a run, "Try again" appears after ten minutes.
- A retried stage starts again from its beginning, so its model calls are paid for twice.

## Next steps

- [x] Upload PDF files
- [x] Show the tokens and cost of each run
- [x] Add a web search tool
- [x] Let people edit the plan before work starts
- [x] Run independent steps at the same time
- [x] Score answers against a set of example goals
- [x] Add sign-in, teams and a new interface
- [x] Let teammates comment on a run
