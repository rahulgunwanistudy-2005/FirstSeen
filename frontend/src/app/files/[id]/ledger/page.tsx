import { getFile } from "@/lib/file-data";
import { CHANNEL_LABEL, KIND_LABEL, STATUS_LABEL, shortHash, when } from "@/lib/format";
import type { LedgerEvent } from "@/lib/types";
import styles from "./ledger.module.css";

const EVENT_LABEL: Record<LedgerEvent["type"], string> = {
  anchor_recorded: "Recorded at file opening",
  first_seen: "First appeared",
  seen_again: "Seen again",
  verified_out_of_band: "Verified by phone",
  verification_rejected: "Verification rejected",
};

const HISTORY_LABEL: Record<string, string> = {
  new: "First record of this file.",
  unchanged: "Matches the stored record exactly.",
  appended: "Stored history intact; new events added after it.",
  rewritten:
    "An earlier event changed or moved since the last check, for example a message dated before others was added later.",
};

export default async function LedgerPage({ params }: PageProps<"/files/[id]/ledger">) {
  const { id } = await params;
  const { data } = await getFile(id);
  const analysis = data.analysis;
  if (!analysis) {
    return <p>No provenance yet: this file has no mail.</p>;
  }
  const { ledger } = analysis;
  const firstSeqByKey = new Map(ledger.contacts.map((c) => [c.key, c.first_seq]));
  return (
    <div className={styles.page}>
      <section className={styles.chain} aria-labelledby="chain-title">
        <h2 id="chain-title" className={styles.chainTitle}>
          {ledger.chain_ok ? "Hash chain verified" : "Hash chain failed its check"}
        </h2>
        <p>
          {ledger.events.length} events, each sealed with SHA-256 over the one before it. Head{" "}
          <code title={ledger.head}>{shortHash(ledger.head)}</code>. {HISTORY_LABEL[ledger.history] ?? ""}
        </p>
      </section>

      <ol className={styles.timeline} aria-label="Provenance events, oldest first">
        {ledger.events.map((e) => {
          const isFirst = firstSeqByKey.get(e.key) === e.seq;
          const contact = ledger.contacts.find((c) => c.key === e.key);
          return (
            <li
              key={e.seq}
              id={isFirst ? e.key : undefined}
              className={`${styles.event} ${styles[e.type]} ${contact?.status === "new_to_file" && e.type === "first_seen" ? styles.isNew : ""}`}
            >
              <span className={`${styles.seq} num`}>{e.seq}</span>
              <div className={styles.eventBody}>
                <p className={styles.eventHead}>
                  <span className={styles.eventType}>{EVENT_LABEL[e.type]}</span>
                  <span className={`${styles.value} num`}>{e.display}</span>
                  <span className={styles.kind}>{KIND_LABEL[e.kind]}</span>
                  {isFirst && contact && <span className={styles.status}>{STATUS_LABEL[contact.status]}</span>}
                </p>
                <p className={styles.meta}>
                  <time dateTime={e.at}>{when(e.at)}</time>, {CHANNEL_LABEL[e.channel] ?? e.channel}
                  {e.location && e.channel !== "file_opening" ? ` (${e.location})` : ""}, from {e.actor}
                </p>
                {e.type === "first_seen" && e.quote && <p className={styles.quote}>{e.quote}</p>}
                {e.note && e.type !== "first_seen" && <p className={styles.note}>{e.note}</p>}
                <p className={styles.hash}>
                  <code title={`hash ${e.hash}\nprevious ${e.prev_hash}`}>{shortHash(e.hash)}</code>
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
