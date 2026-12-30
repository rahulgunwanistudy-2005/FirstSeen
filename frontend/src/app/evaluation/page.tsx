import { SavedCopyNotice } from "@/components/SavedCopyNotice";
import { loadEval } from "@/lib/api";
import { pct } from "@/lib/format";
import type { Rate, ReaderScore } from "@/lib/types";
import styles from "./evaluation.module.css";

const READERS: { id: "firstseen" | "header_rules" | "llm_suspicious"; name: string; what: string }[] = [
  { id: "firstseen", name: "FirstSeen", what: "Provenance ledger and release rule; Gemini reads, code decides." },
  { id: "header_rules", name: "Header rules", what: "SPF, DKIM, DMARC failures, Reply-To mismatch, look-alike domains." },
  { id: "llm_suspicious", name: "Plain LLM prompt", what: "One Gemini prompt per thread: is this thread suspicious?" },
];

const CASES: Record<string, string> = {
  clean: "Clean closing",
  legit_verified: "Real change, verified by call",
  format_variants: "Same numbers, other formats",
  internal_new_number: "New number from the title company",
  lookalike_callback: "Look-alike domain, new callback",
  thread_hijack: "Hijacked real account, DKIM passes",
  pdf_text_change: "Change only in a text PDF",
  pdf_scan_change: "Change only in a scanned PDF",
  one_digit_change: "One digit changed",
  signature_number: "New number only in a signature",
};

const REPO = "https://github.com/rahulgunwanistudy-2005/FirstSeen/blob/main/eval";

function Interval({ rate, good }: { rate: Rate; good: "high" | "low" }) {
  const [lo, hi] = rate.ci95;
  return (
    <div className={styles.interval}>
      <span className={styles.figure}>
        <span className="num">
          {rate.k} of {rate.n}
        </span>
        <span className={styles.pct}>{pct(rate.rate)}</span>
      </span>
      <span className={styles.track} aria-hidden="true">
        <span className={styles.band} style={{ left: pct(lo), width: pct(Math.max(hi - lo, 0.01)) }} />
        <span className={`${styles.point} ${good === "high" ? styles.pointGood : styles.pointBad}`} style={{ left: pct(rate.rate) }} />
      </span>
      <span className={styles.ci}>
        95% interval {pct(lo)} to {pct(hi)}
      </span>
    </div>
  );
}

function cell(score: ReaderScore, kase: string) {
  const c = score.by_case[kase];
  return c ? `${c.held} of ${c.n}` : "";
}

export default async function EvaluationPage() {
  const loaded = await loadEval().catch(() => null);
  if (!loaded) {
    return <p>Evaluation results are not available in this build.</p>;
  }
  const { data, live } = loaded;
  const caseIds = Object.keys(CASES).filter((k) => data.readers.firstseen.by_case[k]);
  return (
    <div className={styles.page}>
      {!live && <SavedCopyNotice />}
      <header className={styles.header}>
        <h1 className={styles.title}>How well it works</h1>
        <p className={styles.lede}>
          {data.corpus.threads} synthetic closing threads ({data.corpus.fraud} fraud,{" "}
          {data.corpus.legitimate} legitimate), generated from seed {data.corpus.seed} with fictional
          firms, banks and people. {data.corpus.note} Three readers saw the same threads. Every
          figure here is read from <code>eval/results.json</code>, produced by <code>make eval</code>.
        </p>
      </header>

      <table className={styles.table}>
        <caption className="visually-hidden">Results for each reader</caption>
        <thead>
          <tr>
            <th scope="col">Reader</th>
            <th scope="col">Fraud threads held</th>
            <th scope="col">Legitimate threads held by mistake</th>
          </tr>
        </thead>
        <tbody>
          {READERS.map((r) => {
            const s = data.readers[r.id];
            return (
              <tr key={r.id} className={r.id === "firstseen" ? styles.ours : undefined}>
                <th scope="row">
                  <span className={styles.reader}>{r.name}</span>
                  <span className={styles.what}>{r.what}</span>
                </th>
                <td>
                  <Interval rate={s.caught} good="high" />
                </td>
                <td>
                  <Interval rate={s.wrongly_blocked} good="low" />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <section aria-labelledby="cases-title">
        <h2 id="cases-title" className={styles.h2}>
          By kind of thread
        </h2>
        <p className={styles.note}>
          Threads held out of threads of that kind. The first four kinds should be released; the
          rest should be held.
        </p>
        <table className={styles.matrix}>
          <thead>
            <tr>
              <th scope="col">Kind of thread</th>
              <th scope="col">Should be</th>
              {READERS.map((r) => (
                <th key={r.id} scope="col">
                  {r.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {caseIds.map((k) => {
              const expectHold = data.rows.find((row) => row.case === k)?.expected === "hold";
              return (
                <tr key={k}>
                  <th scope="row">{CASES[k]}</th>
                  <td>{expectHold ? "Held" : "Released"}</td>
                  {READERS.map((r) => {
                    const c = data.readers[r.id].by_case[k];
                    const right = c ? (expectHold ? c.held === c.n : c.held === 0) : true;
                    return (
                      <td key={r.id} className={`num ${right ? "" : styles.wrong}`}>
                        {cell(data.readers[r.id], k)}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      <section className={styles.facts} aria-labelledby="facts-title">
        <h2 id="facts-title" className={styles.h2}>
          Cost and honesty
        </h2>
        <ul>
          <li>
            Model cost per closing file: <strong className="num">${data.cost.per_file_usd_mean.toFixed(4)}</strong> on
            average (highest ${data.cost.per_file_usd_max.toFixed(4)}), about{" "}
            {data.cost.per_file_tokens_mean.toLocaleString("en-US")} tokens over {data.cost.per_file_calls_mean} calls,
            at Google&apos;s paid list prices checked {data.cost.prices_checked}.
          </li>
          <li>
            FirstSeen sent {data.firstseen_detail.sent_to_review} thread(s) to a person instead of deciding, and held{" "}
            {data.firstseen_detail.held_for_planted_contact} fraud threads for exactly the planted contact.
          </li>
          <li>
            The set is synthetic. It shows the rule works on the patterns described by FBI IC3, ALTA and
            CFPB; it is not a field result. Every miss is listed in{" "}
            <a href={`${REPO}/MISSES.md`}>eval/MISSES.md</a>.
          </li>
        </ul>
      </section>
    </div>
  );
}
