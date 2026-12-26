import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { CloseIcon, InfoIcon } from './icons.tsx'
import { Button } from './ui.tsx'

const CLOSE =
  'absolute top-1 right-1 grid size-11 place-items-center rounded-lg text-muted hover:text-ink'

/** What anyone must know before they type something */
function DemoFacts({ titleId }: { titleId: string }) {
  return (
    <>
      <p id={titleId} className="text-base font-bold">
        Demo environment
      </p>
      <ul className="mt-1 list-disc space-y-1 pl-4">
        <li>Orders are simulated. No food is delivered and nothing is paid.</li>
        <li>Google Gemini may process your chat. Google may keep the messages, and people may read them.</li>
        <li>Your email is only for signing in, and Gemini never gets it. Do not write private details in the chat.</li>
      </ul>
    </>
  )
}

/**
 * On the sign-in pages: this is a demonstration, and who may read the chat. The short version
 * always stays. Only the details can be closed.
 */
export function DemoDetails({ className = '' }: { className?: string }) {
  const [open, setOpen] = useState(false)
  const opener = useRef<HTMLButtonElement>(null)
  const close = () => {
    setOpen(false)
    opener.current?.focus()
  }
  return (
    <section
      aria-label="About this demo"
      className={`text-sm ${className}`}
      onKeyDown={(event) => {
        if (open && event.key === 'Escape') close()
      }}
    >
      <div className="flex gap-2.5">
        <InfoIcon className="shrink-0 text-muted" />
        <div>
          <p>
            <strong className="font-semibold">Demo · Simulated orders only.</strong> Google
            Gemini may read your chat.
          </p>
          <Button
            ref={opener}
            look="quiet"
            className="px-0!"
            aria-expanded={open}
            aria-controls="demo-details"
            onClick={() => setOpen(!open)}
          >
            Privacy & demo details
          </Button>
        </div>
      </div>
      <div
        id="demo-details"
        role="group"
        aria-labelledby="demo-details-title"
        hidden={!open}
        className="relative mt-1 rounded-xl border border-line bg-card p-4 pr-13 shadow-lg before:absolute before:-top-[7px] before:left-10 before:size-3 before:rotate-45 before:border-t before:border-l before:border-line before:bg-card"
      >
        <DemoFacts titleId="demo-details-title" />
        <button type="button" onClick={close} className={CLOSE}>
          <CloseIcon />
          <span className="sr-only">Close details</span>
        </button>
      </div>
    </section>
  )
}

/**
 * The same details over the page, for screens without room to spare. The browser's own popover
 * closes with Escape or a click elsewhere, and gives the focus back.
 */
export function DemoPopover({ children, className }: { children: ReactNode; className: string }) {
  const id = useId()
  const opener = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    // The place of the button is gone when the window changes.
    const hide = () => panel.current?.hidePopover()
    window.addEventListener('resize', hide)
    return () => window.removeEventListener('resize', hide)
  }, [])

  /** Next to the button, on the side with more room, and never past the edge */
  const place = () => {
    const at = opener.current!.getBoundingClientRect()
    const { style } = panel.current!
    const width = Math.min(384, innerWidth - 32)
    const below = at.top < innerHeight / 2
    style.width = `${width}px`
    style.left = `${Math.max(16, Math.min(at.left, innerWidth - width - 16))}px`
    style.top = below ? `${at.bottom + 4}px` : 'auto'
    style.bottom = below ? 'auto' : `${innerHeight - at.top + 4}px`
    style.maxHeight = `${(below ? innerHeight - at.bottom : at.top) - 12}px`
  }

  return (
    <>
      <button ref={opener} type="button" popoverTarget={id} aria-expanded={open} className={className}>
        {children}
      </button>
      <div
        ref={panel}
        id={id}
        popover="auto"
        role="group"
        aria-labelledby={`${id}-title`}
        onBeforeToggle={(event) => event.newState === 'open' && place()}
        onToggle={(event) => setOpen(event.newState === 'open')}
        className="fixed inset-auto m-0 overflow-y-auto rounded-xl border border-line bg-card p-4 pr-13 text-left text-sm font-normal text-ink shadow-lg"
      >
        <DemoFacts titleId={`${id}-title`} />
        <button type="button" popoverTarget={id} popoverTargetAction="hide" className={CLOSE}>
          <CloseIcon />
          <span className="sr-only">Close details</span>
        </button>
      </div>
    </>
  )
}
