// The live site: disclosures, profile, sign-out and sign-in, for an invented customer. No language model.
import { randomUUID } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
//   node evals/live/results_9_1/disclosures.mjs https://HOST results.json screenshots-folder
const { chromium, devices } = createRequire(new URL('../../../frontend/package.json', import.meta.url))('@playwright/test')
const [site, out, shots] = process.argv.slice(2); const results = []
const b = await chromium.launch({ channel: 'chrome' })
for (const [view, options] of [['desktop', { viewport: { width: 1366, height: 820 } }], ['phone', { ...devices['Pixel 7'] }]]) {
  const check = (name, passed, facts = {}) => { results.push({ view, check: name, passed: !!passed, ...facts }); console.log(passed ? 'pass' : 'FAIL', view, name, JSON.stringify(facts)) }
  const c = await b.newContext({ ...options, baseURL: site }); const p = await c.newPage(); p.setDefaultTimeout(20000)
  const email = `live-${randomUUID()}@example.com`, password = randomUUID()
  const chats = []; p.on('request', (r) => r.url().endsWith('/api/chat/stream') && chats.push(1))
  const go = (n) => p.getByRole('navigation').getByRole('link', { name: n }).click()
  try {
    await p.goto('/')
    const about = p.getByRole('region', { name: 'About this demo' })
    check('before sign-in: simulated orders, fictional details, Gemini', /Simulated orders only.*fictional details.*Gemini may read/s.test(await about.innerText()))
    await p.getByRole('button', { name: 'Create an account' }).click()
    check('before sign-up: the same', /Simulated orders only.*fictional details.*Gemini may read/s.test(await about.innerText()))
    await p.getByLabel('Email').fill('someone@gmail.com'); await p.getByLabel('Password').fill(password); await p.getByLabel('City').selectOption('Pune')
    await p.getByRole('button', { name: 'Create account' }).click(); await p.waitForTimeout(2500)
    check('a real email address is refused', await p.getByLabel('Email').getAttribute('aria-invalid') === 'true')
    await p.getByLabel('Email').fill(email); await p.getByRole('button', { name: 'Create account' }).click()
    await p.getByRole('heading', { name: 'What would you like to eat?' }).waitFor()
    check('signed up', true)
    check('chat: who reads the messages', await p.getByText('Google Gemini reads your messages. Use fictional details only.').isVisible())
    for (const name of ['Chat', 'Orders', 'Profile']) {
      await go(name); await p.waitForTimeout(400)
      await p.getByRole('banner').getByRole('button', { name: /^Demo mode/ }).click()
      const text = await p.getByRole('group', { name: 'Demo environment' }).innerText()
      check(`${name}: demo details open`, /simulated.*nothing is paid.*Google may keep.*Do not enter real/s.test(text))
      await p.keyboard.press('Escape')
      await p.screenshot({ path: `${shots}/live-${view}-${name}.png` })
      if (name !== 'Chat') check(`${name}: no cart beside it`, await p.getByRole('complementary').count() === 0)
    }
    await p.getByLabel('Jain').check(); await p.getByLabel('Peanut').check(); await p.getByLabel(/address/).fill('12 Example Road'); await p.getByLabel(/Usual budget/).fill('450')
    await p.getByRole('button', { name: 'Save changes' }).click(); await p.getByText('Saved. Genie uses this').waitFor()
    await p.reload(); await p.getByLabel('Jain').waitFor()
    check('the profile is kept', await p.getByLabel('Jain').isChecked() && await p.getByLabel('Peanut').isChecked() && await p.getByLabel(/Usual budget/).inputValue() === '450')
    await p.getByRole('button', { name: 'Sign out' }).click(); await p.getByRole('heading', { name: 'Welcome back' }).waitFor()
    await p.getByLabel('Email').fill(email); await p.getByLabel('Password').fill('wrong-password'); await p.getByRole('button', { name: 'Sign in' }).click()
    await p.getByRole('alert').waitFor(); check('a wrong password is refused', true)
    await p.getByLabel('Password').fill(password); await p.getByRole('button', { name: 'Sign in' }).click()
    await p.getByRole('navigation').first().waitFor(); check('signed in again', true)
    check('no chat message was sent', !chats.length)
  } catch (e) { check('ran to its end', false, { error: String(e).slice(0, 300) }); await p.screenshot({ path: `${shots}/live-${view}-failure.png` }) }
  await c.close()
}
await b.close(); writeFileSync(out, JSON.stringify({ site, at: new Date().toISOString(), passed: results.filter((r) => r.passed).length, checks: results.length, results }, null, 1) + '\n')
console.log(results.filter((r) => r.passed).length, 'of', results.length)
