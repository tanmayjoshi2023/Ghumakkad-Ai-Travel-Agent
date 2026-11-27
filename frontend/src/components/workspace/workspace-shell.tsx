"use client";

import { AuthProvider, useAuth } from "@/components/auth/auth-provider";
import { SiteShell } from "@/components/layout/site-shell";

function WorkspaceContent({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  return <SiteShell user={user}>{children}</SiteShell>;
}

export function WorkspaceShell({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <WorkspaceContent>{children}</WorkspaceContent>
    </AuthProvider>
  );
}
