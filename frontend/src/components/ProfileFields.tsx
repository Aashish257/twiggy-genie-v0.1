import type { ReactNode } from 'react'
import type { ProfileDraft } from '../profile.ts'
import { ALLERGENS, CITIES, DIETS } from '../words.ts'

// The scroll margin keeps the label in sight when the page jumps to a mistake.
const INPUT =
  'block scroll-my-24 min-h-11 w-full rounded-lg border border-control bg-card px-3 py-2 placeholder:text-muted aria-invalid:border-2 aria-invalid:border-brand'

interface FieldProps {
  id: string
  label: string
  hint?: string
  error?: string
  children: (props: {
    id: string
    className: string
    'aria-invalid': boolean
    'aria-describedby': string | undefined
  }) => ReactNode
}

export function Field({ id, label, hint, error, children }: FieldProps) {
  const describedBy = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ')
  return (
    <div>
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-muted">
          {hint}
        </p>
      )}
      <div className="mt-1.5">
        {children({
          id,
          className: INPUT,
          'aria-invalid': !!error,
          'aria-describedby': describedBy || undefined,
        })}
      </div>
      {error && (
        <p id={`${id}-error`} className="mt-1 text-sm font-semibold text-brand-strong">
          {error}
        </p>
      )}
    </div>
  )
}

interface Props {
  draft: ProfileDraft
  errors: Record<string, string>
  onChange: (change: Partial<ProfileDraft>) => void
}

const CHOICE =
  'flex min-h-11 items-center gap-3 rounded-lg border border-control bg-card px-3 py-2 has-checked:border-brand has-checked:bg-brand-soft has-checked:ring-1 has-checked:ring-brand has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-ink'

/** All of them in one column, for a new account */
export function ProfileFields(props: Props) {
  return (
    <>
      <FoodFields {...props} />
      <DeliveryFields {...props} />
    </>
  )
}

export function FoodFields({ draft, onChange }: Omit<Props, 'errors'>) {
  return (
    <>
      <fieldset>
        <legend className="font-semibold">What do you eat?</legend>
        <div className="mt-1.5 grid gap-2 min-[24rem]:grid-cols-2">
          {DIETS.map((diet) => (
            <label key={diet.value} className={CHOICE}>
              <input
                type="radio"
                name="diet"
                value={diet.value}
                checked={draft.diet === diet.value}
                onChange={() => onChange({ diet: diet.value })}
                className="size-4 shrink-0 accent-brand"
              />
              <span>
                <span className="font-semibold">{diet.label}</span>
                <span className="block text-sm text-muted">{diet.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="font-semibold">Allergens to avoid?</legend>
        <p className="text-sm text-muted">
          Dishes that list these are never suggested or ordered. This is based on what the menus list.
        </p>
        <div className="mt-1.5 flex flex-wrap gap-2">
          {ALLERGENS.map((allergen) => (
            <label key={allergen.value} className={CHOICE}>
              <input
                type="checkbox"
                checked={draft.allergens.includes(allergen.value)}
                onChange={(event) =>
                  onChange({
                    allergens: event.target.checked
                      ? [...draft.allergens, allergen.value]
                      : draft.allergens.filter((name) => name !== allergen.value),
                  })
                }
                className="size-4 shrink-0 accent-brand"
              />
              {allergen.label}
            </label>
          ))}
        </div>
      </fieldset>
    </>
  )
}

export function DeliveryFields({ draft, errors, onChange }: Props) {
  return (
    <>
      <Field id="city" label="City" error={errors.city}>
        {(props) => (
          <select
            {...props}
            value={draft.city}
            onChange={(event) =>
              // The server clears the address of the old city, so show that here too.
              onChange({ city: event.target.value, ...(draft.city && { address: '' }) })
            }
          >
            <option value="" disabled>
              Choose your city
            </option>
            {CITIES.map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        )}
      </Field>
      <Field id="address" label="Demo delivery address (optional)" error={errors.address}>
        {(props) => (
          <input
            {...props}
            // The browser must not offer the real address.
            autoComplete="off"
            placeholder="Enter a made-up address"
            maxLength={500}
            value={draft.address}
            onChange={(event) => onChange({ address: event.target.value })}
          />
        )}
      </Field>
      <Field
        id="default_budget"
        label="Usual budget for an order in ₹ (optional)"
        hint="We ask for your approval before an order goes over it."
        error={errors.default_budget}
      >
        {(props) => (
          <input
            {...props}
            inputMode="numeric"
            placeholder="Enter an amount"
            value={draft.budget}
            onChange={(event) => onChange({ budget: event.target.value })}
          />
        )}
      </Field>
    </>
  )
}
