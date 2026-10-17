# WorthWise And AuthYantra Integration

WorthWise does not store passwords or social-provider tokens. Authentication remains delegated to
AuthYantra.

## Existing AuthYantra Surface To Reuse

WorthWise should integrate with these AuthYantra endpoints:

- `GET /.well-known/openid-configuration`
- `GET /.well-known/jwks.json`
- `GET /oauth/authorize`
- `POST /oauth/token`
- `GET|POST /oauth/userinfo`
- `POST /oauth/introspect`
- `POST /oauth/revoke`
- `POST /auth/logout`
- `POST /auth/logout-all`

WorthWise currently verifies access tokens as a resource server through the JWKS endpoint.

## Required Token Claims

Access tokens consumed by WorthWise must include:

- `iss`: AuthYantra issuer URL.
- `aud`: WorthWise OAuth client id.
- `exp`: expiry.
- `iat`: issued-at timestamp.
- `sub`: stable AuthYantra user id.
- `email`: optional, but expected for email users.
- `email_verified`: boolean.
- `phone_number`: optional, required after phone OTP support.
- `name`: display name.
- `picture`: avatar URL.

WorthWise stores `sub` as `app_user.auth_subject` and treats it as immutable.

## Production Browser Flow

1. WorthWise SPA starts login.
2. SPA generates PKCE verifier and challenge.
3. SPA redirects to AuthYantra `/oauth/authorize`.
4. User authenticates in AuthYantra.
5. AuthYantra redirects to WorthWise callback with an authorization code.
6. WorthWise backend exchanges the code and verifier at `/oauth/token`.
7. WorthWise backend stores refresh-token state server-side or in a secure httpOnly cookie.
8. SPA receives only a short-lived access token.
9. SPA calls WorthWise APIs with `Authorization: Bearer <access_token>`.
10. SPA calls a WorthWise refresh endpoint when the access token expires.

## AuthYantra Enhancements Needed

### Phone OTP

Required additions:

- `users.phone`, E.164, unique, nullable.
- `users.phone_verified`, boolean.
- `phone_otp_challenges` table:
  - `id`
  - `phone`
  - `user_id`, nullable before linking.
  - `purpose`: login, register, verify, link.
  - `code_hash`
  - `attempt_count`
  - `max_attempts`
  - `expires_at`
  - `consumed_at`
  - `send_provider`
  - `send_metadata`
  - timestamps.
- Pluggable SMS provider service.
- Rate limiting per IP and phone.

Endpoints:

- `POST /auth/phone/start`
- `POST /auth/phone/verify`
- `POST /auth/phone/link`
- `POST /auth/phone/unlink`

Security requirements:

- Store only hashed OTP codes.
- Short expiry, recommended 5 minutes.
- One active challenge per phone/purpose.
- Generic responses to avoid account enumeration.
- Lock challenge after max attempts.
- Audit every challenge creation, failure, success, and link/unlink event.

### Instagram

Instagram login should be implemented through Meta/Facebook OAuth configuration, not as a separate
Instagram Basic Display flow.

Required work:

- Add `instagram` provider entry to AuthYantra generic social provider config.
- Add `INSTAGRAM_CLIENT_ID`, `INSTAGRAM_CLIENT_SECRET`, and `INSTAGRAM_REDIRECT_URI` settings.
- Add tests for provider registration and authorization URL generation.

## WorthWise Enhancements Needed

- Add `/auth/callback` backend endpoint for authorization-code exchange.
- Add `/auth/refresh` backend endpoint.
- Add `/auth/logout` backend endpoint that revokes through AuthYantra.
- Keep local dev `dev:<subject>` token only for `WW_ENV=development|test`.
- Add integration tests for:
  - valid token provisions user.
  - missing required claim fails.
  - wrong issuer fails.
  - wrong audience fails.
  - JWKS key rotation refresh path.

