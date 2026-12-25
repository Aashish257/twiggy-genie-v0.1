import net from 'node:net'
import type { AddressInfo } from 'node:net'
import { test as base, expect, type Page } from '@playwright/test'

export { expect }

const WEB = process.env.WEB_URL!
export const APP = { 'X-Twiggy-App': '1' }

export type Step = string | [string, object][] | { status: number } | { text: string; seconds: number }

/** Decide what the scripted model answers to one exact message. */
export async function script(message: string, ...steps: Step[]) {
  await fetch(`${process.env.MODEL_URL}/script`, {
    method: 'POST',
    body: JSON.stringify({ message, steps }),
  })
}

export const SEARCH: Step = [['search_restaurants', { query: 'masala dosa' }]]
/** Puts Mysore Masala Dosa (D0001, ₹343) of Chaat Hub 1 in the cart. */
export const ADD: Step[] = [
  [
    ['search_restaurants', { query: 'Chaat Hub 1' }],
    ['get_menu', { restaurant_id: 'R001' }],
  ],
  [['add_to_cart', { dish_id: 'D0001' }]],
  [['preview_order', {}]],
]

/** A real network that can be cut: a TCP relay in front of the web server. */
class Network {
  url = ''
  private open = new Set<net.Socket>()
  private server = net.createServer((client) => {
    if (this.isCut) {
      client.destroy()
      return
    }
    const upstream = net.connect(Number(new URL(WEB).port), '127.0.0.1')
    for (const [from, to] of [[client, upstream], [upstream, client]]) {
      this.open.add(from)
      from.on('data', (data) => {
        if (from === client && this.cutOn && data.includes(this.cutOn)) {
          // Optionally let the request through, so that only its answer is lost.
          if (this.deliver) upstream.write(data)
          setTimeout(() => this.cut(), this.deliver ? 40 : 0)
        } else {
          to.write(data)
        }
      })
      from.on('error', () => {})
      from.on('close', () => (this.open.delete(from), to.destroy()))
    }
  })
  private isCut = false
  private cutOn = ''
  private deliver = false

  async start() {
    await new Promise<void>((done) => this.server.listen(0, '127.0.0.1', done))
    this.url = `http://127.0.0.1:${(this.server.address() as AddressInfo).port}`
  }
  cut() {
    this.isCut = true
    this.cutOn = ''
    for (const socket of this.open) socket.destroy()
  }
  /** Cut as soon as a request that contains this text is sent. */
  cutWhenSent(text: string, { deliver }: { deliver: boolean }) {
    this.cutOn = text
    this.deliver = deliver
  }
  restore() {
    this.isCut = false
  }
  stop() {
    this.cut()
    this.server.close()
  }
}

interface Who {
  diet?: string
  allergens?: string[]
  city?: string
  budget?: number
}

/** A new customer, already signed in, and the requests to check what really happened. */
export class Diner {
  readonly page: Page
  readonly token: string
  constructor(page: Page, token: string) {
    this.page = page
    this.token = token
  }

  async api(method: string, path: string, body?: object) {
    const response = await fetch(`${WEB}/api${path}`, {
      method,
      headers: { Authorization: `Bearer ${this.token}`, 'Content-Type': 'application/json' },
      body: body && JSON.stringify(body),
    })
    if (!response.ok) throw new Error(`${path}: ${response.status} ${await response.text()}`)
    return response.status === 204 ? null : response.json()
  }
  orders = async () => (await this.api('GET', '/orders')).items
  cart = () => this.api('GET', '/cart')

  async say(message: string) {
    await this.page.getByLabel('Message to Genie').fill(message)
    await this.page.keyboard.press('Enter')
  }
  /** Goes to a page with the navigation that this screen size has. */
  async go(name: string) {
    await this.page.getByRole('navigation').getByRole('link', { name }).click()
  }
}

export const test = base.extend<{
  network: Network
  diner: (who?: Who, url?: string) => Promise<Diner>
}>({
  // oxlint-disable-next-line no-empty-pattern -- Playwright insists on this form.
  network: async ({}, provide) => {
    const network = new Network()
    await network.start()
    await provide(network)
    network.stop()
  },
  diner: async ({ page, context }, provide) => {
    await provide(async (who = {}, url = WEB) => {
      const response = await fetch(`${WEB}/api/eval/token`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ diet: 'nonveg', city: 'Bengaluru', allergens: [], ...who }),
      })
      const { token } = await response.json()
      await context.addCookies([
        {
          name: 'twiggy_session',
          value: token,
          domain: '127.0.0.1',
          path: '/api',
          httpOnly: true,
          sameSite: 'Strict',
        },
      ])
      await page.goto(url)
      await expect(page.getByRole('heading', { name: 'What would you like to eat?' })).toBeVisible()
      return new Diner(page, token)
    })
  },
})
