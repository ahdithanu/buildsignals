import { Link } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { useAuth } from '@/contexts/AuthContext';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';

const research = [
  ['Signals', '/signals'], ['Planning', '/planning'], ['Brands', '/brand-expansion'],
  ['Map', '/map'], ['Coverage', '/coverage'], ['Permit review', '/permit-review'],
  ['Acquisition radar', '/acquisition-radar'], ['Knowledge graph', '/graph'],
];
const deals = [['Deal Inbox', '/inbox'], ['Underwriting', '/underwriting'], ['Memo Generator', '/memo'], ['Pipeline', '/pipeline']];
const workspace = [['Setup guide', '/onboarding'], ['Buying criteria', '/property-buy-box'], ['Import properties', '/property-intake'], ['Team', '/team'], ['Audit log', '/audit'], ['Settings', '/settings']];

export function WorkspaceToolsMenu() {
  const { role, isInternalOperator } = useAuth();
  return <DropdownMenu>
    <DropdownMenuTrigger className="flex min-h-11 items-center gap-1 px-2 text-xs font-medium hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
      More tools <ChevronDown aria-hidden="true" className="h-3 w-3" />
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" className="max-h-[70vh] w-56 overflow-y-auto border-2 border-foreground">
      <DropdownMenuLabel>Workspace</DropdownMenuLabel>
      {workspace.map(([label, to]) => <DropdownMenuItem key={to} asChild><Link to={to}>{label}</Link></DropdownMenuItem>)}
      <DropdownMenuSeparator /><DropdownMenuLabel>Research tools</DropdownMenuLabel>
      {research.map(([label, to]) => <DropdownMenuItem key={to} asChild><Link to={to}>{label}</Link></DropdownMenuItem>)}
      <DropdownMenuSeparator /><DropdownMenuLabel>Deal tools</DropdownMenuLabel>
      {deals.map(([label, to]) => <DropdownMenuItem key={to} asChild><Link to={to}>{label}</Link></DropdownMenuItem>)}
      {role === 'admin' && <><DropdownMenuSeparator /><DropdownMenuItem asChild><Link to="/admin/evals">AI Evaluations</Link></DropdownMenuItem><DropdownMenuItem asChild><Link to="/admin/prompts">Prompt registry</Link></DropdownMenuItem></>}
      {isInternalOperator === true && <><DropdownMenuSeparator /><DropdownMenuItem asChild><Link to="/source-health">Operations · Source health</Link></DropdownMenuItem><DropdownMenuItem asChild><Link to="/admin/observability">Observability</Link></DropdownMenuItem></>}
    </DropdownMenuContent>
  </DropdownMenu>;
}
