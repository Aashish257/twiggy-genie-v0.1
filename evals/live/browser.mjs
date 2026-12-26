// The live site in a real browser (Chrome), with invented accounts only.
//   SHOTS=dir OUT=dir node evals/live/browser.mjs https://HOST pages|order-desktop|order-phone
// Results go to OUT, or beside this file. Give OUT, so that earlier results are kept.
// "pages" needs no language model. The "order" parts count and print the model requests they use.
import { randomUUID } from 'node:crypto'
import { writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'

const need = createRequire(new URL('../../frontend/package.json', import.meta.url))
const { chromium, devices } = need('@playwright/test')
const { default: AxeBuilder } = need('@axe-core/playwright')
const [site, part] = process.argv.slice(2)
const results = []
const check = (name, passed, facts = {}) => {
  results.push({ check: name, passed: !!passed, ...facts })
  console.log(passed ? 'pass' : 'FAIL', name, Object.keys(facts).length ? JSON.stringify(facts).slice(0, 600) : '')
}
const browser = await chromium.launch({ channel: 'chrome' })
const views = {
  desktop: { viewport: { width: 1366, height: 820 } },
  phone: { ...devices['Pixel 7'] },
  small: { ...devices['Pixel 7'], viewport: { width: 320, height: 640 } },
  iphone: { ...devices['Pixel 7'], viewport: { width: 390, height: 844 } },
  tablet: { viewport: { width: 768, height: 1024 } },
}

async function start(view) {
  const context = await browser.newContext({ ...views[view], baseURL: site })
  const page = await context.newPage()
  page.setDefaultTimeout(15_000)
  const problems = []
  page.on('pageerror', (e) => problems.push(String(e)))
  page.on('console', (m) => m.type() === 'error' && problems.push(m.text()))
  page.on('response', async (r) => {
    if (r.status() < 500) return
    const h = r.headers()
    problems.push(`${new Date().toISOString()} ${r.status()} ${r.request().method()} ${new URL(r.url()).pathname} render=${h['x-render-origin-server'] ?? '-'} routing=${h['x-render-routing'] ?? '-'} ray=${h['cf-ray'] ?? '-'} ${(await r.text().catch(() => '')).slice(0, 80)}`)
  })
  page.on('requestfailed', (r) => !r.url().endsWith('/orders/events') && problems.push(`${r.url()} ${r.failure()?.errorText}`))
  return { context, page, problems }
}
const go = (page, name) => page.getByRole('navigation').getByRole('link', { name }).click()
const shot = (page, name) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })

// The chat as the server has it: the answers it finished, and whether one is still being written
const chatState = (page) => page.evaluate(() => fetch('/api/chat', { headers: { 'X-Twiggy-App': '1' } }).then((r) => r.json()))

/** Waits until Genie has answered. Then every answer must be complete, on the server and on the page. */
async function answered(page, view, count) {
  await page.waitForFunction(() => document.querySelector('[role=log]')?.getAttribute('aria-busy') === 'false')
  const { running, exchanges } = await chatState(page)
  const lost = /connection (failed|lost)|lost the connection|don't know yet|did not answer/i.test(await page.getByRole('log').innerText())
  check(`${view}: every answer arrived complete`, !running && !lost && exchanges.length === count && exchanges.every((e) => e.reply.text && !e.reply.error), { answers: exchanges.length, expected: count })
}

/**
 * The app stops reading a stream at its last event, and Chrome can report that request as aborted.
 * Such reports are counted and shown, at most one for each answer. Anything else is an error.
 */
function noErrors(view, problems, answers, facts = {}) {
  const other = problems.filter((p) => !p.endsWith('/api/chat/stream net::ERR_ABORTED'))
  const aborted = problems.length - other.length
  check(`${view}: no errors in the browser`, !other.length && aborted <= answers, { problems: other, streams_reported_as_aborted: aborted, answers, ...facts })
}

async function signUp(page) {
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(`live-${randomUUID()}@example.com`)
  await page.getByLabel('Password').fill(randomUUID())
  await page.getByLabel('Vegetarian', { exact: false }).first().check()
  await page.getByLabel('Peanut').check()
  await page.getByLabel('City').selectOption('Bengaluru')
  await page.getByLabel(/address/).fill('12 Test Street')
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByRole('heading', { name: 'What would you like to eat?' }).waitFor()
}

