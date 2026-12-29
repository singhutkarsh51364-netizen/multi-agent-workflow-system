import { ArrowUp, Check, Download, Hand, Plus, RotateCw, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { type Run, type Step, send, type TeamEvent, useAction, useData } from "../api";
import {
  AgentIcon,
  Ago,
  Avatar,
  CopyButton,
  Elapsed,
  Loading,
  Problem,
  Prose,
  StatusTag,
} from "../parts";
import { useSession, useWorkspace } from "../session";

const MOVING = ["queued", "running"];

export function RunPage() {
  const { runId = "" } = useParams();
  const workspace = useWorkspace();
  const session = useSession();
  const [every, setEvery] = useState(2);
  const { data: run, error, reload } = useData<Run>(`/runs/${runId}`, every);
  const { act, busy, problem } = useAction();
  const moving = !run || MOVING.includes(run.status);

  // A finished run hardly changes, so ask about it less often.
  useEffect(() => setEvery(moving ? 2 : 5), [moving]);

  if (!run) return error ? <Problem text={error.message} /> : <Loading />;
  const change = (action: () => Promise<void>) =>
    act(async () => {
      try {
        await action();
      } finally {
        await Promise.all([reload(), session.reload()]);
      }
    });
  const checking = run.status === "waiting" && run.asks === "plan";
  return (
    <article className="run">
      <header>
        <Link to={`/w/${workspace.id}`}>All runs</Link>
        <h1>{run.goal}</h1>
        <p className="details">
          <StatusTag status={run.status} />
          {run.started_by && (
            <>
              <Avatar name={run.started_by} />
              {run.started_by},{" "}
            </>
          )}
          <Ago time={run.created_at} />
        </p>
        {error && <Problem text={error.message} />}
      </header>

      <div className="columns">
        <div className="work">
          {!!run.plan?.length && !checking && <Plan run={run} />}
          {checking && <PlanCheck run={run} busy={busy} change={change} />}
          {run.status === "waiting" && !checking && (
            <Handoff key={run.question} run={run} busy={busy} change={change} />
          )}
          <Problem text={problem} />
          {run.error && run.status === "failed" && <Problem text={run.error} />}
          {run.can_retry && (
            <button
              type="button"
              className="button main"
              disabled={busy}
              onClick={() => change(() => send("POST", `/runs/${run.id}/retry`))}
            >
              <RotateCw size={16} /> Try again
            </button>
          )}
          {run.answer && (
            <section className="answer">
              <div className="heading">
                <h2>Answer</h2>
                <div className="buttons">
                  <CopyButton text={run.answer} label="Copy" />
                  <a className="button" href={`/api/runs/${run.id}/report`} download>
                    <Download size={16} /> Download report
                  </a>
                </div>
              </div>
              <Prose text={run.answer} />
            </section>
          )}
          {!workspace.personal && <Comments run={run} reload={reload} />}
          {run.usage && (
            <section>
              <h2>AI use</h2>
              <p className="quiet">{run.usage}</p>
            </section>
          )}
        </div>
        <Timeline run={run} />
      </div>
    </article>
  );
}

function Plan({ run }: { run: Run }) {
  const stateOf = (index: number) => {
    if (index < run.step) return "done";
    if (index >= run.step + run.together) return "later";
    if (run.status === "running") return "now";
    return index === run.step ? run.status : "later";
  };
  return (
    <ol className="plan" aria-label="The plan">
      {run.plan!.map((step, index) => {
        const state = stateOf(index);
        return (
          <li key={index} className={state} aria-current={state === "now" ? "step" : undefined}>
            <AgentIcon agent={step.agent} />
            <span>
              <strong>
                {step.agent}
                {state === "done" && <Check size={14} aria-label="done" />}
              </strong>
              {step.task}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

interface HandoffProps {
  run: Run;
  busy: boolean;
  change: (action: () => Promise<void>) => void;
}

function Handoff({ run, busy, change }: HandoffProps) {
  const [message, setMessage] = useState("");
  const reply = (action: string) =>
    change(() => send("POST", `/runs/${run.id}/reply`, { action, message }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    reply("answer");
  };
  return (
    <form className="handoff" onSubmit={submit}>
      <h2>
        <Hand size={20} /> The agents need your answer
      </h2>
      <Prose text={run.question} />
      {run.draft && (
        <details open>
          <summary>The work so far</summary>
          <Prose text={run.draft} />
        </details>
      )}
      <label>
        Your answer
        <textarea
          rows={3}
          maxLength={10_000}
          value={message}
          onChange={(event) => setMessage(event.target.value)}
        />
      </label>
      <div className="buttons">
        <button type="submit" className="button main" disabled={busy || !message.trim()}>
          Send answer
        </button>
        <button type="button" className="button" disabled={busy} onClick={() => reply("approve")}>
          {run.draft ? "Approve the work as it is" : "Let the agents decide"}
        </button>
        <button type="button" className="button" disabled={busy} onClick={() => reply("stop")}>
          Stop this run
        </button>
      </div>
    </form>
  );
}

function Comments({ run, reload }: { run: Run; reload: () => Promise<void> }) {
  const { user } = useSession();
  const [message, setMessage] = useState("");
  const { act, busy, problem } = useAction();
  const path = `/runs/${run.id}/comments`;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    act(async () => {
      await send("POST", path, { message });
      setMessage("");
      await reload();
    });
  };
  const remove = (id: number) => {
    if (!confirm("Delete your comment?")) return;
    act(async () => {
      await send("DELETE", `${path}/${id}`);
      await reload();
    });
  };
  return (
    <section className="comments">
      <h2>Comments</h2>
      {!!run.comments.length && (
        <ul>
          {run.comments.map((comment) => (
            <li key={comment.id}>
              <Avatar name={comment.person} />
              <div>
                <p className="details">
                  <strong>{comment.person}</strong> <Ago time={comment.created_at} />
                  {comment.user_id === user.id && (
                    <button
                      type="button"
                      className="link"
                      disabled={busy}
                      onClick={() => remove(comment.id)}
                    >
                      Delete
                    </button>
                  )}
                </p>
                <p className="said">{comment.message}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit}>
        <label>
          Add a comment for your team
          <textarea
            rows={2}
            maxLength={5_000}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
          />
          <small>The agents don't read comments.</small>
        </label>
        <Problem text={problem} />
        <button type="submit" className="button" disabled={busy || !message.trim()}>
          Comment
        </button>
      </form>
    </section>
  );
}

const SPECIALISTS = ["researcher", "analyst", "writer"];
const MAX_STEPS = 10;

function PlanCheck({ run, busy, change }: HandoffProps) {
  // Steps need a key of their own, because they can move.
  const [steps, setSteps] = useState(() => run.plan!.map((step, key) => ({ ...step, key })));
  const [nextKey, setNextKey] = useState(steps.length);

  const edit = (key: number, values: Partial<Step>) =>
    setSteps(steps.map((step) => (step.key === key ? { ...step, ...values } : step)));
  const moveUp = (index: number) => {
    const moved = [...steps];
    moved.splice(index - 1, 0, ...moved.splice(index, 1));
    setSteps(moved);
  };
  const add = () => {
    const step = { agent: "researcher", task: "", needs_earlier: true, key: nextKey };
    setSteps([...steps.slice(0, -1), step, ...steps.slice(-1)]);
    setNextKey(nextKey + 1);
  };
  const reply = (action: string) =>
    change(() =>
      send("POST", `/runs/${run.id}/reply`, {
        action,
        steps: steps.map(({ key: _, ...step }) => step),
      }),
    );
  const submit = (event: FormEvent) => {
    event.preventDefault();
    reply("approve");
  };
  return (
    <form className="handoff" onSubmit={submit}>
      <h2>
        <Hand size={20} /> Is this plan right?
      </h2>
      <p>Change it if you like. Work starts when you approve it. The writer goes last.</p>
      <ol className="plan-editor">
        {steps.map((step, index) => (
          <li key={step.key}>
            <AgentIcon agent={step.agent} />
            <select
              aria-label={`Who does step ${index + 1}`}
              value={step.agent}
              onChange={(event) => edit(step.key, { agent: event.target.value })}
            >
              {SPECIALISTS.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
            <textarea
              aria-label={`Task of step ${index + 1}`}
              rows={2}
              maxLength={2_000}
              required
              value={step.task}
              onChange={(event) => edit(step.key, { task: event.target.value })}
            />
            {index > 0 && index < steps.length - 1 && (
              <label>
                <input
                  type="checkbox"
                  checked={step.needs_earlier === false}
                  onChange={(event) =>
                    edit(step.key, { needs_earlier: !event.target.checked })
                  }
                />
                Can be done at the same time as the step above
              </label>
            )}
            <span className="buttons">
              <button
                type="button"
                className="button"
                disabled={index === 0}
                aria-label={`Move step ${index + 1} up`}
                onClick={() => moveUp(index)}
              >
                <ArrowUp size={16} />
              </button>
              <button
                type="button"
                className="button"
                disabled={steps.length === 1}
                aria-label={`Remove step ${index + 1}`}
                onClick={() => setSteps(steps.filter(({ key }) => key !== step.key))}
              >
                <Trash2 size={16} />
              </button>
            </span>
          </li>
        ))}
      </ol>
      <div className="buttons">
        <button type="submit" className="button main" disabled={busy}>
          Approve and start
        </button>
        <button
          type="button"
          className="button"
          disabled={busy || steps.length >= MAX_STEPS}
          onClick={add}
        >
          <Plus size={16} /> Add a step
        </button>
        <button type="button" className="button" disabled={busy} onClick={() => reply("stop")}>
          Stop this run
        </button>
      </div>
    </form>
  );
}

function Timeline({ run }: { run: Run }) {
  return (
    <section className="timeline">
      <h2>What happened</h2>
      <ol>
        {run.events.map((event) => (
          <li key={event.id}>
            {event.kind === "human" && event.person ? (
              <Avatar name={event.person} />
            ) : (
              <AgentIcon agent={event.agent} />
            )}
            <div>
              <p className="details">
                <strong>{whoDid(event)}</strong> <Ago time={event.created_at} />
              </p>
              <Message event={event} />
            </div>
          </li>
        ))}
        {MOVING.includes(run.status) && (
          <li className="working" role="status">
            <span className="dots" aria-hidden="true" />
            <p>
              {run.status === "queued" ? "Waiting for its turn" : "Working"}{" "}
              {!!run.events.length && <Elapsed since={run.events[run.events.length - 1].created_at} />}
            </p>
          </li>
        )}
      </ol>
    </section>
  );
}

function whoDid(event: TeamEvent) {
  if (event.kind === "handoff") return "Asked for help";
  if (event.kind === "human") return event.person || "You";
  return event.agent;
}

const TOOLS: Record<string, string> = {
  search_documents: "Searched your documents",
  search_web: "Searched the web",
  search_wikipedia: "Searched Wikipedia",
  calculate: "Calculated",
  todays_date: "Checked today's date",
};

function Message({ event }: { event: TeamEvent }) {
  if (event.kind === "draft") {
    return (
      <details>
        <summary>Handed in a draft</summary>
        <Prose text={event.message} />
      </details>
    );
  }
  if (event.kind === "plan") {
    const steps = event.message.split("\n").length;
    return <p>Made a plan with {steps === 1 ? "1 step" : `${steps} steps`}.</p>;
  }
  if (event.kind === "tool") {
    const [, name, input] = event.message.match(/^(\w+)\((.*)\)$/s) ?? [];
    if (!name) return <p>{event.message}</p>;
    return (
      <p>
        {TOOLS[name] ?? name}
        {input && (
          <>
            : <q>{input}</q>
          </>
        )}
      </p>
    );
  }
  return <Prose text={event.message} />;
}
