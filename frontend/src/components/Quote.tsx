import styles from "./Quote.module.css";

function digitsOf(text: string): string {
  return text.replace(/\D/g, "");
}

// Marks the value inside its verbatim source quote. Numbers may be written with
// different separators in the quote, so they are matched digit by digit.
export function Quote({ quote, value, tone }: { quote: string; value: string; tone: "new" | "known" }) {
  let start = quote.indexOf(value);
  let end = start + value.length;
  if (start < 0) {
    const d = digitsOf(value);
    if (d) {
      const pattern = new RegExp(d.split("").join("\\D{0,3}"));
      const match = pattern.exec(quote);
      if (match) {
        start = match.index;
        end = start + match[0].length;
      }
    }
  }
  return (
    <blockquote className={styles.quote}>
      {start < 0 ? (
        quote
      ) : (
        <>
          {quote.slice(0, start)}
          <mark className={tone === "new" ? styles.new : styles.known}>{quote.slice(start, end)}</mark>
          {quote.slice(end)}
        </>
      )}
    </blockquote>
  );
}
