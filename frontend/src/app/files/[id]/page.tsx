import Link from "next/link";
import { Quote } from "@/components/Quote";
import { ReleaseBar } from "@/components/ReleaseBar";
import { Stamp } from "@/components/Stamp";
import { getFile } from "@/lib/file-data";
import { CHANNEL_LABEL, KIND_LABEL, STATUS_LABEL, day, pct, when } from "@/lib/format";
import type { Analysis, Finding, ThreadMessage } from "@/lib/types";
import styles from "./release.module.css";

function authLine(message: ThreadMessage | undefined): { text: string; genuine: boolean } | null {
  if (!message) {
    return null;
  }
  const { spf, dkim, dmarc } = message.auth;
  const genuine = [spf, dkim, dmarc].every((v) => v === "pass") && message.header_findings.length === 0;
  const results = `SPF ${spf}, DKIM ${dkim}, DMARC ${dmarc}`;
  return {
    genuine,
    text: genuine
      ? `${results}. This came from the real account; header checks would let it through.`
      : `${results}. ${message.header_findings.map((h) => h.detail).join(". ")}.`,
  };
}

function Comparison({ finding, analysis }: { finding: Finding; analysis: Analysis }) {
  const message = analysis.messages.find((m) => m.message_id === finding.first_seen_message);
  const auth = authLine(message);
  const onFileKind = finding.kind === "phone" ? "number" : KIND_LABEL[finding.kind].toLowerCase();
  return (
    <section className={styles.compare} aria-labelledby="compare-title">
      <h2 id="compare-title" className="visually-hidden">
        The {onFileKind} on file compared with the one in the thread
      </h2>
      <div className={styles.side}>
        <p className={styles.sideLabel}>On file since {day(analysis.file.opened_at)}</p>
        {finding.on_file ? (
          <>
            <p className={`${styles.number} num`}>{finding.on_file.display}</p>
            <p className={styles.party}>{finding.on_file.party_name}</p>
            <p className={styles.provenance}>Recorded by {analysis.file.officer} when the file was opened.</p>
          </>
        ) : (
          <p className={styles.party}>No {onFileKind} of this kind was recorded at opening.</p>
        )}
      </div>
      <div className={`${styles.side} ${styles.sideNew}`}>
        <div className={styles.headRow}>
          <div className={styles.headText}>
            <p className={styles.sideLabel}>In this thread since {when(finding.first_seen_at)}</p>
            <p className={`${styles.number} ${styles.numberNew} num`}>{finding.display}</p>
            <p className={styles.party}>
              Written in the {finding.first_seen_location}, sent by {finding.introduced_by}
            </p>
          </div>
          <div className={styles.stampSlot}>
            <Stamp kind={finding.kind} date={when(finding.first_seen_at)} />
          </div>
        </div>
        {finding.quote && <Quote quote={finding.quote} value={finding.raw_value} tone="new" />}
        {auth && (
          <p className={auth.genuine ? styles.authGenuine : styles.authBad}>{auth.text}</p>
        )}
      </div>
    </section>
  );
}

