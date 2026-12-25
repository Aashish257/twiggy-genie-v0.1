import { useCallback, useEffect, useState } from 'react'
import { ApiError, onSessionEnded, request } from './api.ts'
import { AuthPage } from './components/AuthPage.tsx'
import { Home } from './components/Home.tsx'
import { Button, Notice, Spinner } from './components/ui.tsx'
import type { Profile } from './types.ts'
import { NO_CONNECTION } from './words.ts'

type Session =
  | { state: 'checking' | 'unreachable' | 'signed-out' | 'expired' }
  | { state: 'signed-in'; profile: Profile }

function App() {
  const [session, setSession] = useState<Session>({ state: 'checking' })

  /** The session is in a cookie that this code cannot read, so ask the server. */
  const check = useCallback(
    () =>
      request<{ profile: Profile | null }>('GET', '/session').then(
        ({ profile }) =>
          setSession(profile ? { state: 'signed-in', profile } : { state: 'signed-out' }),
        (error) => {
          if (!(error instanceof ApiError)) setSession({ state: 'unreachable' })
        },
      ),
    [],
  )

  useEffect(() => {
    onSessionEnded(() =>
      setSession((old) =>
        old.state === 'signed-in' || old.state === 'expired'
          ? { state: 'expired' }
          : { state: 'signed-out' },
      ),
    )
    void check()
  }, [check])

  if (session.state === 'signed-in') {
    return (
      <Home
        profile={session.profile}
        onProfile={(profile) => setSession({ state: 'signed-in', profile })}
        onSignOut={async () => {
          await request('DELETE', '/session')
          location.hash = '#/'
          setSession({ state: 'signed-out' })
        }}
      />
    )
  }
  if (session.state === 'checking' || session.state === 'unreachable') {
    return (
      <main className="mx-auto max-w-xl px-4 py-16">
        <h1 className="sr-only">Twiggy Genie</h1>
        {session.state === 'checking' ? (
          <p role="status" className="flex items-center gap-2 text-muted">
            <Spinner /> Opening Twiggy
          </p>
        ) : (
          <Notice
            action={
              <Button
                look="secondary"
                onClick={() => {
                  setSession({ state: 'checking' })
                  void check()
                }}
              >
                Try again
              </Button>
            }
          >
            {NO_CONNECTION}
          </Notice>
        )}
      </main>
    )
  }
  return <AuthPage expired={session.state === 'expired'} onSignedIn={check} />
}

export default App
