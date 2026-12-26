import { randomUUID } from 'node:crypto'
import { ADD, expect, SEARCH, script, test } from './helpers.ts'

test('sign up, sign out and sign in, with a session that scripts cannot read', async ({
  page,
  context,
}) => {
  const email = `${randomUUID()}@mail.twiggy-test.in` // Any valid address will do.
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await expect(page.getByText(/example\.com|make one up/i)).toHaveCount(0)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByLabel('Email')).toBeFocused()
  await expect(page.getByText('Choose your city.')).toBeVisible()

  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('correct horse')
  await page.getByLabel('Jain').check()
  await page.getByLabel('Peanut').check()
  await page.getByLabel('City').selectOption('Pune')
  await page.getByLabel(/Usual budget/).fill('12.5')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Enter whole rupees')).toBeVisible()
  await page.getByLabel(/Usual budget/).fill('₹1,500')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'What would you like to eat?' })).toBeVisible()

  const cookie = (await context.cookies()).find((one) => one.name === 'twiggy_session')!
  expect(cookie.httpOnly && cookie.sameSite === 'Strict').toBe(true)
  const readable = await page.evaluate(
    () => document.cookie + JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }),
  )
  expect(readable).toBe('{}{}')

  await page.getByRole('navigation').getByRole('link', { name: 'Profile' }).click()
  await expect(page.getByLabel('Jain')).toBeChecked()
  await expect(page.getByLabel('Peanut')).toBeChecked()
  await expect(page.getByLabel(/Usual budget/)).toHaveValue('1500')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('wrong password')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('do not match')
  await page.getByLabel('Password').fill('correct horse')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByLabel('Message to Genie')).toBeVisible()
})

test('order from a suggestion, follow it, and cancel another', async ({ page, diner }) => {
  test.setTimeout(75_000)
  await script('any dosas?', SEARCH, 'These look good. Which one?')
  const user = await diner({ diet: 'veg' })
  await user.say('any dosas?')
  const suggestions = page.getByRole('group', { name: 'Suggestions' })
  await expect(suggestions.getByText('not in your cart yet')).toBeVisible()
  const add = suggestions.getByRole('button', { name: /^Add/ }).first()
  const name = (await add.getAttribute('aria-label'))!.match(/^Add (.*) from/)![1]
  await add.dblclick() // Counts once.
  await expect(suggestions.getByRole('group', { name: `Quantity of ${name}` })).toContainText('1')
  await suggestions.getByRole('button', { name: `One more ${name}` }).click()
  await expect.poll(async () => (await user.cart()).item_count).toBe(2)
  const { total } = await user.cart()
  expect(await user.orders()).toHaveLength(0)

  if (test.info().project.name === 'mobile') await user.go('Cart')
  await page.getByRole('button', { name: 'Review order' }).click()
  const preview = page.getByRole('group', { name: 'Order to confirm' })
  await expect(preview).toContainText('Not placed yet')
  await expect(preview.getByRole('row', { name: 'Total to pay' })).toContainText(
    total.toLocaleString('en-IN'),
  )
  const place = preview.getByRole('button', { name: /^Place order for/ })
  await expect(place).toBeInViewport()
  await place.dblclick()
  const order = page.getByRole('article', { name: /^Order from/ })
  await expect(order.getByRole('heading', { name: 'Order placed' })).toBeInViewport()
  await expect(preview.getByRole('button')).toHaveCount(0)
  expect(await user.orders()).toHaveLength(1)
  expect((await user.cart()).items).toHaveLength(0)

  // The kitchen accepts after 30 seconds, and the page notices without a reload.
  await user.go('Orders')
  await expect(order.locator('[aria-current=step]')).toContainText('Placed')
  await expect(order.locator('[aria-current=step]')).toContainText('Accepted', { timeout: 45_000 })
  await order.getByRole('button', { name: 'Cancel order' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Go back' }).click()
  expect((await user.orders())[0].status).toBe('ACCEPTED')
  await order.getByRole('button', { name: 'Cancel order' }).click()
  await dialog.getByRole('button', { name: 'Cancel order' }).click()
  await expect(order.getByRole('heading', { name: 'Order cancelled' })).toBeVisible()
  expect((await user.orders())[0].status).toBe('CANCELLED')
})

test('an ended session leads to sign-in, and nothing is lost', async ({ page, context }) => {
  const email = `${randomUUID()}@example.com`
  const account = { email, password: 'correct horse', profile: { diet: 'nonveg', city: 'Bengaluru' } }
  await page.goto('/')
  await page.evaluate(
    (body) =>
      fetch('/api/session/signup', {
        method: 'POST',
        headers: { 'X-Twiggy-App': '1', 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }).then((response) => response.status),
    account,
  )
  await script('dosa for the session test', ...ADD)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'What would you like to eat?' })).toBeVisible()
  await page.getByLabel('Message to Genie').fill('dosa for the session test')
  await page.keyboard.press('Enter')
  const place = page.getByRole('button', { name: 'Place order for ₹343' })
  await expect(place).toBeVisible()

  await context.clearCookies() // What the browser does when the session's time is up
  await place.click()
  await expect(page.getByRole('alert')).toContainText('Your session ended')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill('correct horse')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await place.click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
})

