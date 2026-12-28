import { FileText, LoaderCircle, Trash2, Upload } from "lucide-react";
import { type DragEvent, useState } from "react";
import { type StoredDocument, send, useData } from "../api";
import { Ago, Loading, Problem } from "../parts";
import { useWorkspace } from "../session";

interface Result {
  name: string;
  text: string;
  state: "reading" | "added" | "refused";
}

export function DocumentsPage() {
  const workspace = useWorkspace();
  const path = `/workspaces/${workspace.id}/documents`;
  const { data: documents, error, reload } = useData<StoredDocument[]>(path, 10);
  const [results, setResults] = useState<Result[]>([]);
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState("");
  const busy = results.some(({ state }) => state === "reading");

  const add = async (files: File[]) => {
    if (!files.length || busy) return;
    setResults(files.map(({ name }) => ({ name, text: `Reading ${name}`, state: "reading" })));
    for (const [index, file] of files.entries()) {
      const form = new FormData();
      form.append("file", file);
      let result: Result;
      try {
        const { message } = await send<{ message: string }>("POST", path, form);
        result = { name: file.name, text: message, state: "added" };
      } catch (refused) {
        result = { name: file.name, text: (refused as Error).message, state: "refused" };
      }
      setResults((all) => all.map((old, position) => (position === index ? result : old)));
      await reload();
    }
  };
  const drop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    add([...event.dataTransfer.files]);
  };
  const remove = async (name: string) => {
    if (!confirm(`Delete ${name}? The agents won't be able to search it any more.`)) return;
    setProblem("");
    try {
      await send("DELETE", `${path}?name=${encodeURIComponent(name)}`);
    } catch (refused) {
      setProblem((refused as Error).message);
    }
    await reload();
  };
  return (
    <>
      <h1>Documents</h1>
      <p className="lead">
        The agents search these files first, and say which file and page a fact came from.
        {!workspace.personal && " Everyone in the team can use them."}
      </p>
      <label
        className={dragging ? "drop over" : "drop"}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
      >
        <Upload size={22} />
        <span>
          <strong>Choose files</strong> or drop them here
          <small>Text, Markdown or PDF, up to 30 MB each</small>
        </span>
        <input
          type="file"
          multiple
          accept=".txt,.md,.pdf"
          disabled={busy}
          onChange={(event) => {
            add([...(event.target.files ?? [])]);
            event.target.value = "";
          }}
        />
      </label>
      <ul className="results" aria-live="polite">
        {results.map(({ name, text, state }) => (
          <li key={name} className={state}>
            {state === "reading" && <LoaderCircle size={16} className="spin" />}
            {text}
          </li>
        ))}
      </ul>
      <Problem text={problem || error?.message || ""} />
      {!documents && !error && <Loading />}
      {documents?.length === 0 && (
        <div className="empty">
          <h2>No documents yet</h2>
          <p>Add a policy, a price list or meeting notes, then start a run that asks about it.</p>
        </div>
      )}
      {!!documents?.length && (
        <ul className="rows">
          {documents.map(({ name, pages, added_by, added_at }) => (
            <li key={name}>
              <FileText size={20} />
              <span>
                <strong>{name}</strong>
                <small>
                  {!!pages && `${pages} ${pages === 1 ? "page" : "pages"}. `}
                  {added_at && (
                    <>
                      Added {added_by && `by ${added_by} `}
                      <Ago time={added_at} />
                    </>
                  )}
                </small>
              </span>
              <button
                type="button"
                className="button"
                aria-label={`Delete ${name}`}
                onClick={() => remove(name)}
              >
                <Trash2 size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