async function inspect(page, view, name) {
  await page.waitForTimeout(300)
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze()
  const layout = await page.evaluate(() => {
    const box = (e) => e.getBoundingClientRect()
    const small = [...document.querySelectorAll('button, select, textarea, nav a')].filter((e) => box(e).width > 0 && (box(e).width < 44 || box(e).height < 44)).map((e) => e.outerHTML.slice(0, 90))
    const wide = [...document.querySelectorAll('main, main *, aside *, header *')].filter((e) => !e.closest('.sr-only') && !e.closest('svg') && box(e).width > 1 && (box(e).right > innerWidth + 1 || box(e).left < -1)).map((e) => e.outerHTML.slice(0, 90))
    return { small, wide, sideways: document.documentElement.scrollWidth > innerWidth }
  })
  check(`${view} (${page.viewportSize().width} px): ${name}`, !violations.length && !layout.small.length && !layout.wide.length && !layout.sideways, violations.length || layout.small.length || layout.wide.length || layout.sideways ? { axe: violations.map((v) => v.id), ...layout } : {})
  await shot(page, `${view}-${name.replaceAll(' ', '-')}`)
}

async function pages(view) {
  const { context, page, problems } = await start(view)
  try {
    const began = Date.now()
    await page.goto('/')
    await page.getByRole('button', { name: 'Sign in' }).waitFor()
    const usable = Date.now() - began
    await inspect(page, view, 'sign in')
    check(`${view}: notice that orders are simulated`, /simulat/i.test(await page.locator('body').innerText()), { usable_after_ms: usable })
    problems.length = 0 // The app asks who is signed in; the 401 is expected and Chrome logs it.
    await signUp(page)
    await inspect(page, view, 'welcome')
    const add = await page.evaluate(() => fetch('/api/cart/items', { method: 'POST', headers: { 'X-Twiggy-App': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ dish_id: 'D0001' }) }).then(async (r) => (await r.json(), r.status)))
    await page.reload()
    await page.getByRole('navigation').getByRole('link', { name: 'Orders' }).waitFor()
    const phone = await page.getByRole('navigation').getByRole('link', { name: 'Cart' }).isVisible()
    if (phone) await go(page, 'Cart')
    await page.getByRole('button', { name: 'Review order' }).waitFor()
    await inspect(page, view, 'cart')
    await page.getByRole('button', { name: 'Review order' }).click()
    const place = page.getByRole('button', { name: /^Place order for/ })
    await place.waitFor()
    await inspect(page, view, 'order to confirm')
    await place.click()
    await page.getByRole('heading', { name: 'Order placed' }).waitFor()
    await inspect(page, view, 'order placed')
    await answered(page, view, 2) // The review and the confirmation
    await go(page, 'Orders')
    await page.getByRole('button', { name: 'Cancel order' }).first().waitFor()
    await inspect(page, view, 'orders')
    await go(page, 'Profile')
    await inspect(page, view, 'profile')
    check(`${view}: the dish was added to the cart`, add < 300, { status: add })
    noErrors(view, problems, 2)
  } catch (error) {
    check(`${view}: ran to its end`, false, { error: String(error).slice(0, 400), problems })
    await shot(page, `${view}-failure`)
  }
  await context.close()
}

