import { ArrowRight, MessageCircle, UserPlus } from "lucide-react";
import { type CSSProperties, type FormEvent, type KeyboardEvent, useState } from "react";
import { Link, useNavigate } from "react-router";
import { type ListedRun, type Member, send, useAction, useData, type Workspace } from "../api";
import { AgentIcon, Ago, Avatar, isOnline, Loading, Problem, StatusTag } from "../parts";
import { useSession, useWorkspace } from "../session";

const EXAMPLES = [
  "Compare three ways our team could share meeting notes",
  "What is the remote work budget?",
  "Plan a two-day team offsite for 12 people",
];
const WORKING = ["queued", "running", "waiting"];

type Filter = "all" | "mine" | "working" | "finished";

export function RunsPage() {
  const workspace = useWorkspace();
  const { user } = useSession();
  const { data: runs, error } = useData<ListedRun[]>(`/workspaces/${workspace.id}/runs`, 3);
  const [filter, setFilter] = useState<Filter>("all");
  const [goal, setGoal] = useState("");

  const filters: [Filter, string][] = [
    ["all", "All"],
    ["working", "In progress"],
    ["finished", "Finished"],
  ];
  if (!workspace.personal) filters.splice(1, 0, ["mine", "Started by me"]);

  const shown = runs?.filter((run) => {
    if (filter === "mine") return run.created_by === user.id;
    if (filter === "working") return WORKING.includes(run.status);
    if (filter === "finished") return !WORKING.includes(run.status);
    return true;
  });
  return (
    <>
      <section className="hero">
        <NewRun workspace={workspace} goal={goal} setGoal={setGoal} />
        <Crew runs={runs ?? []} />
      </section>
      <div className="with-aside">
        <section>
          <div className="heading">
            <h2>Runs</h2>
            {!!runs?.length && (
              <div className="filters" role="group" aria-label="Show">
                {filters.map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={filter === value}
                    onClick={() => setFilter(value)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
          </div>
          {error && <Problem text={error.message} />}
          {!runs && !error && <Loading />}
          {runs?.length === 0 && <NoRuns choose={setGoal} />}
          {!!runs?.length && !shown?.length && <p className="quiet">No runs here.</p>}
          {!!shown?.length && <RunList runs={shown} workspace={workspace} />}
        </section>
        {workspace.personal ? <MakeATeam id={workspace.id} /> : <Teammates id={workspace.id} />}
      </div>
    </>
  );
}

export function WaitingPage() {
  const workspace = useWorkspace();
  const { data: runs, error } = useData<ListedRun[]>(`/workspaces/${workspace.id}/runs`, 3);
  const waiting = runs?.filter((run) => run.status === "waiting");
  return (
    <>
      <h1>Needs you</h1>
      <p className="lead">
        {workspace.personal
          ? "The agents stopped here because they need your answer."
          : "The agents stopped here because they need an answer. Anyone in the team can give it."}
      </p>
      {error && <Problem text={error.message} />}
      {!runs && !error && <Loading />}
      {waiting?.length === 0 && (
        <div className="empty">
          <h2>Nothing is waiting</h2>
          <p>When an agent isn't sure about something, its question shows up here.</p>
        </div>
      )}
      {!!waiting?.length && <RunList runs={waiting} workspace={workspace} />}
    </>
  );
}

interface NewRunProps {
  workspace: Workspace;
  goal: string;
  setGoal: (goal: string) => void;
}

function NewRun({ workspace, goal, setGoal }: NewRunProps) {
  const navigate = useNavigate();
  const [checkPlan, setCheckPlan] = useState(false);
  const { act, busy, problem } = useAction();

  const start = () =>
    act(async () => {
      const { id } = await send<{ id: string }>("POST", `/workspaces/${workspace.id}/runs`, {
        goal,
        check_plan: checkPlan,
      });
      navigate(`/w/${workspace.id}/runs/${id}`);
    });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    start();
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && goal.trim() && !busy) start();
  };
  return (
    <form className="new-run" onSubmit={submit}>
      <h1>
        <label htmlFor="goal">What should the agents work on?</label>
      </h1>
      <div className="composer">
        <textarea
          id="goal"
          rows={3}
          maxLength={10_000}
          value={goal}
          onChange={(event) => setGoal(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Describe the result you want, and anything the agents should know"
        />
        <div className="composer-foot">
          <label>
            <input
              type="checkbox"
              checked={checkPlan}
              onChange={(event) => setCheckPlan(event.target.checked)}
            />
            Show me the plan first
          </label>
          <button type="submit" className="button main" disabled={busy || !goal.trim()}>
            Start <ArrowRight size={16} />
          </button>
        </div>
      </div>
      <Problem text={problem} />
    </form>
  );
}

/** One piece for each step, filled in as the agents finish them. */
function Progress({ run }: { run: ListedRun }) {
  const steps = run.plan ?? [];
  if (!steps.length && run.status !== "running") return null;
  return (
    <span className="progress" aria-hidden="true">
      {steps.map((step, index) => {
        const done = run.status === "done" || index < run.step;
        const now = run.status === "running" && !done && index < run.step + run.together;
        return <i key={index} className={`${step.agent} ${done ? "done" : now ? "now" : ""}`} />;
      })}
      {!steps.length && <i className="planner now" />}
    </span>
  );
}

const CREW = ["planner", "researcher", "analyst", "writer", "supervisor"];

/** The agents, with the ones whose turn it is standing out. */
function Crew({ runs }: { runs: ListedRun[] }) {
  const running = runs.filter(({ status }) => status === "running");
  const busy = new Set(
    running.flatMap(({ plan, step, together }) =>
      plan?.length
        ? plan.slice(step, step + Math.max(together, 1)).map(({ agent }) => agent)
        : ["planner"],
    ),
  );
  return (
    <div className="crew-row">
      <ul>
        {CREW.map((agent) => (
          <li key={agent} className={busy.has(agent) ? "busy" : ""}>
            <AgentIcon agent={agent} size={22} />
            {agent}
          </li>
        ))}
      </ul>
      <p>
        {!running.length && "The agents are ready."}
        {running.length === 1 && `Working on “${running[0].goal}”`}
        {running.length > 1 && `Working on ${running.length} runs`}
      </p>
    </div>
  );
}

function RunList({ runs, workspace }: { runs: ListedRun[]; workspace: Workspace }) {
  return (
    <ul className="runs">
      {runs.map((run, index) => (
        <li key={run.id} style={{ "--order": Math.min(index, 8) } as CSSProperties}>
          <Link to={`/w/${workspace.id}/runs/${run.id}`}>
            <StatusTag status={run.status} />
            <span className="goal">{run.goal}</span>
            <Progress run={run} />
            <span className="details">
              {!workspace.personal && run.started_by && (
                <>
                  <Avatar name={run.started_by} />
                  {run.started_by},{" "}
                </>
              )}
              <Ago time={run.created_at} />
              {!!run.plan?.length && WORKING.includes(run.status) && (
                <span>
                  Step {Math.min(run.step + 1, run.plan.length)} of {run.plan.length}
                </span>
              )}
              {!!run.comments && (
                <span className="comment-count">
                  <MessageCircle size={14} />
                  {run.comments} {run.comments === 1 ? "comment" : "comments"}
                </span>
              )}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function NoRuns({ choose }: { choose: (goal: string) => void }) {
  return (
    <div className="empty">
      <h3>Nothing here yet</h3>
      <p>Write a goal above, or start from one of these.</p>
      <ul className="examples">
        {EXAMPLES.map((example, index) => (
          <li key={example}>
            <button
              type="button"
              onClick={() => {
                choose(example);
                document.getElementById("goal")?.focus();
              }}
            >
              <AgentIcon agent={["writer", "researcher", "planner"][index]} />
              {example}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Teammates({ id }: { id: string }) {
  const { data: members } = useData<Member[]>(`/workspaces/${id}/members`, 10);
  return (
    <aside className="teammates">
      <h2>Your team</h2>
      <ul>
        {members?.map((member) => (
          <li key={member.id}>
            <Avatar name={member.name} online={isOnline(member.seen_at)} />
            <span>
              <strong>{member.name}</strong>
              <small>
                <Doing member={member} />
              </small>
            </span>
          </li>
        ))}
      </ul>
      <Link to={`/w/${id}/team`}>
        <UserPlus size={16} /> {members?.length === 1 ? "Invite people" : "See the team"}
      </Link>
    </aside>
  );
}

function Doing({ member }: { member: Member }) {
  if (member.active_runs) {
    return `${member.active_runs} ${member.active_runs === 1 ? "run" : "runs"} in progress`;
  }
  if (isOnline(member.seen_at)) return "Here now";
  return (
    <>
      Seen <Ago time={member.seen_at} />
    </>
  );
}

function MakeATeam({ id }: { id: string }) {
  const teams = useSession().workspaces.filter(({ personal }) => !personal);
  return (
    <aside className="teammates">
      <h2>{teams.length ? "Your teams" : "Work with others"}</h2>
      {teams.length ? (
        <ul>
          {teams.map((team) => (
            <li key={team.id}>
              <Link to={`/w/${team.id}`}>{team.name}</Link>
            </li>
          ))}
        </ul>
      ) : (
        <p>
          Only you can see this workspace. In a team, everyone shares the runs and documents, and
          can answer the agents' questions.
        </p>
      )}
      <Link to={`/w/${id}/new-team`}>
        <UserPlus size={16} /> Create a team
      </Link>
    </aside>
  );
}
