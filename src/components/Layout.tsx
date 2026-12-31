import { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { CircleUserRound } from "lucide-react";
import { BuildSignalsLogo } from "@/components/BuildSignalsLogo";
import { MobileBottomNav } from "@/components/MobileBottomNav";
import { useAuth } from "@/contexts/AuthContext";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { WorkspaceToolsMenu } from "@/components/WorkspaceToolsMenu";
import { cn } from "@/lib/utils";

interface LayoutProps {
  children: ReactNode;
}

const primaryNavigation = [
  { label: "Review Properties", href: "/review-properties" },
  { label: "Saved Shortlist", href: "/shortlist" },
];

export function Layout({ children }: LayoutProps) {
  const { user, role, logout, isDemo, isInternalOperator } = useAuth();
  const location = useLocation();

  if (isDemo) {
    return <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-40 border-b-2 border-foreground bg-card px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <BuildSignalsLogo compact />
          <Link to="/login" onClick={() => void logout()} className="text-sm font-semibold underline">Back to sign in</Link>
        </div>
        <p role="status" className="mt-3 text-sm">You're viewing a read-only demo with historical Columbus data.</p>
      </header>
      <main>{children}</main>
    </div>;
  }

  return (
    <div className="flex min-h-screen w-full flex-col bg-background text-foreground">
      <header className="sticky top-0 z-40 flex min-h-14 shrink-0 items-center border-b-2 border-foreground bg-card px-3 md:px-5">
        <BuildSignalsLogo compact />

        <nav className="ml-6 hidden min-h-14 items-stretch md:flex" aria-label="Primary navigation">
          {primaryNavigation.map((item) => {
            const active = location.pathname === item.href || (item.href === "/review-properties" && ["/", "/property-review"].includes(location.pathname));
            return (
              <Link
                key={item.href}
                to={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center border-x border-transparent px-3 text-[11px] font-semibold transition-colors hover:bg-secondary",
                  active && "bg-foreground text-background hover:bg-foreground",
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="ml-auto flex min-w-0 items-center gap-2 md:gap-3">
          <WorkspaceToolsMenu />
          <DropdownMenu>
            <DropdownMenuTrigger
              aria-label="Account menu"
              className="flex min-h-11 min-w-11 items-center justify-center gap-2 px-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <CircleUserRound className="h-4 w-4" />
              <span className="hidden max-w-28 truncate text-[10px] font-medium 2xl:block">{user?.full_name || "Account"}</span>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-48 rounded-none border-2 border-foreground">
              <DropdownMenuLabel>
                <span className="block text-xs">{user?.full_name || "BuildSignals"}</span>
                <span className="block text-[10px] font-normal capitalize text-muted-foreground">{role || "member"}</span>
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem asChild><Link to="/account">Account</Link></DropdownMenuItem>
              <DropdownMenuItem asChild><Link to="/coverage">Coverage</Link></DropdownMenuItem>
              {isInternalOperator === true && <DropdownMenuItem asChild><Link to="/source-health">Operations</Link></DropdownMenuItem>}
              {role === "admin" && <DropdownMenuItem asChild><Link to="/admin/evals">AI Evaluations</Link></DropdownMenuItem>}
              {role === "admin" && <DropdownMenuItem asChild><Link to="/admin/prompts">Prompt registry</Link></DropdownMenuItem>}
              <DropdownMenuItem onSelect={() => void logout()}>Sign out</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </header>

      <main className="min-h-0 flex-1 overflow-auto pb-16 md:pb-0">
        {['/property-buy-box', '/property-intake'].includes(location.pathname) && <aside aria-label="Setup guide" className="flex flex-wrap items-center justify-between gap-2 border-b bg-secondary px-4 py-3 text-sm">
          <p>{location.pathname === '/property-buy-box' ? 'Step 2 of 4 · Save your buying criteria below.' : 'Step 3 of 4 · Preview and import your property list below.'}</p>
          <Link to="/onboarding" className="min-h-11 inline-flex items-center rounded border border-foreground px-3 font-medium underline">Continue setup</Link>
        </aside>}
        {children}
      </main>
      <MobileBottomNav />
    </div>
  );
}
