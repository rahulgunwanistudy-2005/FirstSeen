"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { post, upload, waitForJob } from "@/lib/api";
import styles from "./AddMail.module.css";

type Mode = "closed" | "files" | "paste";

export function AddMail({ fileId }: { fileId: string }) {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("closed");
  const [state, setState] = useState<{ busy: boolean; text: string; tone: "ok" | "error" | "" }>({
    busy: false,
    text: "",
    tone: "",
  });

  async function finish(job: { job_id: string; added: number; duplicates: number }) {
    setState({ busy: true, text: `Reading ${job.added} new message(s)…`, tone: "" });
    const outcome = await waitForJob(job.job_id);
    const dupes = job.duplicates ? ` ${job.duplicates} already in the file were skipped.` : "";
    setState({
      busy: false,
      tone: outcome === "done" ? "ok" : "error",
      text:
        outcome === "done"
          ? `Added ${job.added} message(s) and traced every number.${dupes}`
          : "The mail was saved but reading it did not finish. Reload in a moment.",
    });
    setMode("closed");
    router.refresh();
  }

  async function onFiles(form: FormData) {
    const files = form.getAll("files").filter((f): f is File => f instanceof File && f.size > 0);
    if (files.length === 0) {
      setState({ busy: false, tone: "error", text: "Choose at least one .eml or .mbox file." });
      return;
    }
    const body = new FormData();
    files.forEach((f) => body.append("files", f));
    setState({ busy: true, text: "Uploading…", tone: "" });
    try {
      await finish(await upload(`/api/files/${fileId}/messages`, body));
    } catch (error) {
      setState({ busy: false, tone: "error", text: error instanceof Error ? error.message : "Upload failed." });
    }
  }

  async function onPaste(form: FormData) {
    const text = String(form.get("text") ?? "");
    setState({ busy: true, text: "Reading the pasted thread…", tone: "" });
    try {
      await finish(await post(`/api/files/${fileId}/pasted`, { text }));
    } catch (error) {
      setState({ busy: false, tone: "error", text: error instanceof Error ? error.message : "Could not read that text." });
    }
  }

  return (
    <div className={styles.wrap}>
      <div className={styles.row}>
        <button type="button" className="btn btn-quiet" aria-expanded={mode === "files"} onClick={() => setMode(mode === "files" ? "closed" : "files")}>
          Add .eml or .mbox files
        </button>
        <button type="button" className="btn btn-quiet" aria-expanded={mode === "paste"} onClick={() => setMode(mode === "paste" ? "closed" : "paste")}>
          Paste a thread
        </button>
      </div>
      {mode === "files" && (
        <form action={onFiles} className={styles.form}>
          <label>
            Mail files
            <input type="file" name="files" accept=".eml,.mbox,message/rfc822" multiple required />
          </label>
          <button type="submit" className="btn" disabled={state.busy}>
            Add to file
          </button>
        </form>
      )}
      {mode === "paste" && (
        <form action={onPaste} className={styles.form}>
          <label>
            Thread text, with each message&apos;s From: and Sent: lines
            <textarea name="text" rows={8} required minLength={10} />
          </label>
          <button type="submit" className="btn" disabled={state.busy}>
            Add to file
          </button>
        </form>
      )}
      <p role="status" className={state.tone === "error" ? styles.error : styles.ok}>
        {state.text}
      </p>
    </div>
  );
}
