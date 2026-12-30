import styles from "./SavedCopyNotice.module.css";

export function SavedCopyNotice() {
  return (
    <p className={styles.notice} role="status">
      The live server is starting up, so this is a saved copy of the demo file. Actions such as
      recording a verification call will work once it answers; reload in a minute.
    </p>
  );
}
