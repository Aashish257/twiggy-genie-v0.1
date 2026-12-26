import { drawing } from '../photos.ts'
import { DishIcon } from './icons.tsx'

interface Props {
  /** Decides which drawing stands in for a missing photo */
  name: string
  photo: string | undefined
  className: string
}

/** Decorative: the name beside it says what the dish is. */
export function DishPicture({ name, photo, className }: Props) {
  if (photo) return <img src={photo} alt="" className={`shrink-0 object-cover ${className}`} />
  return (
    <span aria-hidden="true" className={`grid shrink-0 place-items-center bg-cream text-brand ${className}`}>
      <DishIcon kind={drawing(name)} className="h-1/2 max-h-14 w-auto" strokeWidth="1.300" />
    </span>
  )
}
