import { useState } from "react"
import { useLogin } from "ra-core"
import { CircleAlert, Eye, EyeOff, LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { DemoBanner, useMeta } from "@/components/common"

export const LoginPage = () => {
  const login = useLogin()
  const meta = useMeta()
  const [password, setPassword] = useState("")
  const [show, setShow] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login({ password })
    } catch (err) {
      setError(err instanceof Error ? err.message : "Wrong password.")
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-svh flex-col bg-canvas">
      <DemoBanner />
      <div className="flex flex-1 flex-col items-center px-4 pt-[22vh] pb-10">
        <form
          onSubmit={submit}
          className="w-full max-w-[400px] rounded-[2px] border border-border bg-white p-8 shadow-none motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-1 motion-safe:duration-200"
        >
          <div className="mb-6 flex items-center gap-3">
            <img src="/brand-icon.svg" alt="" className="size-8" />
            <div>
              <h1 className="text-xl font-bold text-foreground">OSS-DLP</h1>
              <p className="text-sm text-text-secondary">Admin console</p>
            </div>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="password" className="text-[13px] font-medium">
              Admin password
            </Label>
            <div className="relative">
              <Input
                id="password"
                name="password"
                type={show ? "text" : "password"}
                autoComplete="current-password"
                autoFocus
                value={password}
                aria-invalid={!!error}
                aria-describedby={error ? "pw-error" : "pw-help"}
                onChange={(e) => {
                  setPassword(e.target.value)
                  setError(null)
                }}
                className="h-10 rounded-[2px] border-input pr-12 aria-invalid:border-bad"
              />
              <button
                type="button"
                onClick={() => setShow((s) => !s)}
                aria-label={show ? "Hide password" : "Show password"}
                className="absolute top-0 right-0 flex h-10 w-11 items-center justify-center rounded-[2px] text-muted-foreground hover:text-foreground max-md:h-11"
              >
                {show ? <EyeOff className="size-4" strokeWidth={1.75} /> : <Eye className="size-4" strokeWidth={1.75} />}
              </button>
            </div>
            {error ? (
              <p id="pw-error" className="flex items-center gap-1.5 text-[13px] text-bad">
                <CircleAlert className="size-3.5" strokeWidth={1.75} />
                {error}
              </p>
            ) : (
              <p id="pw-help" className="text-xs font-medium text-muted-foreground">
                Set as OSSDLP_ADMIN_PASSWORD on the server.
              </p>
            )}
          </div>
          <Button type="submit" className="mt-6 h-10 w-full max-md:h-11" disabled={busy || !password}>
            {busy ? (
              <>
                <LoaderCircle className="size-3.5 animate-spin" strokeWidth={1.75} />
                Signing in
              </>
            ) : (
              "Sign in"
            )}
          </Button>
        </form>
        <p className="mt-4 text-center text-xs text-muted-foreground">
          Failed sign-ins are recorded in the Access log.{meta.version ? ` Version ${meta.version}.` : ""}
        </p>
      </div>
    </div>
  )
}
