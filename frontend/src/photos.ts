import chickenBiryani from './assets/chicken-biryani.jpg'
import dosa from './assets/dosa.jpg'
import noodles from './assets/noodles.jpg'
import poha from './assets/poha.jpg'
import vegBiryani from './assets/veg-biryani.jpg'
import type { Profile } from './types.ts'

// A photo only for the dish it shows. A vegetarian biryani must not stand for one with egg or
// mutton, so every other dish gets a drawing.
const PHOTOS: Record<string, string> = {
  'Masala Dosa': dosa,
  'Mysore Masala Dosa': dosa,
  'Veg Hakka Noodles': noodles,
  'Veg Dum Biryani': vegBiryani,
  'Hyderabadi Chicken Biryani': chickenBiryani,
}

/** The photo of this kind of dish. The menus add a size to the name, such as "(Large)". */
export const dishPhoto = (name: string): string | undefined => PHOTOS[name.replace(/ \([^)]*\)$/, '')]

/** The photo beside a suggested request */
export function ideaPhoto(idea: string, { allergens, diet }: Profile): string | undefined {
  if (/masala dosa/i.test(idea)) return dosa
  if (/hakka noodles/i.test(idea)) return noodles
  if (/chicken biryani/i.test(idea)) return chickenBiryani
  // There are peanuts in this one.
  if (/quick/i.test(idea) && diet !== 'jain' && !allergens.includes('peanut')) return poha
}

export const PHOTO_NOTE = 'Photos are examples, not the restaurant’s own.'

/** The drawing that stands in for a missing photo */
export function drawing(name: string): 'sweet' | 'plate' | 'bowl' {
  if (/brownie|custard|gulab|rasmalai|chikki/i.test(name)) return 'sweet'
  if (/dosa|paratha|roll|bhature|puri|dabeli|pav|idli|vada|fry|snack|chaat/i.test(name)) return 'plate'
  return 'bowl'
}
