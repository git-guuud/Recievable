import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Receivable — Invoice Factoring",
  description: "AI-underwritten on-chain invoice financing",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{/* TODO: wrap with <Providers> once wired */}{children}</body>
    </html>
  );
}
