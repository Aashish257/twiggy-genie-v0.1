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
    // The public site also says who reads the chat, which takes more of the screen.
    await page.route('**/api/chat', async (route) => {
      if (route.request().method() !== 'GET') return route.fallback()
      const response = await route.fetch()
      await route.fulfill({ response, json: { ...(await response.json()), cloud: ['Google Gemini'] } })
    })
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
