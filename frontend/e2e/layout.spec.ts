import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { ADD, expect, SEARCH, script, test } from './helpers.ts'

const SHOTS = process.env.SHOTS

/** Contrast, labels and roles; sideways scrolling; and buttons that are too small to tap. */
async function check(page: Page, name: string) {
  await page.waitForTimeout(250) // Let colour transitions end.
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa', 'best-practice'])
    .analyze()
  const found = violations.map(({ id, nodes }) => `${id}: ${nodes.map((n) => n.html).join(' | ')}`)
  expect.soft(found, name).toEqual([])
  const layout = await page.evaluate(() => {
    const small = [...document.querySelectorAll<HTMLElement>('button, select, textarea, nav a')]
      .map((element) => ({ element, box: element.getBoundingClientRect() }))
      .filter(({ box }) => box.width > 0 && (box.width < 44 || box.height < 44))
      .map(({ element }) => element.outerHTML.slice(0, 120))
    const wide = [...document.querySelectorAll<HTMLElement>('main, main *, aside *, header *')]
      .filter((element) => !element.closest('.sr-only') && !element.closest('svg'))
      .filter((element) => {
        const box = element.getBoundingClientRect()
        return box.width > 1 && (box.right > innerWidth + 1 || box.left < -1)
      })
      .map((element) => element.outerHTML.slice(0, 120))
    return { small, wide }
  })
  expect.soft(layout, name).toEqual({ small: [], wide: [] })
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${test.info().project.name}-${name}.png` })
}

/** As on the public site, which also says who reads the chat. That takes more of the screen. */
async function gemini(page: Page) {
  await page.route('**/api/chat', async (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), cloud: ['Google Gemini'] } })
  })
}

test('signed-out pages', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await check(page, '01-sign-in-errors')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await check(page, '02-sign-up')
})

test('empty pages', async ({ page, diner }) => {
  const user = await diner({ diet: 'veg' })
  await check(page, '03-welcome')
  await user.go('Orders')
  await check(page, '04-no-orders')
  await user.go('Profile')
  await check(page, '05-profile')
  if (test.info().project.name === 'mobile') {
    await user.go('Cart')
    await check(page, '06-empty-cart')
  }
})

for (const [width, height] of [
  [320, 640],
  [390, 664],
  [844, 390],
  [768, 1024],
  [1024, 768],
  [1366, 768],
  [1672, 941],
]) {
  test(`the demo rules are at hand at ${width} x ${height}`, async ({ page, diner }) => {
    test.skip(test.info().project.name === (width < 700 ? 'desktop' : 'mobile'), 'one browser is enough')
    await page.setViewportSize({ width, height })
    await gemini(page)
    await diner({ diet: 'veg' })
    const details = page.getByRole('group', { name: 'Demo environment' })
    const openers = {
      header: page.getByRole('banner').getByRole('button', { name: /^Demo mode.*Simulated orders only$/ }),
      chat: page.getByRole('main').getByRole('button', { name: 'Privacy & demo details' }),
    }
    const reads = page.getByText('Google Gemini reads your messages. Use fictional details only.')
    await expect(reads).toBeInViewport({ ratio: 1 })
    await expect(page.getByRole('heading', { name: 'What would you like to eat?' })).toBeInViewport({ ratio: 1 })
    await check(page, `demo-${width}-welcome`)
    for (const [place, opener] of Object.entries(openers)) {
      await expect(opener).toBeInViewport({ ratio: 1 })
      await opener.click()
      await expect(details).toBeInViewport({ ratio: 1 })
      await expect(details).toContainText('No food is delivered and nothing is paid')
      await expect(details).toContainText('Google may keep the messages, and people may read them')
      await expect(details).toContainText('Do not enter real personal details')
      await expect(opener).toHaveAttribute('aria-expanded', 'true')
      await check(page, `demo-${width}-${place}`)
      await details.getByRole('button', { name: 'Close details' }).click()
      await expect(details).toBeHidden()

      // With the keyboard: open, go to the button inside, leave with Escape.
      await opener.press('Enter')
      await expect(details).toBeVisible()
      await page.keyboard.press('Tab')
      await expect(details.getByRole('button', { name: 'Close details' })).toBeFocused()
      await page.keyboard.press('Escape')
      await expect(details).toBeHidden()
      await expect(opener).toBeFocused()
    }
    await openers.header.click()
    await page.getByLabel('Message to Genie').click()
    await expect(details).toBeHidden()
  })
}

test('a photo only stands for the dish it shows', async ({ page, diner }) => {
  await script('photo dosa', SEARCH, 'Which one?')
  await script('photo upma', ADD[0], [['add_to_cart', { dish_id: 'D0003' }]], 'Added.')
  const user = await diner({ diet: 'veg' })
  const ideas = page.getByRole('main').getByRole('listitem')
  await expect(ideas.filter({ hasText: 'masala dosa' }).locator('img[src*=dosa]')).toBeVisible()
  await expect(ideas.filter({ hasText: 'quick' }).locator('img[src*=poha]')).toBeVisible()
  await expect(page.getByText('Photos are examples')).toBeVisible()
  for (const photo of await page.getByRole('main').locator('img').all())
    expect(await photo.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth)).toBeGreaterThan(100)

  await user.say('photo dosa')
  const cards = page.getByRole('group', { name: 'Suggestions' }).getByRole('listitem')
  await expect(cards.first()).toBeVisible()
  for (const card of await cards.all()) {
    const isDosa = /Masala Dosa/.test((await card.getByRole('heading').textContent())!)
    await expect(card.locator('img')).toHaveCount(isDosa ? 1 : 0)
  }
  await user.say('photo upma')
  await expect(page.getByText('Added.', { exact: true })).toBeVisible()
  if (test.info().project.name === 'mobile') await user.go('Cart')
  const upma = page.getByRole('listitem').filter({ hasText: 'Rava Upma' }).filter({ hasText: 'each' })
  await expect(upma).toBeVisible()
  await expect(upma.locator('img')).toHaveCount(0)
})

test('no peanuts are shown to someone who avoids them', async ({ page, diner }) => {
  await diner({ diet: 'veg', allergens: ['peanut'] })
  await expect(page.getByRole('button', { name: 'Something quick and not too spicy' })).toBeVisible()
  await expect(page.locator('img[src*=poha]')).toHaveCount(0)
})

test('the steps of an order', async ({ page, diner }) => {
  await script('layout dosas', SEARCH, 'These masala dosas fit. Which one sounds good?')
  await script('layout order', ...ADD)
  const user = await diner({ budget: 300 })
  await user.say('layout dosas')
  await expect(page.getByRole('group', { name: 'Suggestions' })).toBeVisible()
  await check(page, '07-suggestions')
  await user.say('layout order')
  await expect(page.getByRole('button', { name: 'Continue' })).toBeVisible()
  await check(page, '08-preview')
  if (test.info().project.name === 'mobile') {
    await user.go('Cart')
    await check(page, '09-cart')
    await user.go('Chat')
  }
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByRole('button', { name: /^Approve/ }).click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  await check(page, '10-placed')
  await user.api('PATCH', '/profile', { remember_orders: true })
  await page.reload()
  await user.go('Profile')
  await expect(page.getByText('What Genie remembers')).toBeVisible()
  await page.getByText('What Genie remembers').scrollIntoViewIfNeeded()
  await check(page, '10b-memory')
  await user.go('Chat')
  await page.getByRole('button', { name: 'Cancel order' }).click()
  await check(page, '11-dialog')
  await page.keyboard.press('Escape')
  await user.go('Orders')
  await check(page, '12-orders')
})

for (const width of [320, 768, 1024, 1920]) {
  test(`nothing is cut off at ${width} pixels`, async ({ page, diner }) => {
    test.skip(test.info().project.name === 'mobile', 'one browser is enough')
    await page.setViewportSize({ width, height: 800 })
    await script('width dosas', SEARCH, 'Which one?')
    await script('width order', ...ADD)
    const user = await diner()
    await user.say('width dosas')
    await expect(page.getByRole('group', { name: 'Suggestions' })).toBeVisible()
    await check(page, `w${width}-suggestions`)
    await user.say('width order')
    await expect(page.getByRole('button', { name: /^Place order/ })).toBeVisible()
    await check(page, `w${width}-preview`)
  })
}

test('a long chat scrolls by itself and never moves the page', async ({ page, diner }) => {
  await script('long chat', SEARCH, 'These masala dosas fit. Which one sounds good?')
  const user = await diner()
  const log = page.getByRole('log')
  for (let sent = 1; sent <= 4; sent++) {
    await user.say('long chat')
    await expect(page.getByRole('group', { name: 'Suggestions' })).toHaveCount(sent)
    await expect(log).toHaveAttribute('aria-busy', 'false')
  }
  const pageMoves = () =>
    page.evaluate(() => {
      window.scrollTo(0, 100_000)
      const { scrollHeight, clientHeight } = document.documentElement
      return { below: scrollHeight - clientHeight, moved: window.scrollY }
    })
  expect(await log.evaluate((element) => element.scrollHeight > window.innerHeight)).toBe(true)
  expect(await pageMoves()).toEqual({ below: 0, moved: 0 })
  if (test.info().project.name === 'desktop') {
    // Scrolling with the mouse over the cart
    await page.getByRole('complementary').hover()
    await page.mouse.wheel(0, 3000)
    await expect(page.getByRole('banner')).toBeInViewport({ ratio: 1 })
  }
  await user.go('Orders')
  expect(await pageMoves()).toEqual({ below: 0, moved: 0 })
  await user.go('Profile')
  expect(await pageMoves()).toEqual({ below: 0, moved: 0 })
})

for (const [width, height] of [
  [320, 640],
  [390, 664], // An iPhone with the bars of its browser
  [412, 839],
]) {
  test(`the order can be placed without scrolling at ${width} x ${height}`, async ({ page, diner }) => {
    test.skip(test.info().project.name === 'desktop', 'phones only')
    await page.setViewportSize({ width, height })
    await gemini(page)
    await script('phone order', ...ADD)
    const user = await diner()
    await user.say('phone order')
    const place = page.getByRole('button', { name: /^Place order for/ })
    await expect(page.getByText('Google Gemini reads your messages')).toBeVisible()
    await expect(place).toBeInViewport({ ratio: 1 })
    // Really on top: nothing covers it. The dish and the price are in sight as well.
    await place.click({ trial: true })
    const card = page.getByRole('group', { name: 'Order to confirm' })
    await expect(card.getByText('Mysore Masala Dosa')).toBeInViewport({ ratio: 1 })
    await check(page, `phone-${width}-order`)
    // The end of the order can be read too.
    await card.getByText(/^Prices are held until/).scrollIntoViewIfNeeded()
    await expect(card.getByText(/^Prices are held until/)).toBeInViewport({ ratio: 1 })
    await place.click()
    await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
    expect(await user.orders()).toHaveLength(1)
  })
}

for (const [width, height] of [
  [320, 640],
  [390, 664],
  [768, 1024],
  [1024, 768],
  [1366, 768],
  [1672, 941],
]) {
  test(`before signing in, the demo rules are in sight at ${width} x ${height}`, async ({ page }) => {
    test.skip(test.info().project.name === (width < 700 ? 'desktop' : 'mobile'), 'one browser is enough')
    await page.setViewportSize({ width, height })
    await page.goto('/')
    const demo = page.getByRole('region', { name: 'About this demo' })
    const rules = demo.getByText('Simulated orders only').locator('..')
    await expect(rules).toContainText('Use fictional details. Google Gemini may read your chat.')
    await expect(rules).toBeInViewport({ ratio: 1 })
    await expect(page.getByRole('button', { name: 'Sign in' })).toBeInViewport({ ratio: 1 })
    // The photo has really loaded.
    const photo = page.locator('main img[src*=food]')
    await expect.poll(() => photo.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(872)
    await check(page, `auth-${width}-sign-in`)
    await demo.getByRole('button', { name: 'Privacy & demo details' }).click()
    await expect(demo.getByRole('group', { name: 'Demo environment' })).toContainText('people may read them')
    await check(page, `auth-${width}-details`)
    await demo.getByRole('button', { name: 'Close details' }).click()
    await expect(rules).toBeVisible()

    await page.getByRole('button', { name: 'Create an account' }).click()
    await expect(rules).toBeInViewport({ ratio: 1 })
    await check(page, `auth-${width}-sign-up`)
    await page.getByRole('button', { name: 'Create account' }).click()
    await expect(page.getByLabel('Email')).toBeFocused()
    await check(page, `auth-${width}-sign-up-errors`)
  })
}

/** An order as the server sends it, after its first steps */
function order(id: string, restaurant_name: string, steps: string[], dish = 'Mysore Masala Dosa', quantity = 1) {
  return {
    order_id: id,
    status: steps.at(-1),
    can_cancel: steps.length < 3 && !steps.includes('CANCELLED'),
    restaurant_name,
    items: [{ dish_id: dish, name: dish, unit_price: 343, quantity, line_total: 343 * quantity }],
    total: 343 * quantity,
    delivery_address: '12 Example Road',
    delivery_city: 'Mumbai',
    placed_at: '2026-12-25T18:39:00+05:30',
    history: steps.map((status, minute) => ({ status, at: `2026-12-25T18:4${minute}:00+05:30` })),
  }
}
const DELIVERED = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']

for (const [width, height] of [
  [320, 640],
  [390, 844],
  [820, 1180],
  [1024, 768],
  [1672, 941],
]) {
  test(`orders in every state at ${width} x ${height}`, async ({ page, diner }) => {
    test.skip(test.info().project.name === (width < 700 ? 'desktop' : 'mobile'), 'one browser is enough')
    await page.setViewportSize({ width, height })
    const items = [
      order('a', 'Active Cafe', ['PLACED', 'ACCEPTED'], 'Mysore Masala Dosa', 2),
      order('b', 'Delivered Cafe', DELIVERED, 'Rava Upma (Large)'),
      order('c', 'Cancelled Cafe', ['PLACED', 'CANCELLED']),
    ]
    await page.route('**/api/orders', (route) => route.fulfill({ json: { items, total: items.length } }))
    await page.route('**/api/orders/events', () => {}) // Stays open, and nothing moves.
    await page.route('**/api/orders/a/cancel', (route) =>
      route.fulfill({ status: 409, json: { detail: 'Too late', reasons: ['too_late_to_cancel'] } }),
    )
    const user = await diner()
    await user.go('Orders')
    const card = (name: string) => page.getByRole('article', { name: `Order from ${name} Cafe` })

    await expect(card('Active').getByRole('heading')).toHaveText('Accepted · simulated')
    await expect(card('Active')).toContainText('2 × Mysore Masala Dosa')
    await expect(card('Active')).toContainText('₹343 each')
    await expect(card('Active')).toContainText('Total₹686')
    await expect(card('Active').locator('[aria-current=step]')).toContainText('Accepted')
    await expect(card('Active').locator('img')).toHaveCount(1)
    await expect(card('Delivered').getByRole('heading')).toHaveText('Delivered · simulated')
    await expect(card('Delivered').getByText('(not yet)')).toHaveCount(0)
    await expect(card('Delivered').locator('img')).toHaveCount(0) // There is no photo of an upma.
    await expect(card('Cancelled').getByRole('heading')).toHaveText('Order cancelled · simulated')
    await expect(card('Cancelled').getByRole('listitem').filter({ hasText: 'Delivered' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Cancel order' })).toHaveCount(1)
    for (const name of ['Active', 'Delivered', 'Cancelled']) {
      await expect(card(name)).toContainText('Simulated order. No food is delivered and nothing is paid.')
      const steps = card(name).getByRole('list', { name: 'Order progress' }).getByRole('listitem')
      const [first, second] = [(await steps.nth(0).boundingBox())!, (await steps.nth(1).boundingBox())!]
      if (width < 700) expect(second.y, name).toBeGreaterThanOrEqual(first.y + first.height - 1)
      else expect([second.y, second.x > first.x], name).toEqual([first.y, true])
    }
    await check(page, `orders-${width}`)

    // The last card can be reached, and the page itself does not move.
    await card('Cancelled').getByRole('button', { name: 'Privacy & demo details' }).click()
    await expect(page.getByRole('group', { name: 'Demo environment' })).toBeInViewport({ ratio: 1 })
    await check(page, `orders-${width}-details`)
    await page.keyboard.press('Escape')
    expect(await page.evaluate(() => document.documentElement.scrollHeight - innerHeight)).toBe(0)

    // The server decides if an order can still be cancelled.
    await card('Active').getByRole('button', { name: 'Cancel order' }).click()
    await page.getByRole('dialog').getByRole('button', { name: 'Cancel order' }).click()
    await expect(card('Active').getByRole('alert')).toContainText('already gone too far')
    await expect(card('Active').getByRole('heading')).toHaveText('Accepted · simulated')
  })
}

test('the cart is beside the chat only, and one step away elsewhere', async ({ page, diner }) => {
  const user = await diner()
  await user.api('POST', '/cart/items', { dish_id: 'D0001', quantity: 1 })
  await page.reload()
  const beside = page.getByRole('complementary')
  const wide = test.info().project.name === 'desktop'
  if (wide) await expect(beside).toBeVisible()
  else await expect(beside).toBeHidden()
  for (const name of ['Orders', 'Profile']) {
    await user.go(name)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Your ${name.toLowerCase()}`)
    await expect(beside).toHaveCount(0)
    await expect(page.getByRole('navigation').getByRole('link', { name: /Cart.*1 item/ })).toBeVisible()
    await user.go('Cart')
    await expect(page.getByRole('button', { name: 'Review order' })).toBeVisible()
  }
  await user.go('Chat')
  if (wide) await expect(beside.getByRole('button', { name: 'Review order' })).toBeVisible()
})

