import { ClipboardList, Bookmark } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
const items = [
  { label: 'Review Properties', url: '/review-properties', icon: ClipboardList },
  { label: 'Saved Shortlist', url: '/shortlist', icon: Bookmark },
];
export function MobileBottomNav() {
  const { pathname } = useLocation();
  return <nav className="fixed inset-x-0 bottom-0 z-50 border-t-2 border-foreground bg-card md:hidden" aria-label="Mobile navigation">
    <div className="grid min-h-14 grid-cols-2">{items.map(item => {
      const active = pathname === item.url || (item.url === '/review-properties' && ['/', '/property-review'].includes(pathname));
      return <Link key={item.url} to={item.url} aria-current={active ? 'page' : undefined}
        className={`flex min-h-14 items-center justify-center gap-2 border-r border-border px-2 text-xs font-medium last:border-r-0 ${active ? 'bg-foreground text-background' : 'text-muted-foreground'}`}>
        <item.icon aria-hidden="true" className="h-4 w-4" /><span>{item.label}</span></Link>;
    })}</div>
  </nav>;
}
