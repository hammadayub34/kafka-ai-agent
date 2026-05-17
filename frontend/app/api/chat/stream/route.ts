export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'

/**
 * Streaming proxy for /api/chat/stream → backend /chat/stream.
 *
 * Next.js rewrites buffer SSE responses and break streaming.
 * A route handler that returns Response(upstream.body) pipes chunks
 * directly to the browser with no buffering.
 *
 * BACKEND_URL is injected as a container env var at runtime (docker-compose),
 * so no build-time baking is needed here.
 */
export async function POST(request: Request) {
  const backendUrl = process.env.BACKEND_URL || 'http://localhost:8000'

  // Forward the raw body (multipart/form-data with original boundary)
  const body = await request.arrayBuffer()

  let upstream: Response
  try {
    upstream = await fetch(`${backendUrl}/chat/stream`, {
      method: 'POST',
      headers: {
        'content-type': request.headers.get('content-type') ?? '',
        'authorization': request.headers.get('authorization') ?? '',
      },
      body,
    })
  } catch (err) {
    return Response.json({ error: `Backend unreachable: ${err}` }, { status: 502 })
  }

  if (!upstream.ok || !upstream.body) {
    const text = await upstream.text()
    return Response.json({ error: text }, { status: upstream.status })
  }

  // Pipe SSE stream directly — no buffering
  return new Response(upstream.body, {
    headers: {
      'Content-Type':      'text/event-stream',
      'Cache-Control':     'no-cache, no-transform',
      'X-Accel-Buffering': 'no',
      'Connection':        'keep-alive',
    },
  })
}
