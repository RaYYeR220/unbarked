import type { Metadata, Viewport } from "next";
import { Archivo, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const archivo = Archivo({
  variable: "--font-archivo",
  subsets: ["latin"],
  axes: ["wdth"],
  display: "swap",
});

const jetbrains = JetBrains_Mono({
  variable: "--font-jetbrains",
  subsets: ["latin"],
  display: "swap",
});

const title = "Unbarked: find the authorization check that isn't there";
const description =
  "Unbarked reads your whole backend in one long-context request to SubQ Savant, then forks auditors that each inherit all of it. Every route is judged against its siblings.";

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3100"),
  title: { default: title, template: "%s · Unbarked" },
  description,
  openGraph: { title, description, type: "website", siteName: "Unbarked" },
  twitter: { card: "summary_large_image", title, description },
};

export const viewport: Viewport = {
  themeColor: "#0a0b0d",
  colorScheme: "dark",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" data-scroll-behavior="smooth" className={`${archivo.variable} ${jetbrains.variable}`}>
      <body className="min-h-svh">{children}</body>
    </html>
  );
}
