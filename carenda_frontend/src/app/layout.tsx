import type { Metadata, Viewport } from "next";
import Script from "next/script";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { TelegramChrome } from "@/components/TelegramChrome";
import { DialogA11y } from "@/components/DialogA11y";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

// Mono is only used for numbers/codes on a few screens: don't preload it on every
// page (saves ~23 KB from the critical path); it swaps in when first needed.
const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
  preload: false,
});

export const metadata: Metadata = {
  title: "Carenda — Avtomobil arendasi boshqaruv tizimi",
  description: "Avtomobil arendasi va to'lovlar monitoringi tizimi",
  icons: {
    icon: "/icon.png",
    apple: "/icon.png",
  },
};

export const viewport: Viewport = {
  themeColor: "#f8fafc",
  colorScheme: "light",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="uz"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <head>
        <Script
          src="https://telegram.org/js/telegram-web-app.js"
          strategy="beforeInteractive"
        />
      </head>
      {/* --safe-top: every page starts below Telegram's own buttons in fullscreen */}
      <body className="min-h-full flex flex-col pt-[var(--safe-top)]" suppressHydrationWarning>
        <TelegramChrome />
        <DialogA11y />
        {children}
      </body>
    </html>
  );
}