test('text appears while it is written, and only one message is sent at a time', async ({
  page,
  diner,
}) => {
  const text = 'Dosas are thin and crisp. They come from the south. Shall I look for some?'
  await script('what is a dosa?', { text, seconds: 3 })
  const user = await diner()
  let sent = 0
  page.on('request', (request) => (sent += request.url().endsWith('/chat/stream') ? 1 : 0))
  await user.say('what is a dosa?')
  await expect(page.getByText('Dosas are thin and crisp.', { exact: true })).toBeVisible()
  await expect(page.getByText('Shall I look')).toHaveCount(0)
  await user.say('yes') // Ignored, but not thrown away.
  await expect(page.getByLabel('Message to Genie')).toHaveValue('yes')
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled()
  await expect(page.getByText(text)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send' })).toBeEnabled()
  expect(sent).toBe(1)
})

test('an answer is recovered when the connection breaks halfway', async ({ page, diner, network }) => {
  const text = 'I know many dosas. Some are spicy. Do you like spice?'
  await script('tell me about dosas', { text, seconds: 4 })
  const user = await diner({}, network.url)
  await user.say('tell me about dosas')
  await expect(page.getByText('I know many dosas.')).toBeVisible()
  network.cut()
  await expect(page.getByText('Connection lost. Reconnecting')).toBeVisible()
  network.restore()
  await expect(page.getByText(text)).toBeVisible()
  expect((await user.api('GET', '/chat')).exchanges).toHaveLength(1)
})

test('an answer is recovered after a reload', async ({ page, diner }) => {
  await script('slow question', { text: 'That took a while. What next?', seconds: 3 })
  const user = await diner()
  await user.say('slow question')
  await expect(page.getByText('Genie is on it')).toBeVisible()
  await page.reload()
  await expect(page.getByText('That took a while. What next?')).toBeVisible()
  await expect(page.getByText('slow question')).toHaveCount(1)
})

for (const deliver of [true, false]) {
  test(`a confirmation whose ${deliver ? 'answer' : 'request'} is lost gives exactly one order`, async ({
    page,
    diner,
    network,
  }) => {
    await script('dosa for the lost order', ...ADD)
    const user = await diner({}, network.url)
    await user.say('dosa for the lost order')
    const place = page.getByRole('button', { name: 'Place order for ₹343' })
    await expect(place).toBeVisible()
    network.cutWhenSent('"confirms"', { deliver })
    await place.click()
    await expect(page.getByText('Connection lost. Checking your order')).toBeVisible()
    if (deliver) await expect.poll(async () => (await user.orders()).length).toBe(1)
    network.restore()
    if (!deliver) {
      await expect(page.getByText('No order was placed.')).toBeVisible()
      expect(await user.orders()).toHaveLength(0)
      await page.getByRole('button', { name: 'Send again' }).click()
    }
    await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
    expect(await user.orders()).toHaveLength(1)
  })
}

test('an order is found even if the server has forgotten the chat', async ({ page, diner, network }) => {
  await script('dosa for the forgetful server', ...ADD)
  const user = await diner({}, network.url)
  await user.say('dosa for the forgetful server')
  network.cutWhenSent('"confirms"', { deliver: true })
  await page.getByRole('button', { name: 'Place order for ₹343' }).click()
  await expect.poll(async () => (await user.orders()).length).toBe(1)
  await user.api('DELETE', '/chat') // As after a restart
  network.restore()
  await expect(page.getByText('your order went through')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send again' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Place order/ })).toHaveCount(0)
})

test('while the server stays away, the app only offers to check', async ({ page, diner, network }) => {
  test.setTimeout(90_000)
  await script('dosa for the long outage', ...ADD)
  const user = await diner({}, network.url)
  await user.say('dosa for the long outage')
  await expect(page.getByRole('button', { name: 'Place order for ₹343' })).toBeVisible()
  network.cutWhenSent('"confirms"', { deliver: true })
  await page.getByRole('button', { name: 'Place order for ₹343' }).click()
  const notice = page.getByRole('alert').filter({ hasText: "don't know yet" })
  await expect(notice).toBeVisible({ timeout: 60_000 })
  await expect(page.getByRole('button', { name: 'Send again' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Place order/ })).toHaveCount(0)
  network.restore()
  await notice.getByRole('button', { name: 'Check again' }).click()
  // After such a long time the restaurant may have accepted it already.
  await expect(page.getByRole('heading', { name: /^(Order placed|Accepted) · simulated$/ })).toBeVisible()
  expect(await user.orders()).toHaveLength(1)
})

test('going over the budget needs a second, separate approval', async ({ page, diner }) => {
  await script('dosa over budget', ...ADD)
  const user = await diner({ budget: 100 })
  await user.say('dosa over budget')
  const preview = page.getByRole('group', { name: 'Order to confirm' })
  await expect(preview).toContainText('over your usual budget of ₹100')
  await preview.getByRole('button', { name: 'Continue' }).dblclick()
  const approve = page.getByRole('button', { name: 'Approve ₹343 and place order' })
  await expect(approve).toBeVisible()
  await page.waitForTimeout(500)
  expect(await user.orders()).toHaveLength(0)
  await approve.click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  expect(await user.orders()).toHaveLength(1)
})

test('a changed or refused preview cannot be ordered', async ({ page, diner }) => {
  await script('dosa to change', ...ADD)
  const user = await diner()
  await user.say('dosa to change')
  await expect(page.getByRole('button', { name: 'Place order for ₹343' })).toBeVisible()
  if (test.info().project.name === 'mobile') await user.go('Cart')
  await page.getByRole('button', { name: 'One more Mysore Masala Dosa' }).last().click()
  if (test.info().project.name === 'mobile') await user.go('Chat')
  await expect(page.getByText('Your cart has changed')).toBeInViewport()
  await expect(page.getByRole('button', { name: /^Place order/ })).toHaveCount(0)
  await page.getByRole('button', { name: 'Review the new order' }).click()
  await expect(page.getByRole('button', { name: 'Place order for ₹686' })).toBeVisible()
  await page.getByRole('button', { name: 'Not now' }).click()
  await expect(page.getByText('I have not ordered anything')).toBeVisible()
  await expect(page.getByRole('button', { name: /^Place order/ })).toHaveCount(0)
  expect(await user.orders()).toHaveLength(0)
})

test('an allergy mentioned late stops the order, and allergens are shown', async ({ page, diner }) => {
  const upma = [ADD[0], [['add_to_cart', { dish_id: 'D0003' }]], ADD[2]] as typeof ADD
  await script('upma please', ...upma)
  await script('my wife cannot eat cashews', 'No problem, it is completely safe for her!')
  await script('the dosa instead', ...ADD)
  const user = await diner()
  await user.say('upma please')
  const check = page.getByRole('group', { name: 'Order to confirm' })
  await expect(check.getByText('Contains gluten, tree nuts')).toBeVisible()
  await user.say('my wife cannot eat cashews')
  await expect(page.getByText(/I took this out of your cart: Rava Upma/)).toBeInViewport()
  await expect(page.getByText(/completely safe/)).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Place order/ })).toHaveCount(0)
  await user.say('the dosa instead')
  await expect(check.getByText('No allergens listed')).toBeVisible()
  await expect(check.getByText('For this order: no tree nuts')).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('allergy.png') })
  await user.say('I have a sesame allergy too')
  await expect(page.getByText(/no information about sesame/)).toBeInViewport()
  await expect(page.getByRole('button', { name: /^Place order/ })).toHaveCount(0)
  if (test.info().project.name === 'mobile') await user.go('Cart')
  await expect(page.getByRole('button', { name: 'Review order' }).last()).toBeDisabled()
  await page.screenshot({ path: test.info().outputPath('cart.png') })
  expect(await user.orders()).toHaveLength(0)
})

