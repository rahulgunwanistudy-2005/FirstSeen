"use client";

import { useRouter } from "next/navigation";
import { useId, useState } from "react";
import { ApiError, post, waitForJob } from "@/lib/api";
import { KIND_LABEL } from "@/lib/format";
import type { Anchor, Finding, WireStatus } from "@/lib/types";
import styles from "./ReleaseBar.module.css";

interface Props {
  fileId: string;
  status: WireStatus;
  action: string | null;
  findings: Finding[];
  anchorPhones: Anchor[];
  officer: string;
}

export function ReleaseBar({ fileId, status, action, findings, anchorPhones, officer }: Props) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const formId = useId();
  const blocked = status !== "clear";

  async function release() {
    setBusy(true);
    setMessage(null);
    try {
      await post(`/api/files/${fileId}/release`, { by: officer });
      setMessage({ tone: "ok", text: "Release approved and written to the audit log." });
    } catch (error) {
      setMessage({ tone: "error", text: error instanceof Error ? error.message : "Release failed." });
    } finally {
      setBusy(false);
    }
  }

  async function verify(form: FormData) {
    const finding = findings.find((f) => f.key === form.get("finding"));
    if (!finding) {
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const { job_id } = await post<{ job_id: string }>(`/api/files/${fileId}/verifications`, {
        kind: finding.kind,
        value: finding.raw_value,
        verified_via: String(form.get("via")),
        method: String(form.get("method") || "Called the number on file"),
        by: officer,
      });
      const outcome = await waitForJob(job_id);
      setMessage(
        outcome === "done"
          ? { tone: "ok", text: "Call recorded in the provenance ledger. The file was re-checked." }
          : { tone: "error", text: "The call was saved but re-checking the file did not finish. Reload to see it." },
      );
      setOpen(false);
      router.refresh();
    } catch (error) {
      const text =
        error instanceof ApiError && error.status === 0
          ? "The server is not answering yet. Try again in a minute."
          : error instanceof Error
            ? error.message
            : "Could not record the call.";
      setMessage({ tone: "error", text });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={styles.bar} aria-label="Release the wire">
      <div className={styles.row}>
        <button
          type="button"
          className="btn"
          onClick={release}
          disabled={blocked || busy}
          aria-describedby={blocked ? `${formId}-why` : undefined}
        >
          Release wire
        </button>
        {blocked ? (
          <p id={`${formId}-why`} className={styles.why}>
            {action ?? "Resolve the items below before releasing."}
          </p>
        ) : (
          <p className={styles.why}>Every payment contact traces to the file opening or a verified call.</p>
        )}
        {blocked && findings.length > 0 && (
          <button
            type="button"
            className="btn btn-quiet"
            aria-expanded={open}
            aria-controls={formId}
            onClick={() => setOpen((v) => !v)}
          >
            Record a verification call
          </button>
        )}
      </div>

      {open && (
        <form id={formId} className={styles.form} action={verify}>
          <p className={styles.help}>
            Record a call you made to a number obtained independently of this thread. A call to a
            number that appeared in the thread does not count, and FirstSeen will reject it.
          </p>
          <div className={styles.fields}>
            <label>
              What you confirmed
              <select name="finding" required defaultValue={findings[0]?.key}>
                {findings.map((f) => (
                  <option key={f.key} value={f.key}>
                    {KIND_LABEL[f.kind]} {f.display}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Number you called
              <select name="via" required defaultValue={anchorPhones[0]?.value}>
                {anchorPhones.map((a) => (
                  <option key={a.value} value={a.value}>
                    {a.value} ({a.party_name}, on file)
                  </option>
                ))}
                {findings
                  .filter((f) => f.kind === "phone")
                  .map((f) => (
                    <option key={f.key} value={f.raw_value}>
                      {f.display} (from the thread)
                    </option>
                  ))}
              </select>
            </label>
            <label className={styles.wide}>
              What was said
              <input name="method" placeholder="Seller confirmed the new account by phone" />
            </label>
          </div>
          <div className={styles.row}>
            <button type="submit" className="btn" disabled={busy}>
              {busy ? "Recording call…" : "Record call"}
            </button>
            <button type="button" className="btn btn-quiet" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}

      <p role="status" className={message?.tone === "error" ? styles.error : styles.ok}>
        {message?.text}
      </p>
    </section>
  );
}
