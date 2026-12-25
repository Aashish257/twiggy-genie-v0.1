import { useState, type FormEvent } from 'react'
import { ApiError, request } from '../api.ts'
import { checkProfile, toDraft, toProfile } from '../profile.ts'
import type { Profile } from '../types.ts'
import type { Memory } from '../useMemory.ts'
import { NO_CONNECTION } from '../words.ts'
import { OrderMemory } from './OrderMemory.tsx'
import { ProfileFields } from './ProfileFields.tsx'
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
      <form
        noValidate
        onSubmit={save}
        className="space-y-6 rounded-2xl border border-line bg-card p-5 sm:p-6"
      >
        <ProfileFields
          draft={draft}
          errors={errors}
          onChange={(change) => {
            setSaved(false)
            setDraft((old) => ({ ...old, ...change }))
          }}
        />
        {problem && <Notice>{problem}</Notice>}
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" busy={busy}>
            Save changes
          </Button>
          <p role="status" className="font-semibold text-placed">
            {saved && 'Saved. Genie uses this from now on.'}
          </p>
        </div>
      </form>
      <OrderMemory profile={profile} memory={memory} onProfile={onProfile} />
      <Button look="secondary" className="mt-6" onClick={() => void signOut()}>
        Sign out
      </Button>
    </>
  )
}
