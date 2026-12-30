import { WIRE_LABEL } from "@/lib/format";
import type { WireStatus } from "@/lib/types";
import styles from "./StatusMark.module.css";

// Status is never colour alone: each state has its own shape and its words.
export function StatusMark({ status, compact = false }: { status: WireStatus; compact?: boolean }) {
  return (
    <span className={`${styles.mark} ${styles[status]} ${compact ? styles.compact : ""}`}>
      <span className={styles.glyph} aria-hidden="true" />
      {WIRE_LABEL[status]}
    </span>
  );
}
