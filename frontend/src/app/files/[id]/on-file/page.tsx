import { getFile } from "@/lib/file-data";
import { KIND_LABEL, PARTY_LABEL, when } from "@/lib/format";
import styles from "./onfile.module.css";

export default async function OnFilePage({ params }: PageProps<"/files/[id]/on-file">) {
  const { id } = await params;
  const { data } = await getFile(id);
  const { file } = data;
  const parties = [...new Set(file.anchors.map((a) => a.party_name))];
  return (
    <div className={styles.page}>
      <p className={styles.lead}>
        These contacts were recorded when the file was opened on {when(file.opened_at)}, from
        sources independent of email. They are the anchor: anything in the thread that does not
        match them, or a call verified through them, is new.
      </p>
      <div className={styles.grid}>
        {parties.map((party) => {
          const rows = file.anchors.filter((a) => a.party_name === party);
          return (
            <section key={party} className={styles.party} aria-labelledby={`p-${party}`}>
              <h2 id={`p-${party}`} className={styles.partyName}>
                {party}
                <span className={styles.role}>{PARTY_LABEL[rows[0].party] ?? rows[0].party}</span>
              </h2>
              <dl className={styles.list}>
                {rows.map((a) => (
                  <div key={`${a.kind}-${a.value}`} className={styles.row}>
                    <dt>{KIND_LABEL[a.kind]}</dt>
                    <dd className="num">{a.value}</dd>
                  </div>
                ))}
              </dl>
            </section>
          );
        })}
      </div>

      <section aria-labelledby="ver-title">
        <h2 id="ver-title" className={styles.h2}>
          Verification calls recorded
        </h2>
        {file.verifications.length === 0 ? (
          <p className={styles.muted}>None yet. Record one from the wire release tab after calling a number on file.</p>
        ) : (
          <ul className={styles.calls}>
            {file.verifications.map((v) => (
              <li key={`${v.kind}-${v.value}-${v.at}`}>
                <span className="num">{KIND_LABEL[v.kind]} {v.value}</span> confirmed by calling{" "}
                <span className="num">{v.verified_via}</span>, {when(v.at)}, by {v.by}. {v.method}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="dom-title">
        <h2 id="dom-title" className={styles.h2}>
          Mail domains
        </h2>
        <p className={styles.muted}>
          Your office: {file.internal_domains.join(", ")}. Known parties: {file.known_domains.join(", ")}.
          Look-alikes of these are flagged in the thread.
        </p>
      </section>
    </div>
  );
}