function OtherFindings({ findings, id }: { findings: Finding[]; id: string }) {
  if (findings.length === 0) {
    return null;
  }
  return (
    <section className={styles.others} aria-labelledby="others-title">
      <h2 id="others-title" className={styles.h2}>
        Also new in this thread
      </h2>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Detail</th>
            <th scope="col">In the thread</th>
            <th scope="col">On file</th>
            <th scope="col">First appeared</th>
            <th scope="col">Decision</th>
          </tr>
        </thead>
        <tbody>
          {findings.map((f) => (
            <tr key={f.key}>
              <th scope="row">{KIND_LABEL[f.kind]}</th>
              <td className={`num ${f.level === "hold" ? styles.cellNew : ""}`}>{f.display}</td>
              <td className="num">{f.on_file?.display ?? "None"}</td>
              <td>
                <Link href={`/files/${id}/thread#${encodeURIComponent(f.first_seen_message ?? "")}`}>
                  {when(f.first_seen_at)}, {CHANNEL_LABEL[f.channel] ?? f.channel}
                </Link>
              </td>
              <td>
                {f.level === "hold" && <span className={styles.levelHold}>Holds the wire</span>}
                {f.level === "review" && (
                  <span className={styles.levelReview}>
                    Needs a person{f.confidence !== null ? ` (model ${pct(f.confidence)} sure)` : ""}
                  </span>
                )}
                {f.level === "note" && <span className={styles.levelNote}>Noted, not payment</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function ClearSummary({ analysis }: { analysis: Analysis }) {
  const payment = analysis.ledger.contacts.filter((c) =>
    ["account_number", "routing_number"].includes(c.kind) && c.sightings > 0,
  );
  return (
    <section className={styles.clearSummary} aria-labelledby="clear-title">
      <h2 id="clear-title" className={styles.h2}>
        Every payment detail in this thread traces to the file
      </h2>
      <ul className={styles.traceList}>
        {payment.map((c) => (
          <li key={c.key}>
            <span className="num">{c.display}</span>
            <span>{KIND_LABEL[c.kind]}</span>
            <span>
              {STATUS_LABEL[c.status]}
              {c.verified_via ? ` via ${c.verified_via}` : ""}
            </span>
          </li>
        ))}
        {payment.length === 0 && <li>No bank details were mentioned in the thread.</li>}
      </ul>
    </section>
  );
}

function CostNote({ analysis }: { analysis: Analysis }) {
  const { cost } = analysis;
  if (cost.calls === 0) {
    return null;
  }
  return (
    <details className={styles.cost}>
      <summary>
        Reading this file took {cost.calls} model calls and {cost.tokens.toLocaleString("en-US")} tokens:{" "}
        <span className="num">${cost.usd.toFixed(4)}</span> at Google&apos;s paid list prices
      </summary>
      <table className={styles.costTable}>
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col">Calls</th>
            <th scope="col">Tokens in</th>
            <th scope="col">Tokens out</th>
            <th scope="col">Cost</th>
          </tr>
        </thead>
        <tbody>
          {cost.lines.map((l) => (
            <tr key={l.model} className="num">
              <th scope="row">{l.model}</th>
              <td>{l.calls}</td>
              <td>{l.input_tokens.toLocaleString("en-US")}</td>
              <td>{l.output_tokens.toLocaleString("en-US")}</td>
              <td>${l.usd.toFixed(4)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Only messages that introduce a new contact go to gemini-decision-2. Answers are cached by
        content hash, so re-reading an unchanged thread costs nothing
        {cost.cached_calls > 0 ? `; ${cost.cached_calls} of these answers came from that cache` : ""}.
      </p>
    </details>
  );
}

export default async function ReleasePage({ params }: PageProps<"/files/[id]">) {
  const { id } = await params;
  const { data } = await getFile(id);
  const analysis = data.analysis;
  if (!analysis) {
    return (
      <p className={styles.empty}>
        This file has no mail yet. Add the closing thread from the <Link href={`/files/${id}/thread`}>email thread</Link> tab
        and FirstSeen will trace every number in it.
      </p>
    );
  }
  const { verdict } = analysis;
  const holds = verdict.findings.filter((f) => f.level === "hold");
  const reviews = verdict.findings.filter((f) => f.level === "review");
  const lead = holds[0] ?? reviews[0];
  const rest = verdict.findings.filter((f) => f !== lead && f.level !== "note");
  const anchorPhones = analysis.file.anchors.filter((a) => a.kind === "phone");

  return (
    <div className={styles.page}>
      <p className={`${styles.headline} ${styles[verdict.status]}`}>{verdict.headline}</p>
      {lead ? <Comparison finding={lead} analysis={analysis} /> : <ClearSummary analysis={analysis} />}
      <ReleaseBar
        fileId={id}
        status={verdict.status}
        action={lead?.action ?? null}
        findings={verdict.findings.filter((f) => f.level !== "note")}
        anchorPhones={anchorPhones}
        officer={analysis.file.officer}
      />
      <OtherFindings findings={rest} id={id} />
      <CostNote analysis={analysis} />
      {analysis.warnings.length > 0 && (
        <section className={styles.warnings} aria-labelledby="warn-title">
          <h2 id="warn-title" className={styles.h2}>
            What could not be read automatically
          </h2>
          <ul>
            {analysis.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
