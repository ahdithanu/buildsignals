import {test,expect} from '@playwright/test';

test.skip(process.env.RUN_COMMERCIAL_E2E !== '1', 'Requires guarded synthetic commercial fixture');
for (const width of [1440,390]) test(`synthetic five-brand commercial evidence ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:900});
 await page.route('**/*',route=>{const u=new URL(route.request().url());return ['localhost','127.0.0.1'].includes(u.hostname)?route.continue():route.abort();});
 await page.goto('/login');await page.locator('#email').fill('synthetic-operator@example.com');await page.locator('#password').fill('E2eOperatorOnly42!');await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Dashboard',exact:true})).toBeVisible();
 await page.goto('/commercial-radar');await expect(page.getByRole('heading',{name:'Commercial Expansion Radar'})).toBeVisible();
 await expect(page.getByRole('list',{name:'Commercial evidence'}).getByRole('listitem')).toHaveCount(5);
 await expect(page.getByLabel('Geographic signal map')).toBeVisible();
 await page.getByLabel('Observed from (UTC)').fill('2099-01-01');
 await expect(page.getByText('No commercial evidence matches these filters.')).toBeVisible();
 await page.getByLabel('Observed from (UTC)').fill('');
 await expect(page.getByRole('list',{name:'Commercial evidence'}).getByRole('listitem')).toHaveCount(5);
 await page.getByLabel('Company',{exact:true}).selectOption({label:'Starbucks'});
 await expect(page.getByRole('list',{name:'Commercial evidence'}).getByRole('listitem')).toHaveCount(1);
 await expect(page.getByText('No coordinates available on this page.')).toBeVisible();
 await page.getByRole('button',{name:/Starbucks —/}).click();
 const detail=page.getByRole('region',{name:'Commercial evidence detail'});
 await expect(detail.getByText('SYNTHETIC browser evidence only')).toBeVisible();
 await expect(detail.getByRole('link',{name:'Source evidence'})).toHaveAttribute('href','https://example.invalid/synthetic-evidence');
 await expect(detail.getByText(/SYNTHETIC retained revision/)).toBeVisible();
 await expect(detail.getByText(/Opening date and investment value: unknown/)).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