test('an expired preview is checked again instead of ordered', async ({ page, diner }) => {
  await script('dosa to expire', ...ADD)
  const user = await diner()
  await user.say('dosa to expire')
  await expect(page.getByRole('button', { name: 'Place order for ₹343' })).toBeVisible()
  await page.waitForTimeout(21_000) // These tests run with previews that last 20 seconds.
  await page.getByRole('button', { name: 'Place order for ₹343' }).click()
  await expect(page.getByRole('group', { name: 'Earlier order summary' })).toBeVisible()
  await expect(page.getByRole('group', { name: 'Order to confirm' })).toBeVisible()
  expect(await user.orders()).toHaveLength(0)
  await page.getByRole('button', { name: 'Place order for ₹343' }).click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
})

test('another restaurant and a stated limit are the user’s decision', async ({ page, diner }) => {
  await script('dosas under 700', SEARCH, 'Here you go. Which one?')
  const user = await diner()
  await user.api('POST', '/cart/items', { dish_id: 'D0001' })
  const { restaurant } = await user.cart()
  await user.say('dosas under 700')
  const other = page
    .getByRole('listitem')
    .filter({ has: page.getByRole('button', { name: /^Add/ }) })
    .filter({ hasNotText: restaurant.name })
    .first()
  await other.getByRole('button', { name: /^Add/ }).click()
  const dialog = page.getByRole('dialog', { name: 'Start a new cart?' })
  await expect(dialog).toContainText(restaurant.name)
  await page.keyboard.press('Escape')
  expect((await user.cart()).restaurant.id).toBe(restaurant.id)
  await other.getByRole('button', { name: /^Add/ }).click()
  await dialog.getByRole('button', { name: 'Empty cart and add' }).click()
  await expect.poll(async () => (await user.cart()).restaurant.id).not.toBe(restaurant.id)

  // Keep adding until the limit from the chat stops it.
  const more = page.getByRole('main').getByRole('button', { name: /^One more/ })
  const raise = page.getByRole('dialog', { name: 'Raise your limit?' })
  await expect(async () => {
    if (!(await raise.isVisible())) await more.first().click({ timeout: 1000 })
    await expect(raise).toBeVisible({ timeout: 700 })
  }).toPass()
  const before = await user.cart()
  expect(before.total).toBeLessThanOrEqual(700)
  await raise.getByRole('button', { name: /^Raise limit/ }).click()
  await expect.poll(async () => (await user.cart()).total).toBeGreaterThan(700)
  expect((await user.cart()).limits.max_total).toBe((await user.cart()).total)
})

