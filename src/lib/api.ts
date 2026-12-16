export async function api(path: string, init?: RequestInit) {
  const response = await fetch(import.meta.env.BASE_URL + 'api/' + path.replace(/^\/+/, ''), {
    credentials: 'same-origin', cache: 'no-store', ...init,
  })
  if (response.status === 401 && !path.startsWith('auth/')) {
    window.dispatchEvent(new Event('workspace-session-ended'))
  }
  return response
}
