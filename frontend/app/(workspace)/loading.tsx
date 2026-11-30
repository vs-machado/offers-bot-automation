export default function WorkspaceLoading() {
  return (
    <div className="w-full space-y-5" role="status">
      <span className="sr-only">Carregando página…</span>
      <div aria-hidden="true" className="space-y-2 motion-safe:animate-pulse">
        <div className="h-7 w-40 rounded-lg bg-muted" />
        <div className="h-4 w-full max-w-sm rounded-md bg-muted" />
      </div>
      <div aria-hidden="true" className="divide-y rounded-xl border bg-card px-4 motion-safe:animate-pulse">
        {[0, 1, 2].map((row) => (
          <div key={row} className="space-y-2 py-4">
            <div className="h-4 w-2/5 max-w-xs rounded-md bg-muted" />
            <div className="h-3 w-3/5 max-w-sm rounded-md bg-muted" />
          </div>
        ))}
      </div>
    </div>
  );
}
