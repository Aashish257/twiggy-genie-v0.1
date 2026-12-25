import { useState } from 'react'
import type { CartActions } from '../useCart.ts'
import type { Chat } from '../useChat.ts'
import type { Profile } from '../types.ts'
import { ALLERGEN_NOTE, contents, count, problemText, rupees, statedRules } from '../words.ts'
import { BagIcon } from './icons.tsx'
import { Stepper } from './Stepper.tsx'
import { Button, Notice, QuestionDialog, Spinner, VegMark } from './ui.tsx'

interface Props {
  actions: CartActions
  chat: Chat
  profile: Profile
  /** Shows the chat, where the review appears */
  onChat: () => void
}

export function CartPanel({ actions, chat, profile, onChat }: Props) {
  const [clearing, setClearing] = useState(false)
  const { cart, error, busyDish } = actions

  const ask = (message: string, review = false) => {
    onChat()
    void chat.send(message, review ? { review_order: true } : {})
  }

  if (!cart) {
    return error ? (
      <Notice
        action={
          <Button look="secondary" onClick={() => void actions.refresh()}>
            Try again
          </Button>
        }
      >
        {error}
      </Notice>
    ) : (
      <p role="status" className="flex items-center gap-2 text-muted">
        <Spinner /> Loading your cart
      </p>
    )
  }

  if (cart.items.length === 0) {
    return (
      <div className="flex flex-col items-center py-10 text-center">
        <BagIcon className="size-10 text-control" />
        <p className="mt-3 font-semibold">Your cart is empty</p>
        <p className="mt-1 text-muted">Add a suggested dish, or tell Genie what you feel like.</p>
        {error && (
          <div className="mt-4 text-left">
            <Notice>{error}</Notice>
          </div>
        )}
      </div>
    )
  }

  const stated = statedRules(cart.limits, profile)

  return (
    <div>
      <p className="font-semibold">{cart.restaurant?.name}</p>
      <ul className="mt-2 divide-y divide-line">
        {cart.items.map(({ dish, quantity, line_total, unavailable_reasons }) => (
          <li key={dish.id} className="py-3">
            <div className="flex items-start gap-2">
              <span className="mt-1">
                <VegMark type={dish.veg_type} />
              </span>
              <span className="min-w-0 grow">
                {dish.name}
                <span className="block text-sm text-muted">{contents(dish)}</span>
              </span>
              <span className="font-semibold tabular-nums">{rupees(line_total)}</span>
            </div>
            <div className="mt-2 flex items-center justify-between gap-3 pl-6">
              <span className="text-sm text-muted tabular-nums">{rupees(dish.price)} each</span>
              <Stepper
                dish={dish}
                quantity={quantity}
                busy={busyDish === dish.id}
                disabled={busyDish !== null || chat.waiting}
                onChange={(next) => void actions.setQuantity(dish, next)}
              />
            </div>
            {unavailable_reasons.length > 0 && (
              <div className="mt-2">
                <Notice
                  action={
                    <Button
                      look="secondary"
                      disabled={chat.waiting}
                      onClick={() => ask(`Find something similar to ${dish.name}`)}
                    >
                      Find something similar
                    </Button>
                  }
                >
                  {unavailable_reasons.map((reason) => (
                    <p key={reason}>{problemText(reason)}</p>
                  ))}
                </Notice>
              </div>
            )}
          </li>
        ))}
      </ul>

      {error && <Notice>{error}</Notice>}
      {cart.problems.includes('over_request_limit') && (
        <Notice>{problemText('over_request_limit')}</Notice>
      )}
      {cart.problems.includes('unverified_allergy') && (
        <Notice>
          {problemText('unverified_allergy')} Emptying the cart starts a new order without this.
        </Notice>
      )}

      <dl className="mt-1 border-t border-line pt-3">
        <div className="flex justify-between text-lg font-bold">
          <dt>Total</dt>
          <dd className="tabular-nums">{rupees(cart.total)}</dd>
        </div>
        {cart.eta_minutes !== null && (
          <div className="flex justify-between text-muted">
            <dt>Delivery time</dt>
            <dd>about {cart.eta_minutes} min</dd>
          </div>
        )}
      </dl>
      {stated.length > 0 && (
        <p className="mt-1 text-sm text-muted">For this order: {stated.join(', ')}</p>
      )}
      <p className="mt-1 text-sm text-muted">{ALLERGEN_NOTE}</p>
      <Button
        className="mt-4 w-full"
        disabled={!cart.ready_for_preview || busyDish !== null}
        busy={chat.waiting}
        onClick={() => ask('Review my order', true)}
      >
        Review order
      </Button>
      <p className="mt-2 text-center text-sm text-muted">Nothing is ordered until you confirm.</p>
      <div className="text-center">
        <Button
          look="quiet"
          disabled={busyDish !== null || chat.waiting}
          onClick={() => setClearing(true)}
        >
          Empty cart
        </Button>
      </div>
      {clearing && (
        <QuestionDialog
          onClose={() => setClearing(false)}
          question={{
            title: 'Empty your cart?',
            text: `This removes ${count(cart.item_count, 'item')} and the limits you set for this order.`,
            accept: 'Empty cart',
            onAccept: () => void actions.clear(),
          }}
        />
      )}
    </div>
  )
}