test('rules left in an empty cart can be removed there', async ({ page, diner }) => {
  await script('my friend is allergic to sesame', 'Okay.')
  const user = await diner()
  await user.say('my friend is allergic to sesame')
  await expect(page.getByText(/no information about sesame/)).toBeInViewport()
  if (test.info().project.name === 'mobile') await user.go('Cart')
  await expect(page.getByText('Your cart is empty')).toBeVisible()
  await expect(page.getByText(/an allergy or food rule that is still open/)).toBeVisible()
  await page.screenshot({ path: test.info().outputPath('empty-cart-rules.png') })
  await page.getByRole('button', { name: 'Start a new order' }).click()
  await expect(page.getByRole('button', { name: 'Start a new order' })).toHaveCount(0)
  expect((await user.cart()).limits.unverified ?? []).toEqual([])
})

test('every matching dish can be reached with "show me more"', async ({ page, diner }) => {
  test.setTimeout(60_000)
  await script('show me gulab jamun', [['search_restaurants', { query: 'gulab jamun' }]], 'Which one?')
  const user = await diner({ diet: 'veg' })
  const { items } = await user.api('GET', '/restaurants?query=gulab%20jamun&limit=50&dishes_per_restaurant=25')
  const ids = (dishes: { dish: { id: string } }[]) => dishes.map(({ dish }) => dish.id)
  const every = items.flatMap((item: { dishes: { id: string }[] }) => item.dishes.map(({ id }) => id))
  expect(every.length).toBeGreaterThan(6)

  await user.say('show me gulab jamun')
  await expect(page.getByText(`I show 6 of ${every.length} matching dishes.`)).toBeVisible()
  for (let seen = 6; seen < every.length; seen += 6) {
    await user.say('show me more')
    const now = Math.min(seen + 6, every.length)
    await expect(page.getByText(`You have now seen ${now} of ${every.length} matching dishes.`)).toBeVisible()
  }
  // Every card of every answer, not only the first four
  const groups = page.getByRole('group', { name: 'Suggestions' })
  const hidden = groups.getByRole('button', { name: /^Show \d more$/ })
  while ((await hidden.count()) > 0) await hidden.first().click()
  await expect(groups.getByRole('listitem')).toHaveCount(every.length)
  const { exchanges } = await user.api('GET', '/chat')
  const shown = exchanges.flatMap((one: { reply: { dishes: { dish: { id: string } }[] } }) => ids(one.reply.dishes))
  expect([...shown].sort()).toEqual([...every].sort())
  await user.say('show me more')
  await expect(page.getByText(`You have seen all ${every.length} matching dishes.`)).toBeVisible()
  expect((await user.cart()).item_count).toBe(0)
})

