// Layout for the (app) route group: every logged-in page is wrapped in AppShell.
// A folder name in parentheses groups routes without adding to the URL (/dashboard,
// not /app/dashboard).

import { AppShell } from "@/components/AppShell";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
