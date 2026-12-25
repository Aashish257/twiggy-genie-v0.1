import { randomUUID } from 'node:crypto'
import type { Page } from '@playwright/test'
import { expect, test } from './helpers.ts'

// With the real language model. What it writes varies, so these tests check what the app and
// the backend guarantee, and that a customer always has a way forward.

const answered = async (page: Page, message: string) => {
  await expect(page.getByRole('log')).toContainText(message)
  await expect(page.getByRole('log')).toHaveAttribute('aria-busy', 'false', { timeout: 100_000 })
}

test('a new customer orders dinner, tracks it and cancels it', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(`${randomUUID()}@example.com`)
  await page.getByLabel('Password').fill('correct horse')
  await page.getByLabel('Vegetarian', { exact: false }).first().check()
  await page.getByLabel('Peanut').check()
  await page.getByLabel('City').selectOption('Bengaluru')
  await page.getByLabel(/address/).fill('12 Test Street')
  await page.getByRole('button', { name: 'Create account' }).click()

  await page.getByRole('button', { name: 'A masala dosa under ₹400' }).click()
  await answered(page, 'A masala dosa under ₹400')
  await shot(page, '1-first-answer')
  const place = page.getByRole('button', { name: /^Place order for/ })
  if (!(await place.isVisible())) {
    await page.getByRole('log').getByRole('button', { name: /^Add/ }).first().click()
    await expect(page.getByRole('log').getByRole('button', { name: /^One more/ })).toBeVisible()
    if (test.info().project.name === 'mobile')
      await page.getByRole('navigation').getByRole('link', { name: 'Cart' }).click()
    await page.getByRole('button', { name: 'Review order' }).click()
  }
  const preview = page.getByRole('group', { name: 'Order to confirm' })
  await expect(preview).toContainText('12 Test Street')
  const cart = await page.evaluate(() =>
    fetch('/api/cart', { headers: { 'X-Twiggy-App': '1' } }).then((response) => response.json()),
  )
  expect(cart.total).toBeLessThanOrEqual(400)
  await expect(place).toHaveText(`Place order for ₹${cart.total}`)
  await expect(place).toBeInViewport()
  await shot(page, '2-preview')
  await place.click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()

  await page.getByLabel('Message to Genie').fill('Where is my order?')
  await page.keyboard.press('Enter')
  await answered(page, 'Where is my order?')
  await expect(page.getByRole('article').last()).toContainText(`₹${cart.total}`)
  await shot(page, '3-tracking')
  await page.getByLabel('Message to Genie').fill('Please cancel it')
  await page.keyboard.press('Enter')
  await answered(page, 'Please cancel it')
  await expect(page.getByRole('heading', { name: 'Order cancelled' }).first()).toBeVisible()
})

test('a dish nobody sells leads to real alternatives or a clear answer', async ({ page, diner }) => {
  const user = await diner({ diet: 'jain' })
  await user.say('I want a chicken unicorn burger')
  await answered(page, 'I want a chicken unicorn burger')
  await shot(page, '4-missing-dish')
  for (const add of await page.getByRole('log').getByRole('button', { name: /^Add/ }).all())
    await expect(add).toBeEnabled()
  const { exchanges } = await user.api('GET', '/chat')
  expect(exchanges[0].reply.note.length).toBeGreaterThan(0)
  for (const { dish } of exchanges[0].reply.dishes) expect(dish.jain_friendly).toBe(true)
  expect(await user.orders()).toHaveLength(0)
})

const shot = async (page: Page, name: string) => {
  if (process.env.SHOTS)
    await page.screenshot({
      path: `${process.env.SHOTS}/live-${test.info().project.name}-${name}.png`,
    })
}