test('a dish that no longer fits is marked, and a similar one is offered', async ({ page, diner }) => {
  const user = await diner()
  await user.api('POST', '/cart/items', { dish_id: 'D0001' })
  const { dish } = (await user.cart()).items[0]
  expect(dish.jain_friendly).toBe(false)
  await script(`Find something similar to ${dish.name}`, SEARCH, 'Which one?')
  await user.go('Profile')
  await page.getByLabel('Jain').check()
  await page.getByRole('button', { name: 'Save changes' }).click()
  await expect(page.getByText('Saved. Genie uses this')).toBeVisible()
  await user.go('Cart')
  await expect(page.getByText('Does not fit your diet')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Review order' })).toBeDisabled()
  await page.getByRole('button', { name: 'Find something similar' }).click()
  await expect(page.getByText(`Find something similar to ${dish.name}`)).toBeVisible()
  await expect(page.getByLabel('Message to Genie')).toBeVisible()
})

test('a missing dish leads to alternatives, or a plain answer', async ({ page, diner }) => {
  await script('a unicorn dosa', [['search_restaurants', { query: 'unicorn dosa' }]], 'Is one of these good?')
  const user = await diner()
  await user.say('a unicorn dosa')
  await expect(page.getByRole('log')).toContainText('Would you like one of them?')
  await expect(page.getByRole('group', { name: 'Alternatives' })).toBeVisible()
})

test('a broken model and a broken server are explained', async ({ page, diner }) => {
  await script('model is down', { status: 500 })
  const user = await diner()
  await user.say('model is down')
  await expect(page.getByRole('alert')).toBeVisible()
  await script('model is down', 'Back again. What would you like?')
  await page.getByRole('button', { name: 'Ask again' }).click()
  await expect(page.getByText('Back again. What would you like?')).toBeVisible()
  await page.route('**/api/**', (route) => route.abort())
  await page.reload()
  await expect(page.getByRole('alert')).toContainText("can't reach Twiggy")
  await page.unroute('**/api/**')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('Back again. What would you like?')).toBeVisible()
})

