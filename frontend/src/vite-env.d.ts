/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_OIDC_ISSUER: string
  readonly VITE_OIDC_CLIENT_ID: string
  readonly VITE_OIDC_REDIRECT_URI: string
  /** Optional: the exact authYantra page for changing a password. */
  readonly VITE_AUTHYANTRA_PASSWORD_URL?: string
  readonly VITE_AUTHYANTRA_CONSOLE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
