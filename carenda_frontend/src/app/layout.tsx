import type { Metadata, Viewport } from "next";
import Script from "next/script";
import "./globals.css";
import { TelegramChrome } from "@/components/TelegramChrome";
import { DialogA11y } from "@/components/DialogA11y";
import { ToastHost } from "@/components/ui/Toast";
import { LOOK_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = {
  title: "Carenda: mashina ijarasi hisobi",
  description: "Mashina ijarasi shartnomalari va to'lovlari",
  icons: {
    icon: "/icon.png",
    apple: "/icon.png",
  },
};

export const viewport: Viewport = {
  colorScheme: "light dark",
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
    <html lang="uz" className="h-full antialiased" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: LOOK_SCRIPT }} />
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
        <ToastHost />
      </body>
    </html>
  );
}
