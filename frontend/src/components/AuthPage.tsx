import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, request } from '../api.ts'
import food from '../assets/food.jpg'
import { checkProfile, NEW_PROFILE, toProfile } from '../profile.ts'
import { NO_CONNECTION } from '../words.ts'
import { DemoDetails } from './DemoDetails.tsx'
import { EyeIcon, Logo } from './icons.tsx'
import { Field, ProfileFields } from './ProfileFields.tsx'
import { Button, Notice } from './ui.tsx'

interface Props {
  /** The session ran out while the user was signed in. */
  expired: boolean
  onSignedIn: () => Promise<void>
}

export function AuthPage({ expired, onSignedIn }: Props) {
  const [joining, setJoining] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [readable, setReadable] = useState(false)
  const [profile, setProfile] = useState(NEW_PROFILE)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)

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

    // Browsers offer to save a password only if the field still is one.
    setReadable(false)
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
    setReadable(false)
    setErrors({})
    setProblem(null)
    // The other form starts at its beginning, also for the keyboard and screen readers.
    heading.current?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  }

  return (
    <main className="min-h-dvh bg-paper lg:grid lg:grid-cols-[52fr_48fr]">
      <div className="flex flex-col bg-cream text-cocoa lg:sticky lg:top-0 lg:h-dvh lg:overflow-hidden">
        <div className="shrink-0 px-4 pt-4 sm:px-8 sm:pt-6 lg:px-[9%] lg:pt-[min(3rem,5dvh)]">
          <div className="flex items-center gap-2.5 text-lg font-bold lg:text-2xl">
            <Logo /> Twiggy Genie
          </div>
          <p className="mt-3 text-2xl leading-tight font-bold tracking-tight text-balance sm:text-3xl lg:mt-[min(3rem,5dvh)] lg:text-[clamp(2.25rem,min(3.700vw,8dvh),4.250rem)] lg:leading-[1.100]">
            Good food starts with a conversation.
          </p>
          <p className="mt-4 hidden max-w-prose text-lg lg:block">
            Tell Genie what you feel like eating. It finds dishes that fit your diet and budget, and
            orders only when you say yes.
          </p>
        </div>
        {/* A photo for the mood only. It fades into the wall above it. On a phone, the long form
            of a new account comes first, and so does any form if the phone lies on its side. */}
        <div className={`min-h-0 grow flex-col justify-end max-lg:[@media(max-height:30rem)]:hidden lg:flex ${joining ? 'hidden' : 'flex'}`}>
          <img
            src={food}
            alt=""
            width={872}
            height={550}
            className="h-28 w-full object-cover object-[50%_48%] [mask-image:linear-gradient(to_bottom,transparent,black_22%)] sm:h-48 lg:h-auto lg:max-h-full lg:object-bottom"
          />
        </div>
        <div className={`h-4 lg:hidden ${joining ? '' : '[@media(min-height:30.01rem)]:hidden'}`} />
      </div>

      <div className="flex flex-col justify-center px-4 py-5 sm:px-8 sm:py-10">
        <div className="mx-auto w-full max-w-md lg:max-w-lg">
          <h1 ref={heading} tabIndex={-1} className="text-2xl font-bold tracking-tight text-balance text-cocoa sm:text-4xl">
            {joining ? 'Tell us how you eat' : 'Welcome back'}
          </h1>
          {joining && (
            <>
              <p className="mt-2 text-muted">
                Genie only suggests dishes that fit this. You can change it later.
              </p>
              {/* Before the fields: it says what not to type into them. */}
              <DemoDetails className="mt-3" />
            </>
          )}
          <form ref={form} noValidate onSubmit={submit} className="mt-4 space-y-4 sm:mt-6 sm:space-y-5">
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
                  className={`${props.className} h-12 placeholder:text-muted sm:h-13`}
                  type="email"
                  autoComplete="email"
                  placeholder="name@example.com"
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
                <div className="relative">
                  <input
                    {...props}
                    className={`${props.className} h-12 pr-13 sm:h-13`}
                    type={readable ? 'text' : 'password'}
                    // A readable password must not go to a spelling service.
                    spellCheck={false}
                    autoCapitalize="none"
                    autoCorrect="off"
                    maxLength={128}
                    autoComplete={joining ? 'new-password' : 'current-password'}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                  />
                  <button
                    type="button"
                    onClick={() => setReadable(!readable)}
                    className="absolute inset-y-0 right-0.5 my-auto grid size-11 place-items-center rounded-lg text-muted hover:text-ink"
                  >
                    <EyeIcon crossed={readable} />
                    <span className="sr-only">{readable ? 'Hide password' : 'Show password'}</span>
                  </button>
                </div>
              )}
            </Field>
            {joining && (
              <ProfileFields
                draft={profile}
                errors={errors}
                onChange={(changed) => setProfile((old) => ({ ...old, ...changed }))}
              />
            )}
            <Button type="submit" busy={busy} className="h-12 w-full text-lg sm:h-14">
              {joining ? 'Create account' : 'Sign in'}
            </Button>
          </form>
          {!joining && <DemoDetails className="mt-3 sm:mt-4" />}
          <p className="mt-2 text-center sm:mt-4">
            {joining ? 'Already have an account?' : 'New to Twiggy?'}{' '}
            <Button look="quiet" className="px-1" disabled={busy} onClick={change}>
              {joining ? 'Sign in' : 'Create an account'}
            </Button>
          </p>
        </div>
      </div>
    </main>
  )
}
