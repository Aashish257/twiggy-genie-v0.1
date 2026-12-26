import type { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement>

/** Decorative only: the text or label beside an icon carries the meaning. */
function Icon({ d, ...props }: IconProps & { d: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      <path d={d} />
    </svg>
  )
}

export const ChatIcon = (props: IconProps) => (
  <Icon d="M4 5h16v11H10l-5 4v-4H4z" {...props} />
)
export const BagIcon = (props: IconProps) => (
  <Icon d="M5 8h14l1 12H4L5 8Zm4 3V7a3 3 0 0 1 6 0v4" {...props} />
)
export const ReceiptIcon = (props: IconProps) => (
  <Icon d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Zm3 5h6m-6 4h6" {...props} />
)
export const UserIcon = (props: IconProps) => (
  <Icon d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 9a7 7 0 0 1 14 0" {...props} />
)
export const SendIcon = (props: IconProps) => (
  <Icon d="M12 20V5m-6 6 6-6 6 6" {...props} />
)
export const PlusIcon = (props: IconProps) => (
  <Icon d="M12 5v14M5 12h14" {...props} />
)
export const MinusIcon = (props: IconProps) => (
  <Icon d="M5 12h14" {...props} />
)
export const TrashIcon = (props: IconProps) => (
  <Icon d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7" {...props} />
)
export const CheckIcon = (props: IconProps) => (
  <Icon d="m5 12.500 4.500 4.500L19 7.500" {...props} />
)
export const AlertIcon = (props: IconProps) => (
  <Icon d="M12 4 2.500 20h19L12 4Zm0 6v4m0 3v.01" {...props} />
)
export const RepeatIcon = (props: IconProps) => (
  <Icon d="M20 11a8 8 0 1 0-2 6.300M20 4v7h-7" {...props} />
)
const DISHES = {
  bowl: 'M3 11h18a9 9 0 0 1-5 8v1H8v-1a9 9 0 0 1-5-8Zm6-3c-1-1.500 1-2.500 0-4m6 4c-1-1.500 1-2.500 0-4',
  plate: 'M2.500 17h19M5 20h14M4.500 17a7.500 7.500 0 0 1 15 0M12 9.500V7',
  sweet: 'M5 11h14l-2.500 9h-9L5 11Zm1 0a6 6 0 0 1 12 0M12 5V3',
}
export const DishIcon = ({ kind, ...props }: IconProps & { kind: keyof typeof DISHES }) => (
  <Icon d={DISHES[kind]} {...props} />
)
export const InfoIcon = (props: IconProps) => (
  <Icon d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-10v5m0-8v.01" {...props} />
)
export const CloseIcon = (props: IconProps) => (
  <Icon d="m6 6 12 12M18 6 6 18" {...props} />
)
export const EyeIcon = ({ crossed, ...props }: IconProps & { crossed: boolean }) => (
  <Icon
    d={`M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12Zm9.500 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z${crossed ? 'M4 4l16 16' : ''}`}
    {...props}
  />
)
export const ClockIcon = (props: IconProps) => (
  <Icon d="M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-14v5l3 2" {...props} />
)
export const PinIcon = (props: IconProps) => (
  <Icon d="M12 21s7-6 7-11a7 7 0 1 0-14 0c0 5 7 11 7 11Zm0-9a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z" {...props} />
)

export function StarIcon() {
  return (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor" aria-hidden="true">
      <path d="m12 3 2.700 5.800 6.300.8-4.600 4.300 1.200 6.200L12 17l-5.600 3.100 1.200-6.200L3 9.600l6.300-.8L12 3Z" />
    </svg>
  )
}

export function Logo() {
  return <img src="/favicon.svg" alt="" width="32" height="32" />
}