for (const [width, height] of [
  [320, 640],
  [390, 844],
  [820, 1180],
  [1024, 768],
  [1672, 941],
]) {
  test(`the profile at ${width} x ${height}`, async ({ page, diner }) => {
    test.skip(test.info().project.name === (width < 700 ? 'desktop' : 'mobile'), 'one browser is enough')
    await page.setViewportSize({ width, height })
    const user = await diner({ diet: 'veg', city: 'Mumbai' })
    await user.go('Profile')
    // The rules come before the first field, and are in sight.
    const rules = page.getByRole('region', { name: 'Before you fill this in' })
    await expect(rules).toContainText('Simulated orders only. Use made-up details.')
    await expect(rules).toBeInViewport({ ratio: 1 })
    expect((await rules.boundingBox())!.y).toBeLessThan((await page.getByLabel('Jain').boundingBox())!.y)
    await expect(page.getByRole('complementary')).toHaveCount(0)
    await rules.getByRole('button', { name: 'Privacy & demo details' }).click()
    await expect(page.getByRole('group', { name: 'Demo environment' })).toContainText('people may read them')
    await check(page, `profile-${width}-details`)
    await page.keyboard.press('Escape')

    const [food, delivery] = await Promise.all(
      ['Food preferences', 'Delivery & budget'].map((name) => page.getByRole('heading', { name }).boundingBox()),
    )
    if (width >= 1024) expect(delivery!.y).toBe(food!.y)
    else expect(delivery!.y).toBeGreaterThan(food!.y + 200)

    // A mistake is shown where it is, even if the button is far below.
    const budget = page.getByLabel(/Usual budget/)
    await budget.fill('12.5')
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(budget).toBeFocused()
    await expect(budget).toBeInViewport({ ratio: 1 })
    await expect(page.getByText('Usual budget for an order')).toBeInViewport({ ratio: 1 })
    await expect(page.getByText('Enter whole rupees')).toBeVisible()
    await check(page, `profile-${width}-error`)
    expect((await user.api('GET', '/profile')).default_budget).toBe(null)

    await budget.fill('450')
    await page.getByLabel('Eggetarian').check()
    await page.getByLabel('Peanut').check()
    await page.getByLabel('Shellfish').check()
    await page.getByLabel('Shellfish').uncheck()
    await page.getByLabel(/address/).fill('12 Example Road')
    await page.getByRole('button', { name: 'Save changes' }).click()
    const saved = page.getByText('Saved. Genie uses this from now on.')
    await expect(saved).toBeInViewport({ ratio: 1 })
    const wanted = { diet: 'eggetarian', allergens: ['peanut'], city: 'Mumbai', address: '12 Example Road', default_budget: 450 }
    expect(await user.api('GET', '/profile')).toMatchObject(wanted)

    // The switch works at once, also with the keyboard, and keeps what is not saved yet.
    await page.getByLabel('Jain').check()
    const memory = page.getByRole('switch', { name: 'Let Genie use my past orders' })
    await expect(memory).not.toBeChecked()
    await memory.press('Space')
    await expect(memory).toBeChecked()
    await expect(page.getByText('Nothing is remembered yet.')).toBeVisible()
    await expect(page.getByLabel('Jain')).toBeChecked()
    expect(await user.api('GET', '/profile')).toMatchObject({ ...wanted, remember_orders: true })
    await check(page, `profile-${width}-saved`)

    await page.reload()
    await expect(page.getByLabel('Eggetarian')).toBeChecked()
    await expect(page.getByLabel('Peanut')).toBeChecked()
    await expect(page.getByLabel('Shellfish')).not.toBeChecked()
    await expect(budget).toHaveValue('450')
    await expect(memory).toBeChecked()
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
    await page.reload()
    await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  })
}
