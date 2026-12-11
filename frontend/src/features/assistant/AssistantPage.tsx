import {
  Bot,
  Clock,
  Network,
  Search,
  Send,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'

const capabilities = [
  {
    icon: Search,
    title: 'Incident investigation',
    question: 'Why did a compute node become unavailable?',
  },
  {
    icon: Clock,
    title: 'Historical analysis',
    question: 'What changed in my infrastructure overnight?',
  },
  {
    icon: TrendingUp,
    title: 'Capacity analysis',
    question: 'Which systems are approaching resource limits?',
  },
  {
    icon: Network,
    title: 'Dependency analysis',
    question: 'Which services depend on this infrastructure asset?',
  },
]

export function AssistantPage() {
  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-[0.2em] text-ops-accent">
          Infrastructure Intelligence
        </div>

        <h1 className="text-3xl font-bold">
          AI Operations Assistant
        </h1>

        <p className="mt-2 text-sm text-ops-muted">
          Evidence-based infrastructure investigation and analysis.
        </p>
      </div>

      <div className="flex items-center gap-3 rounded-xl border border-amber-500/20 bg-amber-500/5 p-4 text-sm text-amber-300">
        <span className="h-2 w-2 shrink-0 rounded-full bg-amber-400" />
        AI inference is not configured. Infrastructure query tools are
        not yet available.
      </div>

      <section className="rounded-xl border border-ops-border bg-ops-surface p-6 md:p-10">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-5 flex h-16 w-16 items-center justify-center rounded-2xl bg-cyan-500/10 text-ops-accent">
            <Bot size={36} />
          </div>

          <h2 className="text-xl font-semibold">
            Understand your infrastructure
          </h2>

          <p className="mt-2 text-sm text-ops-muted">
            Ask questions about discovered assets, metrics, logs,
            events and infrastructure relationships.
          </p>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          {capabilities.map(({ icon: Icon, title, question }) => (
            <div
              key={title}
              className="rounded-lg border border-ops-border bg-ops-background p-4"
            >
              <Icon size={20} className="mb-3 text-ops-accent" />

              <h3 className="text-sm font-medium">{title}</h3>

              <p className="mt-2 text-sm text-ops-muted">
                {question}
              </p>
            </div>
          ))}
        </div>

        <div className="mt-8 flex items-center gap-3 rounded-xl border border-ops-border bg-ops-background p-3">
          <input
            disabled
            aria-label="Infrastructure question"
            placeholder="Ask about your infrastructure..."
            className="min-w-0 flex-1 bg-transparent px-2 py-2 text-sm outline-none placeholder:text-slate-500"
          />

          <button
            type="button"
            disabled
            aria-label="Send question"
            className="rounded-lg bg-ops-hover p-3 text-slate-500"
          >
            <Send size={18} />
          </button>
        </div>

        <div className="mt-4 flex items-center justify-center gap-2 text-xs text-ops-muted">
          <ShieldCheck size={15} />
          Planned security model: read-only infrastructure access
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        {['OpenAI', 'Ollama'].map((provider) => (
          <div
            key={provider}
            className="rounded-xl border border-ops-border bg-ops-surface p-5"
          >
            <h3 className="font-medium">{provider}</h3>
            <p className="mt-2 text-sm text-ops-muted">
              Provider integration planned
            </p>
          </div>
        ))}
      </div>
    </div>
  )
}
