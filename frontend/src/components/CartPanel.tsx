import { useState } from 'react'
import type { CartActions } from '../useCart.ts'
import type { Chat } from '../useChat.ts'
import type { Profile } from '../types.ts'
import { dishPhoto, PHOTO_NOTE } from '../photos.ts'
import { ALLERGEN_NOTE, contents, count, problemText, rupees, statedRules } from '../words.ts'
import { DishPicture } from './DishPicture.tsx'
import { BagIcon, ClockIcon } from './icons.tsx'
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

  const stated = statedRules(cart.limits, profile)

  if (cart.items.length === 0) {
    const open = cart.limits.unverified?.length ?? 0
    return (
      <div className="flex flex-col items-center py-10 text-center">
        <BagIcon className="size-16 text-control" strokeWidth="1.700" />
        <p className="mt-4 text-lg font-bold">Your cart is empty</p>
        <p className="mt-1 text-muted">Add a suggested dish, or tell Genie what you feel like.</p>
        {error && (
          <div className="mt-4 text-left">
            <Notice>{error}</Notice>
          </div>
        )}
        {(stated.length > 0 || open > 0) && (
          <div className="mt-4 w-full text-left">
            <Notice
              action={
                <Button
                  look="secondary"
                  disabled={busyDish !== null || chat.waiting}
                  onClick={() => void actions.clear()}
                >
                  Start a new order
                </Button>
              }
            >
              {stated.length > 0 && <p>For this order: {stated.join(', ')}</p>}
              {open > 0 && <p>{problemText('unverified_allergy')}</p>}
              <p>Starting a new order removes what you asked for in this one. Your profile stays.</p>
            </Notice>
          </div>
        )}
      </div>
    )
  }

  return (
    <div>
      <p className="flex justify-between gap-3">
        <span className="font-semibold">{cart.restaurant?.name}</span>
        <span className="shrink-0 text-muted">{count(cart.item_count, 'item')}</span>
      </p>
      <ul className="mt-2 divide-y divide-line">
        {cart.items.map(({ dish, quantity, line_total, unavailable_reasons }) => (
          <li key={dish.id} className="py-3">
            <div className="flex items-start gap-3">
              <DishPicture
                name={dish.name}
                photo={dishPhoto(dish.name)}
                className="size-14 rounded-xl"
              />
              <span className="min-w-0 grow">
                <span className="flex items-start gap-2">
                  <span className="mt-1">
                    <VegMark type={dish.veg_type} />
                  </span>
                  <span className="min-w-0 font-semibold">{dish.name}</span>
                </span>
                <span className="block text-sm text-muted">{contents(dish)}</span>
              </span>
              <span className="font-semibold tabular-nums">{rupees(line_total)}</span>
            </div>
            <div className="mt-2 flex items-center justify-between gap-3 pl-17">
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

      <dl className="mt-1 rounded-xl bg-brand-soft p-3">
        <div className="flex justify-between text-lg font-bold">
          <dt>Total</dt>
          <dd className="tabular-nums">{rupees(cart.total)}</dd>
        </div>
        {cart.eta_minutes !== null && (
          <div className="flex justify-between text-muted">
            <dt className="flex items-center gap-1.5">
              <ClockIcon className="size-4" /> Delivery time
            </dt>
            <dd>about {cart.eta_minutes} min</dd>
          </div>
        )}
      </dl>
      {stated.length > 0 && (
        <p className="mt-1 text-sm text-muted">For this order: {stated.join(', ')}</p>
      )}
      <p className="mt-2 text-sm text-muted">
        {ALLERGEN_NOTE}
        {cart.items.some(({ dish }) => dishPhoto(dish.name)) && ` ${PHOTO_NOTE}`}
      </p>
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
