import { useRef, useState } from 'react'
import { CloseIcon, InfoIcon } from './icons.tsx'
import { Button } from './ui.tsx'

/**
 * Before anyone types something: this is a demonstration, and who may read the chat. The short
 * version always stays. Only the details can be closed.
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
            <strong className="font-semibold">Demo · Simulated orders only.</strong> Use fictional
            details. Google Gemini may read your chat.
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
        <p id="demo-details-title" className="text-base font-bold">
          Demo environment
        </p>
        <ul className="mt-1 list-disc space-y-1 pl-4">
          <li>No food is delivered and nothing is paid.</li>
          <li>Google Gemini may process your chat. Google may keep the messages, and people may read them.</li>
          <li>Do not enter real personal details. Make up a name, an address and an email.</li>
        </ul>
        <button
          type="button"
          onClick={close}
          className="absolute top-1 right-1 grid size-11 place-items-center rounded-lg text-muted hover:text-ink"
        >
          <CloseIcon />
          <span className="sr-only">Close details</span>
        </button>
      </div>
    </section>
  )
}
