import { Fragment, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import type { CartActions } from '../useCart.ts'
import type { Chat, Current, Exchange, Step } from '../useChat.ts'
import type { OrderActions, OrderNews } from '../useOrders.ts'
import type { Profile, RememberedOrder } from '../types.ts'
import { clock, ideas, ORDER_HEADLINES, orderInWords, stepText } from '../words.ts'
import { DishCards } from './DishCards.tsx'
import { AlertIcon, CheckIcon, ReceiptIcon, SendIcon } from './icons.tsx'
import { OrderCard } from './OrderCard.tsx'
import { PreviewCard } from './PreviewCard.tsx'
import { Button, Notice, Spinner } from './ui.tsx'

interface Props {
  chat: Chat
  cart: CartActions
  orders: OrderActions
  profile: Profile
}

interface PanelProps extends Props {
  visible: boolean
  /** What the user orders most, or ordered last, if they let Genie remember that */
  usual?: RememberedOrder
}

export function ChatPanel({ visible, chat, cart, orders, profile, usual }: PanelProps) {
  const { exchanges, current, waiting } = chat
  const scroller = useRef<HTMLDivElement>(null)
  const atEnd = useRef(true)
  const count = exchanges?.length ?? 0
  const sending = current?.request.request_id

  // Whatever button sent it, a new message brings the user back to the newest part. So does
  // returning from another page, because a hidden element forgets its scroll position.
  useLayoutEffect(() => {
    if (visible) atEnd.current = true
  }, [sending, visible])

  // Follow the conversation, unless the user has scrolled up to read something. A long answer is
  // shown from its beginning.
  useLayoutEffect(() => {
    const element = scroller.current
    if (!element || !atEnd.current) return
    const latest = element.querySelector('[role=log]')?.lastElementChild
    // An order to confirm comes first, unless there is something to read above it.
    const order = exchanges?.at(-1)?.reply.note ? null : latest?.querySelector('[data-to-confirm]')
    const last = order && latest!.clientHeight > element.clientHeight ? order : latest
    const start = last
      ? last.getBoundingClientRect().top - element.getBoundingClientRect().top + element.scrollTop
      : Infinity
    element.scrollTop = Math.min(element.scrollHeight, start - 16)
  }, [exchanges, count, current, chat.foundOrder, cart.error, orders.news, visible])

  const send = (message: string) => void chat.send(message)

  return (
    <div className="flex min-h-0 grow flex-col">
      <div
        ref={scroller}
        onScroll={({ currentTarget: at }) => {
          if (at.clientHeight)
            atEnd.current = at.scrollHeight - at.scrollTop - at.clientHeight < 80
        }}
        className="relative min-h-0 grow overflow-y-auto [scrollbar-gutter:stable]"
      >
        <div className="mx-auto max-w-3xl space-y-6 px-4 py-6">
          {chat.loadFailed && (
            <Notice
              action={
                <Button look="secondary" onClick={() => void chat.load()}>
                  Try again
                </Button>
              }
            >
              We couldn't load your chat.
            </Notice>
          )}
          {!exchanges && !chat.loadFailed && (
            <p role="status" className="flex items-center gap-2 text-muted">
              <Spinner /> Loading your chat
            </p>
          )}
          {exchanges?.length === 0 && !current && !chat.foundOrder && (
            <Welcome ideas={ideas(profile)} usual={usual} onPick={send} />
          )}
          {!!exchanges?.length && <h2 className="sr-only">Conversation</h2>}
          <div role="log" aria-label="Chat with Genie" aria-busy={waiting} className="space-y-6">
            {exchanges?.map((exchange, index) => (
              <Fragment key={exchange.request_id}>
                <Answered
                  exchange={exchange}
                  latest={index === count - 1 && !current && !chat.foundOrder}
                  chat={chat}
                  cart={cart}
                  orders={orders}
                  profile={profile}
                />
                <News news={orders.news.filter(({ after }) => after === index + 1)} />
              </Fragment>
            ))}
            <News news={count === 0 ? orders.news : []} />
            {chat.foundOrder && (
              <Genie>
                <p>We lost the connection, but your order went through.</p>
                <OrderCard order={chat.foundOrder} actions={orders} />
              </Genie>
            )}
            {current && <Unanswered current={current} chat={chat} />}
          </div>
          {cart.error && <Notice>{cart.error}</Notice>}
        </div>
      </div>
      <Composer cloud={chat.cloud} waiting={waiting} ready={exchanges !== null} onSend={send} />
    </div>
  )
}

/** Steps of an order, at the point of the chat where they happened */
function News({ news }: { news: OrderNews[] }) {
  if (!news.length) return null
  return (
    <ul className="space-y-1">
      {news.map(({ key, order, status, at }) => (
        <li key={key} className="flex items-start gap-2 text-placed">
          <ReceiptIcon className="mt-0.5 size-5 shrink-0" />
          <span>
            <span className="font-semibold">{ORDER_HEADLINES[status] ?? status}</span>{' '}
            <span className="text-sm text-muted">
              {order.restaurant_name}, {clock(at)}
            </span>
          </span>
        </li>
      ))}
    </ul>
  )
}

interface WelcomeProps {
  ideas: string[]
  usual?: RememberedOrder
  onPick: (idea: string) => void
}

function Welcome({ ideas, usual, onPick }: WelcomeProps) {
  return (
    <section className="py-4 sm:py-10">
      <h2 className="text-2xl font-bold text-balance sm:text-3xl">What would you like to eat?</h2>
      <p className="mt-2 max-w-prose text-muted">
        Describe it in your own words. Mention a budget, a time or anything to avoid, and Genie keeps
        to it.
      </p>
      {usual && (
        <Button
          className="mt-6 py-2 text-left"
          onClick={() => onPick(`My usual from ${usual.restaurant_name}, please`)}
        >
          {usual.times > 1 ? 'Your usual' : 'Order again'}: {orderInWords(usual)}
        </Button>
      )}
      <h3 className="mt-6 text-sm font-semibold text-muted">Try one of these</h3>
      <ul className="mt-2 flex flex-col items-start gap-2 sm:flex-row sm:flex-wrap">
        {ideas.map((idea) => (
          <li key={idea}>
            <Button look="secondary" className="text-left font-medium" onClick={() => onPick(idea)}>
              {idea}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Mine({ children }: { children: ReactNode }) {
  return (
    <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-ink px-4 py-2.5 break-words whitespace-pre-wrap text-white">
      <span className="sr-only">You: </span>
      {children}
    </p>
  )
}

function Genie({ children }: { children: ReactNode }) {
  return (
    <div className="space-y-3">
      <span className="sr-only">Genie:</span>
      {children}
    </div>
  )
}

const Text = ({ children }: { children: string }) => (
  <p className="max-w-prose break-words whitespace-pre-line">{children}</p>
)

interface AnsweredProps extends Props {
  exchange: Exchange
  latest: boolean
}

function Answered({ exchange, latest, chat, cart, orders, profile }: AnsweredProps) {
  const { message, reply } = exchange
  return (
    <div className="space-y-4">
      <Mine>{message}</Mine>
      <Genie>
        {reply.tool_calls.length > 0 && (
          <details className="text-sm text-muted">
            <summary className="-my-2 inline-flex min-h-11 items-center underline decoration-line underline-offset-4">
              What Genie did
            </summary>
            <Steps steps={reply.tool_calls} />
          </details>
        )}
        {reply.note &&
          (reply.error && reply.error !== 'preview_outdated' ? (
            <Notice
              action={
                latest &&
                !reply.preview && (
                  <Button look="secondary" onClick={() => void chat.send(message)}>
                    Ask again
                  </Button>
                )
              }
            >
              <Text>{reply.note}</Text>
            </Notice>
          ) : (
            <Text>{reply.note}</Text>
          ))}
        {reply.dishes.length > 0 && <DishCards reply={reply} cart={cart} />}
        {reply.preview && (
          <PreviewCard
            preview={reply.preview}
            reply={reply}
            current={latest}
            cart={cart.cart}
            profile={profile}
            chat={chat}
          />
        )}
        {reply.order && <OrderCard order={reply.order} actions={orders} />}
      </Genie>
    </div>
  )
}

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ul className="mt-1 space-y-1 text-sm text-muted">
      {steps.map(({ tool, ok }, index) => (
        <li key={index} className="flex items-center gap-2">
          {ok === null ? (
            <Spinner />
          ) : ok ? (
            <CheckIcon className="size-4 text-placed" />
          ) : (
            <AlertIcon className="size-4 text-caution" />
          )}
          {stepText(tool, ok)}
        </li>
      ))}
    </ul>
  )
}

function Unanswered({ current, chat }: { current: Current; chat: Chat }) {
  const { request, steps, draft, state } = current
  const ordering = !!request.confirms
  return (
    <div className="space-y-4">
      {request.message && <Mine>{request.message}</Mine>}
      <Genie>
        {steps.length > 0 && <Steps steps={steps} />}
        {draft && <Text>{draft}</Text>}
        {state === 'answering' && !draft && steps.every((step) => step.ok !== null) && (
          <p className="flex items-center gap-2 text-muted">
            <Spinner /> {steps.length ? 'Genie is writing' : 'Genie is on it'}
          </p>
        )}
        {state === 'reconnecting' && (
          <p role="status" className="flex items-center gap-2 text-caution">
            <Spinner />
            {ordering ? 'Connection lost. Checking your order' : 'Connection lost. Reconnecting'}
          </p>
        )}
        {state === 'unsent' && (
          <Notice
            action={
              <>
                <Button onClick={() => void chat.sendAgain()}>Send again</Button>
                <Button look="secondary" onClick={chat.dismiss}>
                  Dismiss
                </Button>
              </>
            }
          >
            {ordering
              ? 'The connection failed. No order was placed.'
              : 'The connection failed, so Genie did not answer this.'}
          </Notice>
        )}
        {state === 'unknown' && (
          <Notice action={<Button onClick={() => void chat.checkAgain()}>Check again</Button>}>
            {ordering
              ? "We can't reach Twiggy, so we don't know yet if your order was placed. It will not be sent twice."
              : "We can't reach Twiggy. Check your connection."}
          </Notice>
        )}
        {state === 'refused' && (
          <Notice
            action={
              <Button look="secondary" onClick={() => (chat.dismiss(), void chat.load())}>
                Refresh chat
              </Button>
            }
          >
            {current.problem}
          </Notice>
        )}
      </Genie>
    </div>
  )
}

interface ComposerProps {
  waiting: boolean
  ready: boolean
  cloud: string[]
  onSend: (message: string) => void
}

function Composer({ waiting, ready, cloud, onSend }: ComposerProps) {
  const [text, setText] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  const blocked = waiting || !ready

  useEffect(() => {
    // Grow with the text, up to a few lines.
    const element = input.current!
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight + 2, 144)}px`
  }, [text])

  const submit = (event?: FormEvent) => {
    event?.preventDefault()
    if (!text.trim() || blocked) return
    onSend(text.trim())
    setText('')
    input.current?.focus()
  }

  return (
    <form onSubmit={submit} className="shrink-0 overflow-hidden border-t border-line bg-card py-3 [scrollbar-gutter:stable]">
      <div className="mx-auto flex max-w-3xl items-end gap-2 px-4">
        <label htmlFor="message" className="sr-only">
          Message to Genie
        </label>
        <textarea
          id="message"
          ref={input}
          rows={1}
          maxLength={1000}
          value={text}
          placeholder="What would you like to eat?"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              submit()
            }
          }}
          className="min-h-11 grow resize-none rounded-lg border border-control bg-card px-3 py-2 placeholder:text-muted"
        />
        <Button type="submit" disabled={blocked || !text.trim()} aria-label="Send" className="w-11 shrink-0 px-0!">
          <SendIcon />
        </Button>
      </div>
      {cloud.length > 0 && (
        <p className="mx-auto mt-2 max-w-3xl px-4 text-sm text-muted">
          Demo: {cloud.join(' and ')} reads your messages. Google may keep them and people may read them. Use made-up details only.
        </p>
      )}
      <p role="status" className="sr-only">
        {waiting ? 'Genie is answering' : ''}
      </p>
    </form>
  )
}
