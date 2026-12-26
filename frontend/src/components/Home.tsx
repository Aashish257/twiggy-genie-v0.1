import { useCallback, useEffect, useRef, useState } from 'react'
import type { Profile } from '../types.ts'
import { useCart } from '../useCart.ts'
import { useChat } from '../useChat.ts'
import { useMemory } from '../useMemory.ts'
import { useOrders } from '../useOrders.ts'
import { count, isActive, ORDER_HEADLINES, rupees } from '../words.ts'
import { CartPanel } from './CartPanel.tsx'
import { ChatPanel } from './ChatPanel.tsx'
import { DemoPopover } from './DemoDetails.tsx'
import { BagIcon, ChatIcon, InfoIcon, Logo, ReceiptIcon, UserIcon } from './icons.tsx'
import { OrdersPage } from './OrdersPage.tsx'
import { ProfilePage } from './ProfilePage.tsx'
import { Button, QuestionDialog } from './ui.tsx'

const PAGES = [
  { path: '', label: 'Chat', title: 'Chat', Icon: ChatIcon },
  { path: 'cart', label: 'Cart', title: 'Your cart', Icon: BagIcon },
  { path: 'orders', label: 'Orders', title: 'Your orders', Icon: ReceiptIcon },
  { path: 'profile', label: 'Profile', title: 'Your profile', Icon: UserIcon },
]

