import styles from "./Stamp.module.css";

export function Stamp({ kind, date }: { kind: string; date: string }) {
  const order = kind === "phone" ? "Do not call" : "Do not wire";
  return (
    <div className={styles.stamp} role="img" aria-label={`First appeared in this email. ${order}.`}>
      <svg className={styles.grain} aria-hidden="true" focusable="false">
        <filter id="stamp-grain">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="7" />
          <feColorMatrix values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 -2.2 1.35" />
        </filter>
        <rect width="100%" height="100%" filter="url(#stamp-grain)" />
      </svg>
      <span className={styles.line}>First appeared</span>
      <span className={styles.line}>in this email</span>
      <span className={styles.order}>{order}</span>
      <span className={styles.date}>{date}</span>
    </div>
  );
}
