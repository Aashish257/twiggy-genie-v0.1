import { matchesCart } from '../useCart.ts'
import type { Cart, ChatReply, Preview, Profile } from '../types.ts'
import type { Chat } from '../useChat.ts'
import { ALLERGEN_NOTE, clock, contents, rupees, statedRules } from '../words.ts'
import { AlertIcon, ClockIcon, PinIcon } from './icons.tsx'
import { Button } from './ui.tsx'

interface Props {
  preview: Preview
  reply: ChatReply
  /** False once the chat has moved on */
  current: boolean
  cart: Cart | null
  profile: Profile
  chat: Chat
}

export function PreviewCard({ preview, reply, current, cart, profile, chat }: Props) {
  const changed = current && !reply.uncertain && !matchesCart(preview, cart)
  const approving = reply.awaiting === 'budget_approval'
  const review = () => chat.send('Review my order', { review_order: true })
  const stated = statedRules(preview.limits, profile)
  const confirm = () => chat.send('Yes', { confirms: preview.ref })

  return (
    <div
      role="group"
      data-to-confirm={current || undefined}
      aria-label={current ? 'Order to confirm' : 'Earlier order summary'}
      className={`max-w-2xl rounded-2xl border-2 bg-card ${current ? 'border-brand' : 'border-line'}`}
    >
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 px-4 pt-4">
        <h3 className="text-lg font-bold">
          {current ? 'Check your order' : 'Earlier order summary'}
        </h3>
        {current && (
          <p className="font-semibold text-brand-strong">
            {reply.uncertain ? 'Not known yet if placed' : 'Not placed yet'}
          </p>
        )}
      </header>
      <div className="px-4 pb-4">
        <p className="text-muted">{preview.restaurant.name}</p>
        <table className="mt-3 w-full">
          <caption className="sr-only">Dishes and prices</caption>
          <thead className="sr-only">
            <tr>
              <th scope="col">Dish</th>
              <th scope="col">Price</th>
            </tr>
          </thead>
          <tbody>
            {preview.items.map((item) => (
              <tr key={item.dish.id} className="align-top">
                <td className="py-1.5 pr-3">
                  {item.dish.name}
                  <span className="block text-sm text-muted tabular-nums">
                    {item.quantity} × {rupees(item.dish.price)}
                  </span>
                  <span
                    className={`block text-sm ${item.dish.allergens.length ? 'font-semibold' : 'text-muted'}`}
                  >
                    {contents(item.dish)}
                  </span>
                </td>
                <td className="py-1.5 text-right tabular-nums">{rupees(item.line_total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-line text-lg font-bold">
              <th scope="row" className="pt-2 text-left">
                Total to pay
              </th>
              <td className="pt-2 text-right tabular-nums">{rupees(preview.total)}</td>
            </tr>
          </tfoot>
        </table>
        <p className="text-sm text-muted">Simulated order, nothing is paid. No other charges are added. {ALLERGEN_NOTE}</p>
        {stated.length > 0 && <p className="mt-1 text-sm">For this order: {stated.join(', ')}</p>}
        <ul className="mt-2 space-y-1 sm:mt-3 sm:space-y-1.5">
          <li className="flex gap-2">
            <ClockIcon className="mt-0.5 size-5 shrink-0 text-muted" />
            About {preview.eta_minutes} minutes
          </li>
          <li className="flex gap-2">
            <PinIcon className="mt-0.5 size-5 shrink-0 text-muted" />
            <span className="min-w-0 break-words">
              {preview.delivery_address ? `${preview.delivery_address}, ` : ''}
              {preview.delivery_city}
              {!preview.delivery_address && (
                <a href="#/profile" className="-my-2.5 ml-2 inline-flex min-h-11 items-center text-brand-strong underline underline-offset-4">
                  Add your address
                </a>
              )}
            </span>
          </li>
        </ul>

        {current && !changed && !reply.uncertain && preview.approvals_needed.length > 0 && (
          <div className="mt-3 flex gap-2 rounded-lg bg-caution-soft p-3 text-caution sm:mt-4">
            <AlertIcon className="mt-0.5 size-5 shrink-0" />
            <div>
              {preview.approvals_needed.includes('over_default_budget') && (
                <p>
                  This is over your usual budget
                  {profile.default_budget !== null && ` of ${rupees(profile.default_budget)}`}.
                </p>
              )}
              {preview.approvals_needed.includes('over_2000') && <p>This is over ₹2,000.</p>}
              {!approving && <p>We'll ask you once more before it is placed.</p>}
            </div>
          </div>
        )}

        {current && (
          // Stays in sight on a small screen, while the order scrolls behind it.
          <div className="sticky bottom-0 -mx-4 mt-2 rounded-b-2xl border-t border-line bg-card px-4 py-2 sm:mt-3">
            {reply.uncertain ? (
              <Button
                className="w-full"
                busy={chat.waiting}
                onClick={() => chat.send('Check my order', { review_order: true })}
              >
                Check what happened
              </Button>
            ) : changed ? (
              <>
                <p className="mb-3 text-caution">Your cart has changed since this was made.</p>
                <Button className="w-full" busy={chat.waiting} onClick={review}>
                  Review the new order
                </Button>
              </>
            ) : (
              <>
                <div className="flex gap-3">
                  <Button className="grow" busy={chat.waiting} onClick={confirm}>
                    {approving
                      ? `Approve ${rupees(preview.total)} and place order`
                      : preview.approvals_needed.length > 0
                        ? 'Continue'
                        : `Place order for ${rupees(preview.total)}`}
                  </Button>
                  <Button
                    look="secondary"
                    className="shrink-0"
                    disabled={chat.waiting}
                    onClick={() => chat.send('No')}
                  >
                    Not now
                  </Button>
                </div>
              </>
            )}
          </div>
        )}
        {current && !changed && !reply.uncertain && (
          <p className="text-sm text-muted">
            Prices are held until {clock(preview.expires_at)}. After that we check them again.
          </p>
        )}
      </div>
    </div>
  )
}
