import type { ReactNode } from 'react'
import type { ProfileDraft } from '../profile.ts'
import { ALLERGENS, CITIES, DIETS } from '../words.ts'

const INPUT =
  'block min-h-11 w-full rounded-lg border border-control bg-card px-3 py-2 aria-invalid:border-2 aria-invalid:border-brand'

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

export function ProfileFields({ draft, errors, onChange }: Props) {
  return (
    <>
      <fieldset>
        <legend className="font-semibold">What do you eat?</legend>
        <div className="mt-1.5 grid gap-2 sm:grid-cols-2">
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
                {diet.label}
                <span className="block text-sm text-muted">{diet.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="font-semibold">Anything to avoid?</legend>
        <p className="text-sm text-muted">Dishes that list these are never suggested or ordered.</p>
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
      <Field id="address" label="Delivery address (optional, made up)" error={errors.address}>
        {(props) => (
          <input
            {...props}
            autoComplete="street-address"
            maxLength={500}
            value={draft.address}
            onChange={(event) => onChange({ address: event.target.value })}
          />
        )}
      </Field>
      <Field
        id="default_budget"
        label="Usual budget for an order, in rupees (optional)"
        hint="We ask for your approval before an order goes over it."
        error={errors.default_budget}
      >
        {(props) => (
          <input
            {...props}
            inputMode="numeric"
            value={draft.budget}
            onChange={(event) => onChange({ budget: event.target.value })}
          />
        )}
      </Field>
    </>
  )
}
