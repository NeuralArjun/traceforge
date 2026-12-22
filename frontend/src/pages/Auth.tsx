import { useState, type FormEvent } from "react";
import { Logo } from "@/components/Logo";
import { Button, Card, Field, Input } from "@/components/ui";
import { useAction } from "@/hooks";
import { post } from "@/services/api";

export default function Auth() {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const submit = useAction(() => post(`/auth/${mode}`, { email, password }));
  const creating = mode === "register";

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    submit.mutate(undefined);
  };

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <Logo size={44} />
          <p className="mt-2 text-muted">Discover. Understand. Test. Generate. Secure.</p>
        </div>
        <Card title={creating ? "Create your local account" : "Sign in"}>
          <form onSubmit={onSubmit} className="flex flex-col gap-3">
            <Field label="E-mail">
              <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label="Password" hint={creating ? "At least 10 characters. Stored as a salted hash on this server." : undefined}>
              <Input type="password" autoComplete={creating ? "new-password" : "current-password"} required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            <Button type="submit" variant="primary" busy={submit.isPending}>{creating ? "Create account" : "Sign in"}</Button>
          </form>
          <Button variant="ghost" size="sm" className="mt-3 w-full" onClick={() => setMode(creating ? "login" : "register")}>
            {creating ? "I already have an account" : "First time here? Create an account"}
          </Button>
        </Card>
        <p className="mt-4 text-center text-xs text-muted">Only analyze websites and APIs you are authorized to access.</p>
      </div>
    </main>
  );
}
