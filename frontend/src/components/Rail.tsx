import Link from "next/link";
import { loadFiles } from "@/lib/api";
import { StatusMark } from "./StatusMark";
import { RailLink } from "./RailLink";
import styles from "./Rail.module.css";

function Brand() {
  return (
    <Link href="/" className={styles.brand}>
      <span className={styles.mark} aria-hidden="true" />
      <span>
        <span className={styles.name}>FirstSeen</span>
        <span className={styles.firm}>Cedarline Title &amp; Escrow</span>
      </span>
    </Link>
  );
}

export function RailPlaceholder() {
  return (
    <nav className={styles.rail} aria-label="Closing files">
      <Brand />
      <p className={styles.empty}>Loading open files…</p>
    </nav>
  );
}

export async function Rail() {
  const { data: files } = await loadFiles().catch(() => ({ data: [], live: false }));
  return (
    <nav className={styles.rail} aria-label="Closing files">
      <Brand />

      <ul className={styles.primary}>
        <li>
          <RailLink href="/review">Review queue</RailLink>
        </li>
        <li>
          <RailLink href="/evaluation">How well it works</RailLink>
        </li>
      </ul>

      <h2 className={styles.heading} id="open-files">
        Open files
      </h2>
      {files.length === 0 ? (
        <p className={styles.empty}>No files yet. The server may still be starting.</p>
      ) : (
        <ul className={styles.files} aria-labelledby="open-files">
          {files.map((f) => (
            <li key={f.file_id}>
              <RailLink href={`/files/${f.file_id}`} match="prefix">
                <span className={styles.address}>{f.property_address.split(",")[0]}</span>
                <span className={styles.meta}>
                  <span className="num">{f.file_id}</span>
                  {f.status ? <StatusMark status={f.status} compact /> : <span>Not read yet</span>}
                </span>
              </RailLink>
            </li>
          ))}
        </ul>
      )}
    </nav>
  );
}
