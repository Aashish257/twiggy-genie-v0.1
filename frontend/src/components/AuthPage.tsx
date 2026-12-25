import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, request } from '../api.ts'
import { checkProfile, NEW_PROFILE, toProfile } from '../profile.ts'
import { NO_CONNECTION } from '../words.ts'
import { Logo } from './icons.tsx'
import { Field, ProfileFields } from './ProfileFields.tsx'
import { Button, DemoNotice, Notice } from './ui.tsx'

interface Props {
  /** The session ran out while the user was signed in. */
  expired: boolean
  onSignedIn: () => Promise<void>
}

export function AuthPage({ expired, onSignedIn }: Props) {
  const [joining, setJoining] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [profile, setProfile] = useState(NEW_PROFILE)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const form = useRef<HTMLFormElement>(null)

  // Take keyboard and screen reader users to the first field that needs work.
  useEffect(() => {
    if (Object.keys(errors).length)
      form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  }, [errors])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    const found: Record<string, string> = joining ? checkProfile(profile) : {}
    if (!/^\S+@\S+\.\S+$/.test(email.trim()))
      found.email = 'Enter your email address, like name@example.com.'
    if (!password) found.password = 'Enter your password.'
    else if (joining && password.length < 8) found.password = 'Use at least 8 characters.'
    setErrors(found)
    setProblem(null)
    if (Object.keys(found).length) return

    setBusy(true)
    const account = { email: email.trim(), password }
    try {
      if (joining) {
        await request('POST', '/session/signup', { ...account, profile: toProfile(profile) })
      } else {
        await request('POST', '/session', account)
      }
      await onSignedIn()
    } catch (error) {
      if (!(error instanceof ApiError)) setProblem(NO_CONNECTION)
      else if (error.status === 401) setProblem('That email and password do not match.')
      else if (error.status === 409)
        setErrors({ email: 'This email already has an account. Sign in instead.' })
      else if (Object.keys(error.fields).length) setErrors(error.fields)
      else setProblem(error.message)
    } finally {
      setBusy(false)
    }
  }

  const change = () => {
    setJoining(!joining)
    setErrors({})
    setProblem(null)
  }

  return (
    <main className="mx-auto w-full max-w-xl px-4 py-8 sm:py-14">
      <div className="flex items-center gap-2.5 text-lg font-bold">
        <Logo /> Twiggy Genie
      </div>
      <h1 className="mt-6 text-3xl font-bold text-balance">
        {joining ? 'Tell us how you eat' : 'Tell Genie what you feel like eating'}
      </h1>
      <p className="mt-2 text-muted">
        {joining
          ? 'Genie only suggests dishes that fit this. You can change it later.'
          : 'It finds dishes that fit your diet and budget, and orders only when you say yes.'}
      </p>
      <DemoNotice className="mt-4 rounded-lg bg-caution-soft p-3" />
      <form
        ref={form}
        noValidate
        onSubmit={submit}
        className="mt-6 space-y-5 rounded-2xl border border-line bg-card p-5 sm:p-6"
      >
        {expired && !problem && (
          <Notice>Your session ended. Sign in again to continue. Your cart is saved.</Notice>
        )}
        {problem && <Notice>{problem}</Notice>}
        <Field
          id="email"
          label="Email"
          hint={joining ? 'Make one up, like name@example.com. You must be 18 or older.' : undefined}
          error={errors.email}
        >
          {(props) => (
            <input
              {...props}
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          )}
        </Field>
        <Field
          id="password"
          label="Password"
          hint={joining ? 'At least 8 characters' : undefined}
          error={errors.password}
        >
          {(props) => (
            <input
              {...props}
              type="password"
              maxLength={128}
              autoComplete={joining ? 'new-password' : 'current-password'}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          )}
        </Field>
        {joining && (
          <ProfileFields
            draft={profile}
            errors={errors}
            onChange={(changed) => setProfile((old) => ({ ...old, ...changed }))}
          />
        )}
        <Button type="submit" busy={busy} className="w-full">
          {joining ? 'Create account' : 'Sign in'}
        </Button>
      </form>
      <p className="mt-4 text-center">
        {joining ? 'Already have an account?' : 'New to Twiggy?'}{' '}
        <Button look="quiet" className="px-1" disabled={busy} onClick={change}>
          {joining ? 'Sign in' : 'Create an account'}
        </Button>
      </p>
    </main>
  )
}