test('the whole order works with only a keyboard', async ({ page, diner }) => {
  test.skip(test.info().project.name === 'mobile', 'phones have no Tab key')
  await script('keyboard dosa', ...ADD)
  const user = await diner()
  const tabTo = async (name: RegExp) => {
    for (let presses = 0; presses < 40; presses++) {
      await page.keyboard.press('Tab')
      const focused = page.locator(':focus')
      const label = (await focused.getAttribute('aria-label')) ?? (await focused.textContent()) ?? ''
      if (name.test(label)) {
        const outline = await focused.evaluate((element) => getComputedStyle(element).outlineStyle)
        expect(outline).toBe('solid')
        return
      }
    }
    throw new Error(`Tab never reached ${name}`)
  }
  await user.say('keyboard dosa')
  await expect(page.getByRole('button', { name: 'Place order for ₹343' })).toBeVisible()
  await page.locator('body').click({ position: { x: 5, y: 5 } })
  await tabTo(/^Place order for/)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  await tabTo(/^Cancel order/)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect((await user.orders())[0].status).toBe('PLACED')
})

test('each step of an order is pushed into the chat, without asking for it', async ({ page, diner }) => {
  test.setTimeout(75_000)
  await script('push order', ...ADD)
  await script('anything else?', 'Of course. What would you like?')
  const user = await diner()
  await user.say('push order')
  await page.getByRole('button', { name: /^Place order for/ }).click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  await user.say('anything else?')
  await expect(page.getByText('Of course.')).toBeVisible()
  await page.waitForTimeout(500)

  const asked: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'GET' && request.url().includes('/api/orders')) asked.push(request.url())
  })
  const news = page.getByRole('log').getByRole('listitem').filter({ hasText: 'Restaurant accepted your order' })
  await expect(news).toBeVisible({ timeout: 40_000 })
  await expect(news).toContainText('Chaat Hub 1')
  await expect(news).toBeInViewport()
  // After the message it followed, and the card of the order moved on as well
  await expect(page.getByRole('log').locator('> *').last()).toContainText('Restaurant accepted your order')
  await expect(page.getByRole('article').locator('[aria-current=step]')).toContainText('Accepted')
  expect(asked).toEqual([])
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${test.info().project.name}-13-live.png` })

  // Cancelled in another place: known here at once
  const [order] = await user.orders()
  await user.api('POST', `/orders/${order.order_id}/cancel`)
  await expect(page.getByRole('log').getByRole('listitem').filter({ hasText: 'Order cancelled' })).toBeVisible({
    timeout: 3_000,
  })
})

test('tracking goes on after the connection was lost', async ({ page, diner, network }) => {
  await script('lost order', ...ADD)
  const user = await diner({}, network.url)
  await user.say('lost order')
  await page.getByRole('button', { name: /^Place order for/ }).click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  network.cut()
  const [order] = await user.orders()
  await user.api('POST', `/orders/${order.order_id}/cancel`)
  await page.waitForTimeout(1_000)
  network.restore()
  await expect(page.getByRole('heading', { name: 'Order cancelled' })).toBeVisible({ timeout: 15_000 })
})

test('past orders are used only after the user allows it', async ({ page, diner }) => {
  await script('memory order', ...ADD)
  const user = await diner()
  await user.say('memory order')
  await page.getByRole('button', { name: /^Place order for/ }).click()
  await expect(page.getByRole('heading', { name: 'Order placed' })).toBeVisible()
  await page.getByRole('button', { name: 'New chat' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'New chat' }).click()
  await expect(page.getByRole('heading', { name: 'What would you like to eat?' })).toBeVisible()
  await expect(page.getByRole('button', { name: /^(Your usual|Order again)/ })).toHaveCount(0)

  await user.go('Profile')
  const allow = page.getByLabel('Let Genie use my past orders')
  await expect(allow).not.toBeChecked()
  await allow.click()
  await expect(allow).toBeChecked()
  await expect(page.getByText('1 × Mysore Masala Dosa from Chaat Hub 1', { exact: true })).toBeVisible()
  await user.go('Chat')
  await page.getByRole('button', { name: /^Order again: 1 × Mysore Masala Dosa/ }).waitFor()
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${test.info().project.name}-14-usual.png` })
  await page.getByRole('button', { name: /^Order again: 1 × Mysore Masala Dosa/ }).click()
  await expect(page.getByRole('button', { name: /^Place order for ₹343/ })).toBeVisible()
  expect(await user.orders()).toHaveLength(1) // Suggested, not ordered

  await user.go('Profile')
  await page.getByRole('button', { name: 'Forget these' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Forget them' }).click()
  await expect(page.getByText('Nothing is remembered yet.')).toBeVisible()
  await allow.click()
  await expect(allow).not.toBeChecked()
  await expect(page.getByText('Nothing is remembered yet.')).toHaveCount(0)
  expect((await user.api('GET', '/profile')).remember_orders).toBe(false)
  expect(await user.orders()).toHaveLength(1)
})

