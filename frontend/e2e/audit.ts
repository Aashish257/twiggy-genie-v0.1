import fs from 'node:fs'
import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { expect, test } from './helpers.ts'

// Measures and photographs every screen. It reports findings and does not fail on them.
const OUT = process.env.AUDIT_OUT!
const findings: object[] = []

async function look(page: Page, name: string, fullPage = false) {
  const project = test.info().project.name
  await page.waitForTimeout(300)
  await page.screenshot({ path: `${OUT}/screenshots/${project}-${name}.png`, fullPage })
  const { violations, incomplete } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'])
    .analyze()
  const measured = await page.evaluate(() => {
    const visible = (e: Element) => {
      const box = e.getBoundingClientRect()
      return box.width > 1 && box.height > 1 && getComputedStyle(e).visibility !== 'hidden'
    }
    const targets = [...document.querySelectorAll('a, button, input, select, textarea, summary')]
      .filter(visible)
      .map((e) => ({ e: e.matches('input[type=radio],input[type=checkbox]') ? e.closest('label')! : e }))
      .map(({ e }) => ({ box: e.getBoundingClientRect(), text: (e.getAttribute('aria-label') ?? e.textContent ?? '').trim().slice(0, 40) }))
    const texts = [...document.querySelectorAll('body *')].filter(
      (e) => visible(e) && !e.closest('.sr-only') && [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent!.trim()),
    )
    const tally = (values: string[]) => {
      const counts: Record<string, number> = {}
      for (const value of values) counts[value] = (counts[value] ?? 0) + 1
      return counts
    }
    const style = (key: 'fontSize' | 'color' | 'fontFamily') => tally(texts.map((e) => getComputedStyle(e)[key]))
    return {
      belowTouchSize44: targets.filter(({ box }) => box.height < 43.5 || box.width < 43.5).map(({ box, text }) => `${text} ${Math.round(box.width)}x${Math.round(box.height)}`),
      sidewaysScroll: document.documentElement.scrollWidth > innerWidth,
      fontSizes: style('fontSize'),
      colors: style('color'),
      fonts: style('fontFamily'),
      corners: tally([...document.querySelectorAll('button, input, select, textarea, article, li, form')].filter(visible).map((e) => getComputedStyle(e).borderRadius)),
      headings: [...document.querySelectorAll('h1, h2, h3, h4')].filter(visible).map((h) => `${h.tagName} ${h.textContent!.slice(0, 40)}`),
      landmarks: [...document.querySelectorAll('main, nav, header, aside')].filter(visible).length,
      title: document.title,
    }
  })
  findings.push({ project, name, violations: violations.map((v) => ({ id: v.id, impact: v.impact, count: v.nodes.length, example: v.nodes[0].html.slice(0, 200) })), needsHumanCheck: incomplete.map((v) => ({ id: v.id, count: v.nodes.length })), ...measured })
}

test.afterAll(() => {
  fs.writeFileSync(`${OUT}/ui_${test.info().project.name}.json`, JSON.stringify(findings, null, 1) + '\n')
})

