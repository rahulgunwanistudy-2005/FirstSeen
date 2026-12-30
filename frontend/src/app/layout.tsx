import type { Metadata } from "next";
import { Suspense } from "react";
import { Public_Sans, Source_Serif_4 } from "next/font/google";
import { Rail, RailPlaceholder } from "@/components/Rail";
import "./globals.css";
import styles from "./layout.module.css";

const sans = Public_Sans({ variable: "--font-sans", subsets: ["latin"], display: "swap" });
const serif = Source_Serif_4({ variable: "--font-serif", subsets: ["latin"], display: "swap" });

export const metadata: Metadata = {
  title: "FirstSeen: never call the number the fraudster gave you",
  description:
    "For escrow officers: traces every phone number and account in a closing thread to where it first appeared, and holds the wire when a payment contact is new to the file.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${sans.variable} ${serif.variable}`}>
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <div className={styles.shell}>
          <Suspense fallback={<RailPlaceholder />}>
            <Rail />
          </Suspense>
          <main id="main" className={styles.main} tabIndex={-1}>
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
