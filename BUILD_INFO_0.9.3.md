# DragonBase Secure Reports 0.9.3 · Build information

## Included
- PostgreSQL 19 native Windows runtime and PowerShell 5.1 compatible launch scripts.
- DragonBase Studio reports form, owner verification and recipient one-time access portal.
- PDF with AES-256 password, watermark, report ID, and SHA-256 fingerprint.
- Encrypted-at-rest report vault using AES-256-GCM and a local/server master key.
- One-time recipient access code: 24 hours by default or 48 hours maximum; cleared on redeem or expiry.
- Separate email channels for owner PDF password and recipient download code.
- Secure reports migration 004, setup helper, SMTP configuration documentation and integration tests.

## Validation performed in the build environment
- Python syntax compilation: passed.
- JavaScript syntax checks for Studio modules and SDK: passed.
- Unit/configuration tests: 21 passed.
- PostgreSQL integration test: 1 skipped because this build environment has no PostgreSQL 19 service/credentials.
- Static project packaging validation: passed.

The PostgreSQL end-to-end secure-report flow must still be executed on the user's PostgreSQL 19 installation or in GitHub Actions after applying migration 004. No Windows EXE or Linux container image is included in this source ZIP; those are built by the CI workflows.

## Important security notes
- The PDF opening password is never printed in the PDF. The PDF shows the report ID and watermark.
- Owner and recipient email addresses must be different.
- Owner OTP expires in 10 minutes and allows five attempts.
- Recipient download code is one-time and expires after 24 or 48 hours.
- The password embedded in an already downloaded offline PDF cannot be revoked or made to expire. A web-only viewer would be required for online revocation.
- Email verification proves access to a mailbox, not legal ownership of an organization.
- Keep DRAGONBASE_REPORT_MASTER_KEY private and back it up securely. Losing it makes undownloaded vault blobs unrecoverable.