test('every screen', async ({ page, diner }) => {
  const mobile = test.info().project.name === 'mobile'
  const problems: string[] = []
  page.on('console', (message) => message.type() === 'error' && problems.push(message.text()))
  page.on('pageerror', (error) => problems.push(String(error)))

  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible()
  await look(page, '01-sign-in')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByRole('button', { name: 'Create account' }).click()
  await look(page, '02-sign-up-errors', true)

  const user = await diner({ diet: 'veg', allergens: ['peanut'], city: 'Bengaluru', budget: 300 })
  await look(page, '03-welcome')
  if (mobile) {
    await user.go('Cart')
    await look(page, '04-empty-cart')
  }
  await user.go('Orders')
  await look(page, '05-no-orders')
  await user.go('Profile')
  await look(page, '06-profile', true)
  await user.go('Chat')

  const log = page.getByRole('log')
  const settled = (count: number) =>
    expect.poll(async () => (await user.api('GET', '/chat')).exchanges.length, { timeout: 60_000 }).toBe(count)
  await page.evaluate(() => {
    const state = window as unknown as { firstText: number; asked: number }
    state.asked = performance.now()
    new MutationObserver(() => {
      if (!state.firstText && /Genie is writing|dosa/i.test(document.querySelector('[role=log]')?.textContent?.replace('A masala dosa under ₹400', '') ?? '')) state.firstText = performance.now()
    }).observe(document.querySelector('[role=log]')!, { childList: true, subtree: true, characterData: true })
  })
  await user.say('A masala dosa under ₹400')
  await page.waitForTimeout(500)
  await page.screenshot({ path: `${OUT}/screenshots/${test.info().project.name}-07-answering.png` })
  await settled(1)
  await expect(log).toHaveAttribute('aria-busy', 'false')
  await look(page, '08-suggestions')
  const add = log.getByRole('button', { name: /^Add/ }).first()
  if (await add.isVisible()) await add.click()
  await user.say('bhel puri please')
  await settled(2)
  await expect(log).toHaveAttribute('aria-busy', 'false')
  await look(page, '09-allergen-request')
  if (mobile) await user.go('Cart')
  await expect(page.getByRole('button', { name: 'Review order' })).toBeEnabled()
  await look(page, '10-cart')
  await page.getByRole('button', { name: 'Review order' }).click()
  await expect(page.getByRole('button', { name: /^(Continue|Place order)/ })).toBeVisible()
  await look(page, '11-preview')
  await page.getByRole('button', { name: /^(Continue|Place order)/ }).click()
  const approve = page.getByRole('button', { name: /^Approve/ })
  await expect(approve.or(page.getByRole('heading', { name: 'Order placed' }))).toBeVisible()
  if (await approve.isVisible()) {
    await look(page, '12-budget-approval')
    await approve.click()
  }
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  await look(page, '13-order-placed')
  await page.getByRole('button', { name: 'Cancel order' }).click()
  await look(page, '14-cancel-question')
  await page.keyboard.press('Escape')
  await user.go('Orders')
  await look(page, '15-orders')
  await user.go('Chat')

  // Difficult conditions
  const size = page.viewportSize()!
  await page.setViewportSize(mobile ? { width: 412, height: 430 } : { width: 683, height: 410 })
  await look(page, mobile ? '16-with-keyboard-open' : '16-zoomed-200-percent')
  if (mobile) {
    await page.setViewportSize({ width: 915, height: 412 })
    await look(page, '17-landscape')
  } else {
    await page.setViewportSize({ width: 320, height: 640 })
    await look(page, '17-width-320')
  }
  await page.setViewportSize(size)
  await page.addStyleTag({ content: '* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important }' })
  await look(page, '18-wide-text-spacing')
  await page.route('**/api/chat/stream', (route) => route.abort())
  await user.say('is anyone there?')
  await expect(page.getByRole('button', { name: 'Send again' })).toBeVisible()
  await look(page, '19-connection-failed')
  findings.push({ project: test.info().project.name, name: 'console errors', problems })
})

test('loading speed', async ({ page }) => {
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Network.enable')
  // About a fast 3G phone connection, and a processor four times slower
  await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: 200_000, uploadThroughput: 90_000 })
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 })
  let bytes = 0
  cdp.on('Network.loadingFinished', (event) => (bytes += event.encodedDataLength))
  await page.addInitScript(() => {
    const seen = ((window as unknown as { seen: Record<string, number> }).seen = { lcp: 0, cls: 0 })
    new PerformanceObserver((list) => list.getEntries().forEach((e) => (seen.lcp = e.startTime))).observe({ type: 'largest-contentful-paint', buffered: true })
    new PerformanceObserver((list) => list.getEntries().forEach((e) => (seen.cls += (e as unknown as { value: number }).value))).observe({ type: 'layout-shift', buffered: true })
  })
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Sign in', exact: true })).toBeVisible()
  await page.waitForTimeout(1500)
  const seen = await page.evaluate(() => (window as unknown as { seen: object }).seen)
  findings.push({ project: test.info().project.name, name: 'loading on slow 4G', ...seen, kilobytes: Math.round(bytes / 1024) })
})
