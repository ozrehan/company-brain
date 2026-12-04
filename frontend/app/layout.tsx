import type { Metadata } from "next";
import "./globals.css";
import Sidebar from "@/components/Sidebar";
import Topbar from "@/components/Topbar";

export const metadata: Metadata = {
  title: "Company Brain — AI Operating System",
  description: "Autonomous Enterprise Company Brain: understand, remember, and operate your company.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="flex min-h-screen">
          <Sidebar />
          <div className="flex-1 min-w-0 flex flex-col">
            <Topbar />
            <main className="p-6 max-w-5xl w-full mx-auto">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
