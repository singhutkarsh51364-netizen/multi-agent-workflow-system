import {
  Brain,
  Calculator,
  Check,
  Copy,
  Hand,
  LoaderCircle,
  type LucideIcon,
  Map,
  PenLine,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Status } from "./api";

const PERSON_COLORS = 6;

/** The same person always gets the same colour. */
function colorOf(name: string) {
  let sum = 0;
  for (const letter of name) sum = (sum * 31 + letter.codePointAt(0)!) % 9973;
  return sum % PERSON_COLORS;
}

function initialsOf(name: string) {
  const words = name.split(" ");
  const letters = words.length > 1 ? [words[0], words[words.length - 1]] : [name];
  return letters.map((word) => [...word][0]?.toUpperCase()).join("");
}

export function Avatar({ name, online, large }: { name: string; online?: boolean; large?: boolean }) {
  return (
    <span className={`avatar person-${colorOf(name)}${large ? " large" : ""}`} aria-hidden="true">
      {initialsOf(name)}
      {online && <span className="online" />}
    </span>
  );
}

const AGENT_ICONS: Record<string, LucideIcon> = {
  planner: Map,
  researcher: Search,
  analyst: Calculator,
  writer: PenLine,
  supervisor: ShieldCheck,
  memory: Brain,
  human: Hand,
};

export function AgentIcon({ agent, size = 16 }: { agent: string; size?: number }) {
  const Icon = AGENT_ICONS[agent] ?? Brain;
  return (
    <span className={`agent ${agent}`} aria-hidden="true">
      <Icon size={size} />
    </span>
  );
}

const STATUS_NAMES: Record<Status, string> = {
  queued: "Queued",
  running: "Working",
  waiting: "Needs you",
  done: "Done",
  stopped: "Stopped",
  failed: "Failed",
};

export function StatusTag({ status }: { status: Status }) {
  return <span className={`status ${status}`}>{STATUS_NAMES[status]}</span>;
}

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400],
  ["hour", 3_600],
  ["minute", 60],
];
const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

export function Ago({ time }: { time: string }) {
  const date = new Date(time);
  const seconds = (Date.now() - date.getTime()) / 1000;
  const unit = UNITS.find(([, size]) => seconds >= size);
  let text = unit ? relative.format(-Math.floor(seconds / unit[1]), unit[0]) : "just now";
  if (seconds > 7 * 86_400) text = date.toLocaleDateString(undefined, { dateStyle: "medium" });
  return (
    <time dateTime={time} title={date.toLocaleString()}>
      {text}
    </time>
  );
}

/** Counts up while something is being worked on. */
export function Elapsed({ since }: { since: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - new Date(since).getTime()) / 1000));
  const minutes = Math.floor(seconds / 60);
  return (
    <span className="elapsed" aria-hidden="true">
      {minutes}:{String(seconds % 60).padStart(2, "0")}
    </span>
  );
}

/** Text from an agent. Any HTML in it is shown as text, never run. */
export function Prose({ text }: { text: string }) {
  const newTab = { target: "_blank", rel: "noreferrer" };
  return (
    <div className="prose">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node: _, ...link }) => <a {...link} {...newTab} />,
          table: ({ node: _, ...table }) => (
            <div className="scroll">
              <table {...table} />
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  const [refused, setRefused] = useState(false);

  const copy = async () => {
    const done = await copyText(text);
    setCopied(done);
    setRefused(!done);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <button type="button" className="button" onClick={copy}>
      {copied ? <Check size={16} /> : <Copy size={16} />}
      <span aria-live="polite">{copied ? "Copied" : refused ? "Select it to copy" : label}</span>
    </button>
  );
}

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Browsers only allow the call above on https or localhost, not on http://192.168...
    const area = document.createElement("textarea");
    area.value = text;
    document.body.append(area);
    area.select();
    const done = document.execCommand("copy");
    area.remove();
    return done;
  }
}

export function Problem({ text }: { text: string }) {
  return text ? (
    <p className="problem" role="alert">
      {text}
    </p>
  ) : null;
}

export function Loading() {
  return (
    <p className="loading" role="status">
      <LoaderCircle size={18} className="spin" /> Loading
    </p>
  );
}

export function people(count: number) {
  return `${count} ${count === 1 ? "person" : "people"}`;
}

export function isOnline(seenAt: string) {
  return Date.now() - new Date(seenAt).getTime() < 2.5 * 60 * 1000;
}
