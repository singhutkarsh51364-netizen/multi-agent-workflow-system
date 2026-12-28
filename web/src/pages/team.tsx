import { type FormEvent, useState } from "react";
import { Navigate, useNavigate } from "react-router";
import { type Member, send, useAction, useData, type Workspace } from "../api";
import { Ago, Avatar, CopyButton, isOnline, Loading, people, Problem } from "../parts";
import { useSession, useWorkspace } from "../session";

export function TeamPage() {
  const team = useWorkspace();
  const session = useSession();
  const navigate = useNavigate();
  const path = `/workspaces/${team.id}`;
  const { data: members, error, reload } = useData<Member[]>(`${path}/members`, 10);
  const { act, busy, problem } = useAction();
  if (team.personal) return <Navigate to={`/w/${team.id}`} replace />;

  const owner = team.role === "owner";
  const change = (action: () => Promise<unknown>) =>
    act(async () => {
      await action();
      await Promise.all([reload(), session.reload()]);
    });
  const setRole = (member: Member, role: string) =>
    change(() => send("PATCH", `${path}/members/${member.id}`, { role }));
  const remove = (member: Member) => {
    if (!confirm(`Remove ${member.name} from ${team.name}? Their runs stay here.`)) return;
    change(() => send("DELETE", `${path}/members/${member.id}`));
  };
  const leave = () => {
    if (!confirm(`Leave ${team.name}? You will need a new invite to come back.`)) return;
    act(async () => {
      await send("DELETE", `${path}/members/${session.user.id}`);
      await session.reload();
      navigate("/");
    });
  };
  return (
    <>
      <h1>{team.name}</h1>
      <p className="lead">
        {members && `${people(members.length)}. `}Everyone here sees the same runs and documents,
        and anyone can answer the agents.
      </p>
      {owner ? (
        <Invite team={team} busy={busy} change={change} />
      ) : (
        <p className="quiet">To add somebody, ask an owner of the team for the invite link.</p>
      )}
      <Problem text={problem || error?.message || ""} />
      {!members && !error && <Loading />}
      <ul className="rows members">
        {members?.map((member) => {
          const me = member.id === session.user.id;
          const online = isOnline(member.seen_at);
          return (
            <li key={member.id}>
              <Avatar name={member.name} online={online} large />
              <span>
                <strong>
                  {member.name}
                  {me && " (you)"}
                </strong>
                <small>{member.email}</small>
              </span>
              <span className="activity">
                {online ? (
                  "Here now"
                ) : (
                  <>
                    Seen <Ago time={member.seen_at} />
                  </>
                )}
                <small>
                  {member.runs} {member.runs === 1 ? "run" : "runs"} started
                </small>
              </span>
              {owner ? (
                <select
                  aria-label={`Role of ${member.name}`}
                  value={member.role}
                  disabled={busy}
                  onChange={(event) => setRole(member, event.target.value)}
                >
                  <option value="owner">Owner</option>
                  <option value="member">Member</option>
                </select>
              ) : (
                <span className="role">{member.role}</span>
              )}
              {me ? (
                <button type="button" className="button" disabled={busy} onClick={leave}>
                  Leave
                </button>
              ) : (
                owner && (
                  <button
                    type="button"
                    className="button"
                    disabled={busy}
                    aria-label={`Remove ${member.name}`}
                    onClick={() => remove(member)}
                  >
                    Remove
                  </button>
                )
              )}
            </li>
          );
        })}
      </ul>
      {owner && <Rename team={team} busy={busy} change={change} />}
    </>
  );
}

interface PartProps {
  team: Workspace;
  busy: boolean;
  change: (action: () => Promise<unknown>) => Promise<void>;
}

function Invite({ team, busy, change }: PartProps) {
  const link = `${location.origin}/join/${team.invite}`;
  const local = ["localhost", "127.0.0.1"].includes(location.hostname);
  const reset = () => {
    if (!confirm("Make a new link? The old one stops working.")) return;
    change(() => send("POST", `/workspaces/${team.id}/invite`));
  };
  return (
    <section className="invite">
      <h2>Invite people</h2>
      <p>Anyone with this link can join the team, so only send it to people you trust.</p>
      <div className="buttons">
        <input
          readOnly
          aria-label="Invite link"
          value={link}
          onFocus={(event) => event.target.select()}
        />
        <CopyButton text={link} label="Copy link" />
        <button type="button" className="button" disabled={busy} onClick={reset}>
          Make a new link
        </button>
      </div>
      {local && (
        <p>
          <strong>This link only opens on this computer</strong>, because you are using the app at{" "}
          {location.hostname}. The README explains how to let other computers connect.
        </p>
      )}
    </section>
  );
}

function Rename({ team, busy, change }: PartProps) {
  const [name, setName] = useState(team.name);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change(() => send("PATCH", `/workspaces/${team.id}`, { name }));
  };
  return (
    <form className="stack" onSubmit={submit}>
      <label>
        Team name
        <input
          value={name}
          maxLength={80}
          required
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <button type="submit" className="button" disabled={busy || name.trim() === team.name}>
        Rename
      </button>
    </form>
  );
}
