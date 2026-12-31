import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import PilotHome from '@/pages/PilotHome';
const state = vi.hoisted(() => ({ auth: { role: 'admin', isDemo: false }, setup: { scope: 'one', enabled: true, isLoading: false, isFetching: false, isError: false, hasProperties: false, refetch: vi.fn() }, read: vi.fn() }));
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => state.auth }));
vi.mock('@/hooks/usePilotSetup', () => ({ usePilotSetup: () => { state.read(); return state.setup; } }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock('@/pages/PilotOnboarding', () => ({ PilotOnboardingView: () => <h1>Guided setup</h1> }));
vi.mock('@/pages/PropertyReview', () => ({ ReviewProperties: () => <h1>Property review</h1> }));
vi.mock('@/pages/Dashboard', () => ({ default: () => <h1>Legacy demo</h1> }));
function mount() { return render(<MemoryRouter initialEntries={['/']}><PilotHome /></MemoryRouter>); }
afterEach(cleanup);
beforeEach(() => { state.auth = { role: 'admin', isDemo: false }; Object.assign(state.setup, { enabled: true, isLoading: false, isFetching: false, isError: false, hasProperties: false }); state.read.mockClear(); });
it('starts a writable empty workspace in guided setup and an imported one in review', () => { const view = mount(); expect(screen.getByRole('heading', { name: 'Guided setup' })).toBeInTheDocument(); state.setup.hasProperties = true; view.rerender(<MemoryRouter><PilotHome /></MemoryRouter>); expect(screen.getByRole('heading', { name: 'Property review' })).toBeInTheDocument(); });
it('does not trust cached setup during a refresh or a failed request', () => { state.setup.hasProperties = true; state.setup.isFetching = true; const view = mount(); expect(screen.getByRole('status')).toHaveTextContent('Loading'); expect(screen.queryByRole('heading', { name: 'Property review' })).not.toBeInTheDocument(); state.setup.isFetching = false; state.setup.isError = true; view.rerender(<MemoryRouter><PilotHome /></MemoryRouter>); expect(screen.getByRole('alert')).toHaveTextContent('Could not confirm'); expect(screen.getByRole('button', { name: 'Retry workspace setup' })).toBeInTheDocument(); });
it('does not force a viewer through writable setup', () => { state.auth.role = 'viewer'; mount(); expect(screen.getByRole('heading', { name: 'Property review' })).toBeInTheDocument(); expect(state.read).not.toHaveBeenCalled(); });
it('preserves the demo destination and requests no private setup', () => { state.auth.isDemo = true; mount(); expect(screen.getByRole('heading', { name: 'Legacy demo' })).toBeInTheDocument(); expect(state.read).not.toHaveBeenCalled(); });