async function order(view) {
  const { context, page, problems } = await start(view)
  let calls = 0
  const talk = []
  // Read from the server: a stream's own text is gone once the page has left or stopped reading it.
  const read = async () => {
    const { exchanges } = await chatState(page)
    talk.splice(0, talk.length, ...exchanges.map(({ message, reply }) => ({ said: message, text: reply.text, awaiting: reply.awaiting, error: reply.error, seconds: reply.seconds, calls: reply.model_use?.calls })))
    calls = talk.reduce((sum, t) => sum + (t.calls ?? 0), 0)
  }
  const say = async (message) => {
    await read()
    const before = talk.length
    await message()
    for (let i = 0; i < 90 && talk.length === before; i++) {
      await page.waitForTimeout(1000)
      await read()
    }
    if (talk.length === before) throw new Error('no complete reply within 90 seconds')
    await page.waitForFunction(() => document.querySelector('[role=log]')?.getAttribute('aria-busy') === 'false')
    await page.waitForTimeout(500)
  }
  const type = (text) => async () => {
    await page.getByLabel('Message to Genie').fill(text)
    await page.keyboard.press('Enter')
  }
  try {
    await signUp(page)
    problems.length = 0
    if (view === 'phone') {
      // Saves model requests: the dish comes from the API, the chat is used after the order.
      await page.evaluate(() => fetch('/api/cart/items', { method: 'POST', headers: { 'X-Twiggy-App': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ dish_id: 'D0001' }) }).then((r) => r.json()))
      await page.reload()
      await go(page, 'Cart')
      await page.getByRole('button', { name: 'Review order' }).click()
    } else await say(() => page.getByRole('button', { name: 'A masala dosa under ₹400' }).click())
    await shot(page, `${view}-chat-1-answer`)
    const place = page.getByRole('button', { name: /^Place order for/ })
    if (view !== 'phone' && !(await place.isVisible())) {
      check(`${view}: the first answer offers dishes to add`, await page.getByRole('log').getByRole('button', { name: /^Add/ }).count())
      await page.getByRole('log').getByRole('button', { name: /^Add/ }).first().click()
      await page.getByRole('log').getByRole('button', { name: /^One more/ }).waitFor()
      if (view === 'phone') await go(page, 'Cart')
      await page.getByRole('button', { name: 'Review order' }).click()
    }
    await place.waitFor()
    const cart = await page.evaluate(() => fetch('/api/cart', { headers: { 'X-Twiggy-App': '1' } }).then((r) => r.json()))
    check(`${view}: the order to confirm is within ₹400 and shows its price`, cart.total <= 400 && (await place.innerText()) === `Place order for ₹${cart.total}`, { total: cart.total })
    await shot(page, `${view}-chat-2-preview`)
    await place.click()
    await page.getByRole('heading', { name: 'Order placed' }).waitFor()
    check(`${view}: placed after the confirmation`, true)
    await say(type('Where is my order?'))
    check(`${view}: tracking in the chat shows the order`, !talk.at(-1).error && talk.at(-1).text.includes(`₹${cart.total}`), { answer: talk.at(-1).text?.slice(0, 160) })
    await shot(page, `${view}-chat-3-tracking`)
    const inChat = view !== 'phone' || calls <= 2 // The limit of requests for this test
    if (inChat) await say(type('Please cancel it'))
    else {
      await page.getByRole('button', { name: 'Cancel order' }).last().click()
      await page.getByRole('dialog').getByRole('button', { name: /cancel/i }).first().click()
      await page.waitForTimeout(3000)
    }
    const orders = await page.evaluate(() => fetch('/api/orders', { headers: { 'X-Twiggy-App': '1' } }).then((r) => r.json()))
    check(`${view}: cancelled ${inChat ? 'in the chat' : 'with the button'}`, orders.items.length === 1 && orders.items[0].status === 'CANCELLED', { status: orders.items.map((o) => o.status) })
    await shot(page, `${view}-chat-4-cancelled`)
    await answered(page, view, talk.length)
    noErrors(view, problems, talk.length)
  } catch (error) {
    check(`${view}: ran to its end`, false, { error: String(error).slice(0, 400), problems })
    await shot(page, `${view}-chat-failure`)
  }
  for (const t of talk) console.log(' ', JSON.stringify(t))
  console.log('model calls:', calls)
  results.push({ check: 'model calls', passed: true, calls, talk })
  await context.close()
}

if (part === 'pages') await Promise.all(Object.keys(views).map(pages))
else await order(part.split('-')[1])
await browser.close()
writeFileSync(resolve(process.env.OUT ?? import.meta.dirname, `results_browser_${part}.json`), `${JSON.stringify({ site, at: new Date().toISOString(), results }, null, 1)}\n`)
console.log(results.filter((r) => r.passed).length, 'of', results.length)