test('a first visit causes no errors', async ({ page }) => {
  const errors: string[] = []
  page.on('console', (message) => message.type() === 'error' && errors.push(message.text()))
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
  expect(errors).toEqual([])
})

test('the sign-in page works with the keyboard alone', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Email').focus()
  await page.keyboard.type('nobody@example.com')
  await page.keyboard.press('Tab')
  const password = page.getByLabel('Password')
  await expect(password).toBeFocused()
  await page.keyboard.type('some password')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Show password' })).toBeFocused()
  await page.keyboard.press('Space')
  await expect(password).toHaveAttribute('type', 'text')
  await expect(password).toHaveValue('some password')
  await expect(page.getByRole('button', { name: 'Hide password' })).toBeFocused()

  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeFocused()
  await page.keyboard.press('Tab')
  const opener = page.getByRole('button', { name: 'Privacy & demo details' })
  const details = page.getByRole('group', { name: 'Demo environment' })
  await expect(opener).toBeFocused()
  await expect(details).toBeHidden()
  for (const leave of [
    () => page.keyboard.press('Escape'),
    async () => {
      await page.keyboard.press('Tab')
      await expect(page.getByRole('button', { name: 'Close details' })).toBeFocused()
      await page.keyboard.press('Enter')
    },
  ]) {
    await page.keyboard.press('Enter')
    await expect(details).toBeVisible()
    await expect(opener).toHaveAttribute('aria-expanded', 'true')
    await leave()
    await expect(details).toBeHidden()
    await expect(opener).toBeFocused()
  }
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Tell us how you eat' })).toBeFocused()
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0)
  await page.getByRole('button', { name: 'Sign in' }).press('Enter')
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeFocused()

  // Enter sends the form, and the password is hidden again.
  await password.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('alert')).toContainText('do not match')
  await expect(password).toHaveAttribute('type', 'password')
})
