import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,it,expect,vi} from 'vitest';
import CommercialRadar from '@/pages/CommercialRadar';
import {apiClient} from '@/api/client';
vi.mock('@/components/Layout',()=>({Layout:({children}:{children:React.ReactNode})=><>{children}</>}));
vi.mock('@/components/GeographicMap',()=>({default:()=> <div>Map fixture</div>}));
vi.mock('@/api/client',()=>({apiClient:{get:vi.fn()}}));
const event={id:'event',company_name:'Starbucks',company_id:'brand',event_type:'building_permit',development_status:null,verification_status:'unverified',confidence:.8,address:null,latitude:null,longitude:null,source_url:'javascript:alert(1)',observed_at:null,description:null,limitations:['Not an opening.'],revisions:[]};
beforeEach(()=>{vi.resetAllMocks();vi.mocked(apiClient.get).mockImplementation(async path=>path.endsWith('/companies')?[{id:'brand',name:'Starbucks'}]:path==='/commercial-events'?{items:[event],has_more:false,predictive_status:'unvalidated'}:event);});
function setup(){render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CommercialRadar/></QueryClientProvider>);}
it('keeps unknowns explicit and refuses unsafe evidence links',async()=>{setup();fireEvent.click(await screen.findByRole('button',{name:'Starbucks — Address unknown'}));expect(await screen.findByText('Source URL unavailable')).toBeInTheDocument();expect(screen.getByText(/Opening date and investment value: unknown/)).toBeInTheDocument();expect(screen.queryByRole('link',{name:'Source evidence'})).not.toBeInTheDocument();expect(screen.getByText('No coordinates available on this page.')).toBeInTheDocument();});
it('sends company filters to the bounded API',async()=>{setup();await screen.findByRole('option',{name:'Starbucks'});fireEvent.change(screen.getByLabelText('Company'),{target:{value:'brand'}});await waitFor(()=>expect(apiClient.get).toHaveBeenCalledWith('/commercial-events',expect.objectContaining({brand_id:'brand',limit:100,offset:0})));});
it('does not send an invalid confidence filter',async()=>{setup();await screen.findByRole('button',{name:'Starbucks — Address unknown'});fireEvent.change(screen.getByLabelText('Minimum match confidence'),{target:{value:'2'}});expect(await screen.findByRole('alert')).toHaveTextContent('Enter confidence between zero and one.');expect(vi.mocked(apiClient.get).mock.calls.filter(([,params])=>params?.min_confidence===2)).toHaveLength(0);});
