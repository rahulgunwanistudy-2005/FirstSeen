import Link from "next/link";
import { ReviewActions } from "@/components/ReviewActions";
import { SavedCopyNotice } from "@/components/SavedCopyNotice";
import { loadReviewQueue } from "@/lib/api";
import { KIND_LABEL, pct, when } from "@/lib/format";
import styles from "./review.module.css";

export default async function ReviewPage() {
  const { data: items, live } = await loadReviewQueue().catch(() => ({ data: [], live: false }));
  return (
    <div className={styles.page}>
      {!live && <SavedCopyNotice />}
      <header>
        <h1 className={styles.title}>Review queue</h1>
        <p className={styles.lede}>
          New numbers the model could not place with confidence. Account and routing numbers
          never land here: any new one holds the wire outright. These are phone numbers where
          gemini-decision-2 was unsure whether the email uses them for payment. Least certain
          first.
        </p>
      </header>
      {items.length === 0 ? (
        <p className={styles.empty}>Nothing waiting. Every new number has been placed automatically or by a person.</p>
      ) : (
        <ul className={styles.list}>
          {items.map((item) => (
            <li key={`${item.file_id}-${item.key}`} className={styles.item}>
              <div className={styles.head}>
                <p className={styles.value}>
                  <span className="num">{item.display}</span>
                  <span className={styles.kind}>{KIND_LABEL[item.kind]}</span>
                </p>
                {item.confidence !== null && (
                  <p className={styles.confidence}>
                    <span className={styles.meter} aria-hidden="true">
                      <span style={{ width: pct(item.confidence) }} />
                    </span>
                    Model {pct(item.confidence)} sure
                  </p>
                )}
              </div>
              <p>
                <Link href={`/files/${item.file_id}`}>{item.property_address.split(",")[0]}</Link>, file{" "}
                <span className="num">{item.file_id}</span>. First appeared {when(item.first_seen_at)} in the
                email from {item.introduced_by}.
              </p>
              {item.quote && <blockquote className={styles.quote}>{item.quote}</blockquote>}
              <p className={styles.why}>
                Why it is here: the decision model gave a low-confidence answer to whether this
                email asks you to contact the number about payment, so FirstSeen will not decide alone.
              </p>
              {live && <ReviewActions fileId={item.file_id} itemKey={item.key} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
