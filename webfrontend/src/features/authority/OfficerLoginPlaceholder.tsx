import { Link } from 'react-router-dom'

// Not translated on purpose: a development placeholder until officer sign-in is built. See webfrontend/README.md.
export function OfficerLoginPlaceholder() {
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center gap-4 px-4 py-20 text-center">
      <h1 className="text-3xl font-bold">Officer sign-in</h1>
      <p className="m-0 text-lg text-ink-muted">
        The authority console is not built yet. Officer accounts are created by an administrator; there is no public sign-up.
      </p>
      <Link to="/" className="font-semibold text-navy underline underline-offset-4">
        Back to the home page
      </Link>
    </div>
  )
}
