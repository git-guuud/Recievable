import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Receivable — LP Dashboard",
  description: "Capital pool analytics and model performance",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{/* TODO: wrap with <Providers> once wired */}{children}</body>
    </html>
  );
}
