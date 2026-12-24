// Client-only: the dashboard fetches /api/bi/* on mount, so prerender
// doesn't help us (we would be baking an empty shell into the static
// adapter output anyway). Keep prerender off and render client-side.
export const prerender = false;
export const ssr = false;
