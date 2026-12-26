import { useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ApiError, request } from '../api.ts'
import { checkProfile, toDraft, toProfile } from '../profile.ts'
import type { Profile } from '../types.ts'
import type { Memory } from '../useMemory.ts'
import { NO_CONNECTION } from '../words.ts'
import { DemoPopover } from './DemoDetails.tsx'
import { InfoIcon } from './icons.tsx'
import { OrderMemory } from './OrderMemory.tsx'
import { DeliveryFields, FoodFields } from './ProfileFields.tsx'
import { Button, Notice } from './ui.tsx'

interface Props {
  profile: Profile
  memory: Memory
  /** Something changed that has no effect on the cart */
  onProfile: (profile: Profile) => void
  onSaved: (profile: Profile) => void
  onSignOut: () => Promise<void>
}

export function ProfilePage({ profile, memory, onProfile, onSaved, onSignOut }: Props) {
  const [draft, setDraft] = useState(() => toDraft(profile))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const change = (changed: Partial<typeof draft>) => {
    setSaved(false)
    setDraft((old) => ({ ...old, ...changed }))
  }

  // The button is far below the fields on a phone, so go to the first mistake.
  useLayoutEffect(() => {
    if (Object.keys(errors).length)
      form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  }, [errors])

  const save = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    const found = checkProfile(draft)
    setErrors(found)
    setProblem(null)
    setSaved(false)
    if (Object.keys(found).length) return
    // Send only what changed: sending an address again would drop its map position.
    const wanted = toProfile(draft)
    const changes = Object.fromEntries(
      Object.entries(wanted).filter(
        ([name, value]) => JSON.stringify(value) !== JSON.stringify(profile[name as keyof Profile]),
      ),
    )
    // The server clears the address with the old city, so an address must go with the new one.
    if ('city' in changes && wanted.address) changes.address = wanted.address
    setBusy(true)
    try {
      const updated = await request<Profile>('PATCH', '/profile', changes)
      onSaved(updated)
      setDraft(toDraft(updated))
      setSaved(true)
    } catch (error) {
      if (!(error instanceof ApiError)) setProblem(`${NO_CONNECTION} Nothing may have been saved.`)
      else if (Object.keys(error.fields).length) setErrors(error.fields)
      else setProblem(error.message)
    } finally {
      setBusy(false)
    }
  }

  const signOut = async () => {
    try {
      await onSignOut()
    } catch {
      setProblem(`${NO_CONNECTION} You are still signed in.`)
    }
  }

  return (
    <>
      <p className="text-muted sm:text-lg">Manage your food preferences and delivery details.</p>
      {/* Before the fields: it says what not to type into them. */}
      <section aria-label="Before you fill this in" className="mt-2 mb-4 flex gap-2 text-sm sm:mb-6">
        <InfoIcon className="mt-px size-5 shrink-0 text-muted" />
        <div>
          <strong className="font-semibold">Simulated orders only.</strong> Use made-up details.{' '}
          <DemoPopover className="-my-3 inline-flex min-h-11 items-center text-brand-strong underline underline-offset-4 hover:text-ink">
            Privacy & demo details
          </DemoPopover>
        </div>
      </section>
      <form ref={form} noValidate onSubmit={save}>
        <div className="grid gap-4 lg:grid-cols-2 lg:gap-6">
          <Card>
            <h2 className="text-xl font-bold">Food preferences</h2>
            <FoodFields draft={draft} onChange={change} />
          </Card>
          <Card>
            <h2 className="text-xl font-bold">Delivery & budget</h2>
            <DeliveryFields draft={draft} errors={errors} onChange={change} />
            <hr className="border-line" />
            <OrderMemory profile={profile} memory={memory} onProfile={onProfile} />
          </Card>
        </div>
        {problem && (
          <div className="mt-4">
            <Notice>{problem}</Notice>
          </div>
        )}
        <div className="mt-4 flex flex-col gap-3 sm:mt-6 sm:flex-row-reverse sm:items-center">
          <Button type="submit" busy={busy} className="sm:min-h-12 sm:px-6">
            Save changes
          </Button>
          <Button look="secondary" className="sm:min-h-12 sm:px-6" onClick={() => void signOut()}>
            Sign out
          </Button>
          <p role="status" className="font-semibold text-placed max-sm:order-first">
            {saved && 'Saved. Genie uses this from now on.'}
          </p>
        </div>
      </form>
    </>
  )
}

const Card = ({ children }: { children: ReactNode }) => (
  <div className="space-y-5 rounded-2xl border border-line bg-card p-4 sm:p-6">{children}</div>
)
