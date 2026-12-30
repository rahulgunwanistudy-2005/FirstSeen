import Link from "next/link";
import { AddMail } from "@/components/AddMail";
import { getFile } from "@/lib/file-data";
import { STATUS_LABEL, pct, when } from "@/lib/format";
import type { Highlight, Segment, ThreadMessage } from "@/lib/types";
import styles from "./thread.module.css";

const QUESTIONS: Record<string, string> = {
  changes_payment: "Changes payment details",
  asks_contact: "Asks you to contact a number in it",
  urgency: "Pushes urgency or secrecy",
  payment_related: "About closing funds",
};

function markClass(h: Highlight): string {
  if (h.level === "hold") return styles.markHold;
  if (h.level === "review") return styles.markReview;
  if (h.status === "new_to_file") return styles.markNote;
  return styles.markKnown;
}

function describe(h: Highlight): string {
  const status = h.status === "unknown" ? "" : STATUS_LABEL[h.status];
  if (h.level === "hold") return `${status}. Holds the wire.`;
  if (h.level === "review") return `${status}. Waiting for review.`;
  return status;
}

function Marked({ segment, fileId }: { segment: Segment; fileId: string }) {
  const parts: React.ReactNode[] = [];
  let cursor = 0;
  segment.highlights.forEach((h, i) => {
    if (h.start < cursor) return;
    parts.push(segment.text.slice(cursor, h.start));
    parts.push(
      <Link
        key={`${h.key}-${i}`}
        href={`/files/${fileId}/ledger#${encodeURIComponent(h.key)}`}
        className={`${styles.mark} ${markClass(h)}`}
        title={describe(h)}
      >
        {segment.text.slice(h.start, h.end)}
        <span className="visually-hidden"> ({describe(h)})</span>
      </Link>,
    );
    cursor = h.end;
  });
  parts.push(segment.text.slice(cursor));
  return <div className={styles.text}>{parts}</div>;
}

function SegmentBlock({ segment, fileId }: { segment: Segment; fileId: string }) {
  if (segment.channel === "email_quoted") {
    return (
      <details className={styles.quoted}>
        <summary>Quoted history ({segment.highlights.length} numbers, none counted as new unless unseen before)</summary>
        <Marked segment={segment} fileId={fileId} />
      </details>
    );
  }
  const scanned = segment.channel === "attachment_scan";
  const confidences = Object.values(segment.scan_confidence);
  return (
    <section className={segment.channel === "email_body" ? styles.body : styles.attachment}>
      {segment.channel !== "email_body" && (
        <p className={styles.attachmentLabel}>
          {segment.location}
          {scanned
            ? `: scanned page, read by Gemini${
                confidences.length
                  ? `; gemini-decision-2 confirmed each number against the image (lowest ${pct(Math.min(...confidences))})`
                  : ""
              }`
            : ": text PDF"}
        </p>
      )}
      <Marked segment={segment} fileId={fileId} />
    </section>
  );
}

function MessageCard({ message, fileId }: { message: ThreadMessage; fileId: string }) {
  const { spf, dkim, dmarc } = message.auth;
  const decisions = message.decisions ? Object.entries(message.decisions) : [];
  return (
    <article id={message.message_id} className={styles.message} aria-label={`Email from ${message.sender_name}`}>
      <header className={styles.messageHeader}>
        <div>
          <p className={styles.sender}>
            {message.sender_name} <span className={styles.address}>&lt;{message.sender_address}&gt;</span>
          </p>
          <p className={styles.subject}>{message.subject}</p>
        </div>
        <time className={styles.time} dateTime={message.date}>
          {when(message.date)}
        </time>
      </header>
      <p className={styles.auth}>
        SPF {spf}, DKIM {dkim}, DMARC {dmarc}
        {message.reply_to && <>. Replies go to {message.reply_to}</>}
      </p>
      {message.header_findings.length > 0 && (
        <ul className={styles.signals}>
          {message.header_findings.map((h) => (
            <li key={h.signal}>{h.detail}</li>
          ))}
        </ul>
      )}
      {message.segments.map((s) => (
        <SegmentBlock key={s.segment_id} segment={s} fileId={fileId} />
      ))}
      {decisions.length > 0 && (
        <dl className={styles.decisions}>
          <dt>Questions asked of gemini-decision-2 about this email</dt>
          {decisions.map(([q, a]) => (
            <dd key={q}>
              <span>{QUESTIONS[q] ?? q}</span>
              <span className="num">
                {pct(a.probability)} yes, {pct(a.confidence)} sure
              </span>
            </dd>
          ))}
        </dl>
      )}
    </article>
  );
}

export default async function ThreadPage({ params }: PageProps<"/files/[id]/thread">) {
  const { id } = await params;
  const { data, live } = await getFile(id);
  const messages = data.analysis?.messages ?? [];
  return (
    <div className={styles.page}>
      <div className={styles.intro}>
        <p>
          Every phone, account and routing number is marked where it appears. Blue is on file or
          verified; red holds the wire; amber waits for a person. Select a number to see its
          provenance.
        </p>
        {live && <AddMail fileId={id} />}
      </div>
      {messages.length === 0 ? (
        <p className={styles.empty}>No mail in this file yet. Add the thread above.</p>
      ) : (
        messages.map((m) => <MessageCard key={m.message_id} message={m} fileId={id} />)
      )}
    </div>
  );
}
