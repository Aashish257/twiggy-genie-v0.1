import type { Diet, Profile } from './types.ts'

/** The profile while it is being typed. Numbers stay text until they are sent. */
export interface ProfileDraft {
  diet: Diet
  city: string
  allergens: string[]
  address: string
  budget: string
}

export const NEW_PROFILE: ProfileDraft = {
  diet: 'veg',
  city: '',
  allergens: [],
  address: '',
  budget: '',
}

export const toDraft = (profile: Profile): ProfileDraft => ({
  diet: profile.diet,
  city: profile.city,
  allergens: profile.allergens,
  address: profile.address ?? '',
  budget: profile.default_budget?.toString() ?? '',
})

/** "₹1,000", "Rs. 500" and "500.00" are ordinary ways to write whole rupees. */
const plainBudget = (typed: string) => {
  const amount = typed
    .trim()
    .replace(/^(?:₹|rs\.?|inr)\s*/i, '')
    .replace(/(?:\.00?|\s*\/-)$/, '')
  return /^\d{1,3}(?:,\d{2,3})*,\d{3}$/.test(amount) ? amount.replaceAll(',', '') : amount
}

export const toProfile = (draft: ProfileDraft): Omit<Profile, 'remember_orders'> => ({
  diet: draft.diet,
  city: draft.city,
  allergens: draft.allergens,
  address: draft.address.trim() || null,
  default_budget: draft.budget.trim() ? Number(plainBudget(draft.budget)) : null,
})

export function checkProfile(draft: ProfileDraft): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!draft.city) errors.city = 'Choose your city.'
  if (draft.budget.trim() && !/^[1-9]\d{0,5}$/.test(plainBudget(draft.budget)))
    errors.default_budget = 'Enter whole rupees, for example 500, or leave it empty.'
  return errors
}
