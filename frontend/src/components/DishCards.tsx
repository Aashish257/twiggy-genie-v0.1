import { useState } from 'react'
import type { CartActions } from '../useCart.ts'
import type { ChatReply, FoundDish } from '../types.ts'
import { dishPhoto, PHOTO_NOTE } from '../photos.ts'
import { contents, rupees, spiceText } from '../words.ts'
import { DishPicture } from './DishPicture.tsx'
import { ClockIcon, PlusIcon, StarIcon } from './icons.tsx'
import { Stepper } from './Stepper.tsx'
import { Button, VegMark } from './ui.tsx'

const SHOWN = 4

export function DishCards({ reply, cart }: { reply: ChatReply; cart: CartActions }) {
  const [all, setAll] = useState(false)
  const dishes = all ? reply.dishes : reply.dishes.slice(0, SHOWN)
  const hidden = reply.dishes.length - dishes.length
  return (
    <div role="group" aria-label={reply.dishes_are_alternatives ? 'Alternatives' : 'Suggestions'}>
      <h3 className="text-sm font-semibold text-muted">
        {reply.dishes_are_alternatives
          ? "Not available as you asked. These come closest:"
          : 'Suggestions, not in your cart yet'}
      </h3>
      <ul className="mt-2 grid gap-3 sm:grid-cols-2">
        {dishes.map((found) => (
          <DishCard key={found.dish.id} found={found} reply={reply} cart={cart} />
        ))}
      </ul>
      {dishes.some(({ dish }) => dishPhoto(dish.name)) && (
        <p className="mt-2 text-sm text-muted">{PHOTO_NOTE}</p>
      )}
      {hidden > 0 && (
        <Button look="quiet" className="mt-1 px-0!" onClick={() => setAll(true)}>
          Show {hidden} more
        </Button>
      )}
    </div>
  )
}

interface CardProps {
  found: FoundDish
  reply: ChatReply
  cart: CartActions
}

function DishCard({ found: { dish, restaurant }, reply, cart }: CardProps) {
  const quantity = cart.cart?.items.find((item) => item.dish.id === dish.id)?.quantity ?? 0
  const busy = cart.busyDish === dish.id
  return (
    <li className="flex flex-col rounded-2xl border border-line bg-card p-4">
      <div className="flex items-start gap-3">
        <DishPicture name={dish.name} photo={dishPhoto(dish.name)} className="size-16 rounded-xl" />
        <div className="min-w-0">
          <div className="flex items-start gap-2">
            <span className="mt-1">
              <VegMark type={dish.veg_type} />
            </span>
            <h4 className="min-w-0 font-semibold text-balance">{dish.name}</h4>
          </div>
          <p className="mt-1 text-sm text-muted">
            {restaurant.name}, {restaurant.cuisine}
          </p>
        </div>
      </div>
      <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
        <span className="inline-flex items-center gap-1">
          <StarIcon />
          <span className="sr-only">Rated</span> {dish.rating}
        </span>
        {dish.eta_minutes !== null && (
          <span className="inline-flex items-center gap-1">
            <ClockIcon className="size-4" /> {dish.eta_minutes} min
          </span>
        )}
        <span>{spiceText(dish.spice_level)}</span>
        {dish.jain_friendly && <span>Jain-friendly</span>}
      </p>
      <p className="mt-1 text-sm text-muted">{contents(dish)}</p>
      <div className="mt-auto flex items-center justify-between gap-3 pt-3">
        <span className="text-lg font-bold tabular-nums">{rupees(dish.price)}</span>
        {quantity > 0 ? (
          <Stepper
            dish={dish}
            quantity={quantity}
            busy={busy}
            disabled={cart.busyDish !== null}
            onChange={(next) => void cart.setQuantity(dish, next)}
          />
        ) : (
          <Button
            look="secondary"
            busy={busy}
            disabled={cart.busyDish !== null}
            aria-label={`Add ${dish.name} from ${restaurant.name}`}
            onClick={() => void cart.add(dish, restaurant, reply.limits)}
          >
            {!busy && <PlusIcon className="size-4" />} Add
          </Button>
        )}
      </div>
    </li>
  )
}
