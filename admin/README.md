# OSS-DLP admin UI

React + TypeScript + Vite, built on Shadcn Admin Kit (ra-core + shadcn/ui, MIT).
See ../docs/ADMIN.md for how to run it.

```bash
npm ci
npm run build     # output in dist/, served by `ossdlp serve` at /
npm run dev       # dev server on :5173, proxies /api to ossdlp serve on 127.0.0.1:8787
```

`src/components/admin`, `src/components/ui` and `src/hooks` are copied from Shadcn Admin
Kit and shadcn/ui. OSS-DLP's own code is in `src/pages`, `src/lib` and
`src/components/common.tsx`.