const currentPath = () => {
  const path = location.hash.replace(/^#\/?/, '')
  return PAGES.some((page) => page.path === path) ? path : ''
}

interface Props {
  profile: Profile
  onProfile: (profile: Profile) => void
  onSignOut: () => Promise<void>
}

export function Home({ profile, onProfile, onSignOut }: Props) {
  const [path, setPath] = useState(currentPath)
  const [restarting, setRestarting] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const cart = useCart()
  // Lets a step of an order appear in the chat at the point where it happened
  const chatLength = useRef(0)
  const orders = useOrders(chatLength)
  const memory = useMemory(profile.remember_orders, orders.total)
  const refreshCart = cart.refresh
  const refreshOrders = orders.refresh
  const onChanged = useCallback(() => {
    void refreshCart()
    void refreshOrders()
  }, [refreshCart, refreshOrders])
  const chat = useChat({ onChanged, loadOrders: refreshOrders })
  const loadChat = chat.load
  const length = chat.exchanges?.length ?? 0
  useEffect(() => {
    chatLength.current = length
  }, [length])

  useEffect(() => {
    onChanged()
    void loadChat()
  }, [onChanged, loadChat])

  useEffect(() => {
    const move = () => {
      setPath(currentPath())
      heading.current?.focus()
    }
    // Another tab or a long pause may have changed things.
    const back = () => {
      if (!document.hidden) onChanged()
    }
    window.addEventListener('hashchange', move)
    window.addEventListener('online', back)
    document.addEventListener('visibilitychange', back)
    return () => {
      window.removeEventListener('hashchange', move)
      window.removeEventListener('online', back)
      document.removeEventListener('visibilitychange', back)
    }
  }, [onChanged])

  const page = PAGES.find((one) => one.path === path)!
  useEffect(() => {
    document.title = page.path ? `${page.title}, Twiggy Genie` : 'Twiggy Genie'
  }, [page])
  const items = cart.cart?.item_count ?? 0
  // Two columns of settings need more room than a list or a chat.
  const width = path === 'profile' ? 'max-w-6xl' : 'max-w-4xl'
  const active = orders.orders?.find((order) => isActive(order.status))
  const links = (className: string) =>
    PAGES.map(({ path: to, label, Icon }) => (
      <a
        key={to}
        href={`#/${to}`}
        aria-current={to === path ? 'page' : undefined}
        // On a wide screen the cart is beside the chat.
        className={`${className} ${to === 'cart' && !path ? 'lg:hidden' : ''}`}
      >
        <span className="relative">
          <Icon />
          {to === 'cart' && items > 0 && (
            <span
              aria-hidden="true"
              className="absolute -top-1 left-3.5 min-w-4 rounded-full bg-brand px-1 text-center text-xs leading-4 font-bold text-white"
            >
              {items}
            </span>
          )}
        </span>
        {label}
        {to === 'cart' && items > 0 && <span className="sr-only">, {count(items, 'item')}</span>}
      </a>
    ))

  // Every scrolling area is `relative`. Otherwise the hidden labels in it (sr-only) lengthen the page.
  return (
    <div className="flex h-dvh flex-col">
      <header className="flex min-h-16 shrink-0 items-center gap-2 border-b border-line bg-paper px-4 sm:gap-4 lg:min-h-18 lg:px-6">
        <a href="#/" className="flex min-h-11 shrink-0 items-center gap-2.5 text-lg font-bold lg:text-xl">
          <Logo /> Twiggy Genie
        </a>
        <section
          aria-label="About this demo"
          className="ml-auto border-line sm:ml-0 sm:border-l sm:pl-3"
        >
          <DemoPopover className="flex min-h-11 items-center gap-2 text-left text-xs leading-tight sm:text-sm">
            <InfoIcon className="shrink-0 text-muted max-[22rem]:hidden" />
            <span>
              <span className="block font-semibold xl:inline">Demo mode</span>
              <span className="hidden xl:inline"> · </span>
              <span className="underline underline-offset-4">Simulated orders only</span>
            </span>
          </DemoPopover>
        </section>
        <nav aria-label="Main" className="ml-auto hidden items-center gap-1 sm:flex">
          {links(
            'flex min-h-11 items-center gap-2 rounded-lg px-3 font-semibold text-muted hover:text-ink aria-[current]:bg-brand-soft aria-[current]:text-brand-strong',
          )}
        </nav>
      </header>

      <div className="flex min-h-0 grow">
        <main className="flex min-h-0 min-w-0 grow flex-col">
          {/* The same gutter as the scrolling part below, so that both have one right edge. */}
          <div className="shrink-0 overflow-hidden [scrollbar-gutter:stable]">
            <div
              className={`mx-auto flex w-full ${width} items-center justify-between gap-3 px-4 ${path ? `pt-6 sm:pt-8 ${path === 'profile' ? 'pb-1' : 'pb-4'}` : chat.exchanges?.length || active ? 'min-h-11 pt-2' : ''}`}
            >
              <h1 ref={heading} tabIndex={-1} className={path ? 'text-2xl font-bold tracking-tight sm:text-3xl' : 'sr-only'}>
                {page.title}
              </h1>
              {!path && active && (
                <a
                  href="#/orders"
                  className="inline-flex min-h-11 items-center gap-2 font-semibold text-placed underline underline-offset-4"
                >
                  <ReceiptIcon className="shrink-0" />
                  {ORDER_HEADLINES[active.status]}, {rupees(active.total)}
                </a>
              )}
              {!path && !!chat.exchanges?.length && (
                <Button
                  look="quiet"
                  className="ml-auto shrink-0 px-0!"
                  disabled={chat.waiting}
                  onClick={() => setRestarting(true)}
                >
                  New chat
                </Button>
              )}
            </div>
          </div>
          {/* The chat stays in the page, so a message being typed survives a look at the cart. */}
          <div className={path ? 'hidden' : 'flex min-h-0 grow flex-col'}>
            <ChatPanel
              visible={!path}
              chat={chat}
              cart={cart}
              orders={orders}
              profile={profile}
              usual={memory.orders?.[0]}
            />
          </div>
          {path && (
            <div className="relative min-h-0 grow overflow-y-auto [scrollbar-gutter:stable]">
              <div className={`mx-auto ${width} px-4 pb-8`}>
                {path === 'cart' && (
                  <div className="rounded-2xl border border-line bg-paper p-4 sm:p-6">
                    <CartPanel
                      actions={cart}
                      chat={chat}
                      profile={profile}
                      onChat={() => (location.hash = '#/')}
                    />
                  </div>
                )}
                {path === 'orders' && <OrdersPage actions={orders} />}
                {path === 'profile' && (
                  <ProfilePage
                    profile={profile}
                    memory={memory}
                    onProfile={onProfile}
                    onSignOut={onSignOut}
                    onSaved={(saved) => {
                      onProfile(saved)
                      onChanged()
                    }}
                  />
                )}
              </div>
            </div>
          )}
        </main>
        {!path && (
          <aside
            aria-labelledby="cart-title"
            className="relative hidden w-88 shrink-0 overflow-y-auto border-l border-line bg-paper p-6 lg:block 2xl:w-104"
          >
            <h2 id="cart-title" className="mb-4 text-2xl font-bold tracking-tight">
              Your cart
            </h2>
            <CartPanel
              actions={cart}
              chat={chat}
              profile={profile}
              onChat={() => (location.hash = '#/')}
            />
          </aside>
        )}
      </div>

      <nav
        aria-label="Main"
        // An open keyboard leaves too little height for this and the messages.
        className="grid shrink-0 grid-cols-4 border-t border-line bg-paper pb-[env(safe-area-inset-bottom)] sm:hidden [@media(max-height:28rem)]:hidden"
      >
        {links(
          'flex min-h-14 flex-col items-center justify-center gap-0.5 text-sm font-semibold text-muted aria-[current]:text-brand-strong',
        )}
      </nav>

      {cart.question && <QuestionDialog question={cart.question} onClose={cart.closeQuestion} />}
      {restarting && (
        <QuestionDialog
          onClose={() => setRestarting(false)}
          question={{
            title: 'Start a new chat?',
            text: 'Genie forgets this conversation. Your cart and orders stay.',
            accept: 'New chat',
            onAccept: () => void chat.startOver(),
          }}
        />
      )}
    </div>
  )
}
