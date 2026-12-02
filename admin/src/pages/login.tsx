import { useState } from "react"
import { useLogin } from "ra-core"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

export const LoginPage = () => {
  const login = useLogin()
  const [password, setPassword] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login({ password })
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed.")
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-svh items-center justify-center bg-muted/40 p-6">
      <form onSubmit={submit} className="w-full max-w-sm rounded-xl border bg-background p-8 shadow-sm">
        <div className="mb-6 flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="size-9" />
          <div>
            <h1 className="text-lg font-bold">OSS-DLP</h1>
            <p className="text-sm text-muted-foreground">Admin dashboard</p>
          </div>
        </div>
        <div className="grid gap-2">
          <Label htmlFor="password">Admin password</Label>
          <Input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {error ? <p className="text-sm text-red-700">{error}</p> : null}
        </div>
        <Button type="submit" className="mt-6 w-full" disabled={busy || !password}>
          {busy ? "Signing in..." : "Sign in"}
        </Button>
        <p className="mt-4 text-xs text-muted-foreground">
          The password is <code className="font-mono">OSSDLP_ADMIN_PASSWORD</code> on the server.
        </p>
      </form>
    </div>
  )
}
