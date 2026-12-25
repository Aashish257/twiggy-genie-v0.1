import type { ChatEvent, ChatReply, ChatRequest, Order, OrderEvent } from './types.ts'

/** The server answered, and the answer was no. */
export class ApiError extends Error {
  readonly status: number
  readonly reasons: string[]
  /** Messages for single form fields, from a 422 answer */
  readonly fields: Record<string, string>

  constructor(status: number, message: string, reasons: string[], fields: Record<string, string>) {
    super(message)
    this.status = status
    this.reasons = reasons
    this.fields = fields
  }
}

/** No answer arrived, so it is unknown whether the server did anything. */
export class ConnectionError extends Error {}

const HEADERS = { 'X-Twiggy-App': '1' }
const ANSWER_TIMEOUT = 15_000
// The server sends a sign of life every 10 seconds.
const SILENCE_TIMEOUT = 30_000

async function toError(response: Response): Promise<Error> {
  // The development proxy and hosting gateways use these when the backend is down.
  if ([500, 502, 503, 504].includes(response.status)) return new ConnectionError()
  const body = await response.json().catch(() => ({}))
  const fields: Record<string, string> = {}
  if (Array.isArray(body.detail)) {
    for (const { loc, msg } of body.detail) {
      fields[String(loc.at(-1))] = String(msg).replace(/^Value error, /, '')
    }
  }
  const message = typeof body.detail === 'string' ? body.detail : 'Please check what you entered.'
  return new ApiError(response.status, message, body.reasons ?? [], fields)
}

let sessionEnded = () => {}
/** Set what happens when the server no longer accepts the session. */
export const onSessionEnded = (listener: () => void) => {
  sessionEnded = listener
}

async function send(method: string, path: string, body: unknown, signal: AbortSignal) {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      headers: body === undefined ? HEADERS : { ...HEADERS, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ConnectionError()
  }
  if (!response.ok) {
    // A 401 from signing in only means a wrong password.
    if (response.status === 401 && !path.startsWith('/session')) sessionEnded()
    throw await toError(response)
  }
  return response
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(method, path, body, AbortSignal.timeout(ANSWER_TIMEOUT))
  if (response.status === 204) return undefined as T
  try {
    return await response.json()
  } catch {
    throw new ConnectionError()
  }
}

/** Split a server-sent event stream into events. Returns the unfinished rest. */
export function readEvents<T>(buffer: string, onEvent: (event: T) => void): string {
  const blocks = buffer.split('\n\n')
  const rest = blocks.pop() ?? ''
  for (const block of blocks) {
    if (block.startsWith('data: ')) onEvent(JSON.parse(block.slice(6)))
  }
  return rest
}

/**
 * Read events until onEvent returns true for the last one. Throws ConnectionError if the stream ends
 * or goes silent before that.
 */
async function readStream<T>(
  open: (signal: AbortSignal) => Promise<Response>,
  onEvent: (event: T) => boolean,
  signal: AbortSignal,
): Promise<void> {
  const silence = new AbortController()
  let timer = setTimeout(() => silence.abort(), SILENCE_TIMEOUT)
  let finished = false
  try {
    const both = AbortSignal.any([signal, silence.signal])
    const response = await open(both)
    const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
    let rest = ''
    while (!finished) {
      const { done, value } = await reader.read()
      if (done) break
      clearTimeout(timer)
      timer = setTimeout(() => silence.abort(), SILENCE_TIMEOUT)
      rest = readEvents<T>(rest + value, (event) => {
        finished = onEvent(event) || finished
      })
    }
  } catch (error) {
    throw error instanceof ApiError ? error : new ConnectionError()
  } finally {
    clearTimeout(timer)
  }
  if (!finished) throw new ConnectionError()
}

/** Send a chat message. Throws ConnectionError if the stream ends before the full reply. */
export async function streamChat(
  message: ChatRequest,
  onEvent: (event: ChatEvent) => void,
  signal: AbortSignal,
): Promise<ChatReply> {
  let reply: ChatReply | null = null
  await readStream<ChatEvent>(
    (both) => send('POST', '/chat/stream', message, both),
    (event) => {
      if (event.type === 'done') reply = event.reply
      else onEvent(event)
      return event.type === 'done'
    },
    signal,
  )
  return reply!
}

/** Follow orders that are on their way. Returns when none is moving any more. */
export const streamOrders = (onOrders: (orders: Order[]) => void, signal: AbortSignal) =>
  readStream<OrderEvent>(
    (both) => send('GET', '/orders/events', undefined, both),
    (event) => {
      if (event.type === 'orders') onOrders(event.orders)
      return event.type === 'end'
    },
    signal,
  )
